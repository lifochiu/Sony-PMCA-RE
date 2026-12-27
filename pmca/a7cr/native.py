"""ILCE-7CR language visibility using existing PMCA service interfaces."""

import io
import time

from . import Stop, reference, require

REGION = "CX89800_J1"
CHINESE = (0x010D0096, 0x010D0097)
ON, OFF = b"\x01", b"\x02"


def read_resource(backend, spec):
    # These are the four runtime paths, never paths supplied by the operator.
    directory = "/usr/share/app/" if spec is reference.CONTROL else "/tmp/images/"
    stream = io.BytesIO()
    try:
        backend.readFile(directory + spec.name, stream)
    except Exception:
        # In particular Senser error 128 occurs even on existing files.
        raise Stop(
            "Cannot read %s. Absence is unproven. Keep the current "
            "language and stop. A failed read does not authorize restoration." % spec.name
        ) from None
    require(
        reference.matches(spec, stream.getvalue()),
        "%s differs or is incomplete. Keep the current language." % spec.name,
    )


def verify_resources(backend, log):
    for spec in (reference.CONTROL,) + reference.FONTS + (reference.CONTROL,):
        read_resource(backend, spec)
        log("Match   " + spec.name)


def language_state(patch):
    require(patch.getRegion() == REGION, "Expected Japanese ILCE-7CR (CX89800_J1).")
    values = {key: patch.readProp(key) for key in CHINESE}
    require(all(value in (ON, OFF) for value in values.values()), "Unknown Chinese language flags.")
    return tuple(key for key in CHINESE if values[key] == OFF)


def settings(backend):
    # PMCA validates the backup structure and checksum in memory. Never export it.
    from ..platform.backup import BackupPatchDataInterface

    return BackupPatchDataInterface(backend)


def check_camera(backend, enable, ask, log, verify=None):
    if verify is None:

        def verify():
            verify_resources(backend, log)

    patch = settings(backend)
    pending = language_state(patch)
    log("Chinese language flags enabled   %d / 2" % (2 - len(pending)))
    verify()
    if not pending:
        return "ready"
    if not enable:
        return "hidden"

    # Keep the same service connection and ask only after the complete read-only check.
    require(
        all((patch.backup.getProperty(k).attr & 1) == 0 for k in pending),
        "Protected language setting. No changes made.",
    )
    start = time.monotonic()
    approved = ask(
        "Experimental setting change. PMCA rewrites backup data to enable only\n"
        + ", ".join("0x%08x" % k for k in pending)
        + ".\nKeep power and USB connected. Interrupted writes can damage the camera.\n"
        "Only continue with a known recovery copy. Cancel to leave settings unchanged.",
        "ENABLE CHINESE",
    )
    require(approved is True, "No setting change approved.")
    require(time.monotonic() - start < 120, "Confirmation expired. Start a new check.")
    verify()
    current = settings(backend)
    require(
        current.file.getvalue() == patch.file.getvalue() and language_state(current) == pending,
        "Settings changed. Start a new check.",
    )
    for key in pending:
        current.writeProp(key, ON)
    require(current.getPatch() == {key: ON for key in pending}, "Unexpected setting change.")
    log("Applying the confirmed language settings. Keep USB connected.")
    current.apply()
    verified = settings(backend)
    require(not language_state(verified), "Language readback failed. Do not retry blindly.")
    return "enabled"


def preflight(device):
    # Use the same MSC version query as "info", without printing device IDs.
    from ..usb.sony import SonyExtCmdCamera, SonyMscExtCmdDevice, SonyUpdaterCamera

    require(isinstance(device, SonyMscExtCmdDevice), "Connect exactly one camera in MSC.")
    try:
        model = SonyExtCmdCamera(device).getCameraInfo().modelName
        require(model == "ILCE-7CR", "Unsupported camera model.")
        updater = SonyUpdaterCamera(device)
        updater.init()
        version, _ = updater.getFirmwareVersion()
    except Stop:
        raise
    except Exception:
        raise Stop("Cannot confirm model and firmware in MSC. Service cancelled.") from None
    require(version == "2.01", "Unsupported firmware. Only version 2.01 is supported.")


def run(enable, ask, log):
    from ..commands.usb import senserShellCommand
    from ..platform.backend.senser import SenserPlatformBackend

    results = []

    def connected(camera):
        require(not results, "Unexpected second session.")
        backend = SenserPlatformBackend(camera)
        try:
            backend.start()
            results.append(check_camera(backend, enable, ask, log))
        finally:
            backend.stop()

    senserShellCommand(driverName="libusb", complete=connected, preflight=preflight)
    require(len(results) == 1, "Service session incomplete. Check the USB driver and MSC mode.")
    return results[0]
