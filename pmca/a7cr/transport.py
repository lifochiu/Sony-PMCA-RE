"""One explicitly approved stock-file session over PMCA's existing service mode."""

import contextlib
import io
import os
import sys
from pathlib import Path

from . import Stop, files, host, native, require


def prepare():
    """Fail before querying devices or unmounting a volume on unsupported hosts."""
    require(sys.platform in ("darwin", "win32"), "system")
    if sys.platform == "darwin":
        require(
            os.geteuid() > 0 and not getattr(sys, "frozen", False),
            "請使用一般帳號從可信的原始碼執行 PMCA。",
        )
    try:
        from ..commands import usb
        from usb.backend import libusb1
    except ImportError:
        raise Stop("缺少 PMCA 或 PyUSB 依賴，請確認 Python 環境與 requirements.txt。") from None
    require(
        callable(usb.senserShellCommand) and callable(libusb1.get_backend),
        "PMCA service mode unavailable.",
    )


@contextlib.contextmanager
def _driver():
    from usb.backend import libusb1

    original = libusb1.get_backend
    backend = original()
    if backend is None and sys.platform == "darwin":
        for path in ("/opt/homebrew/lib/libusb-1.0.dylib", "/usr/local/lib/libusb-1.0.dylib"):
            if Path(path).is_file():
                backend = original(find_library=lambda _, path=path: path)
                if backend is not None:
                    break
    require(backend is not None, "Cannot find libusb.")
    # The macOS job is a separate process. Restore the loader on every exit.
    try:
        libusb1.get_backend = lambda find_library=None: backend
        yield
    finally:
        libusb1.get_backend = original


LANGUAGE = ("check", "enable")


def mask(mode, plan):
    if mode in LANGUAGE:
        require(type(plan) is tuple and not plan, "Unexpected file approval.")
        return "-"
    return files.plan_mask(mode, plan)


def validate(events, mode, plan):
    mask(mode, plan)
    if mode not in LANGUAGE:
        return files.validate(events, mode, plan)
    require(type(events) is list and len(events) in (8, 13), "Missing language result.")
    result = []
    for item in events:
        require(
            type(item) in (list, tuple)
            and len(item) == 2
            and type(item[0]) is str
            and type(item[1]) is int,
            "Invalid language event.",
        )
        result.append(tuple(item))
    status = result[-2][0]
    require(
        status in (("ready", "hidden") if mode == "check" else ("ready", "enabled")),
        "Unexpected language result.",
    )
    group = [("control", 0), ("match", 1), ("match", 2), ("match", 3), ("control", 0)]
    require(
        result
        == [("service", 0)]
        + group * (2 if status == "enabled" else 1)
        + [(status, 0), ("closed", 0)],
        "Incomplete language verification.",
    )
    return status


def execute(device, assets, mode, plan, ask=None, log=None):
    from ..commands.usb import senserShellCommand
    from ..platform.backend.senser import SenserPlatformBackend
    from ..platform.backup import BackupPlatformDataInterface

    mask(mode, plan)
    files.validate_assets(assets)
    require(host.identify(host.sony()) == device, "replaced")
    require(not host.still_mounted(device), "mounted")
    events = []
    console, errors = sys.stdout, sys.stderr

    def emit(kind, index):
        events.append((kind, index))

    def before(msc):
        require(host.identify(host.sony()) == device, "replaced")
        native.preflight(msc)

    def connected(camera):
        node = host.sony()
        require(
            not events
            and node
            and node.get("idProduct") == 0x0336
            and node.get("locationID") == device.port,
            "replaced",
        )
        backend = SenserPlatformBackend(camera)
        # Only the region field is needed. Never fetch a backup for font repair.
        require(
            BackupPlatformDataInterface(backend).getRegion() == native.REGION,
            "Expected a Japanese ILCE-7CR (CX89800_J1).",
        )
        emit("service", 0)
        if mode in LANGUAGE:
            # No file restore is possible during either language operation.
            def verify():
                files.operate(camera, assets, "verify", (), emit)

            def confirm(message, phrase):
                with contextlib.redirect_stdout(console), contextlib.redirect_stderr(errors):
                    return ask(message, phrase)

            result = native.check_camera(backend, mode == "enable", confirm, log, verify=verify)
            emit(result, 0)
        else:
            files.operate(camera, assets, mode, plan, emit)

    # Suppress transport diagnostics, which can include identifying data.
    with (
        _driver(),
        contextlib.redirect_stdout(io.StringIO()),
        contextlib.redirect_stderr(io.StringIO()),
    ):
        senserShellCommand(driverName="libusb", complete=connected, preflight=before)
    require(events, "Service mode did not complete.")
    emit("closed", 0)
    validate(events, mode, plan)
    return events
