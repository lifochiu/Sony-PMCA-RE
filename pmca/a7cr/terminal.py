"""Single-use macOS Terminal authorization for one PMCA resource operation.

Only a reviewed local Python installation and checkout should be used. The
elevated worker never runs a staged script, accepts a device path, saves
readbacks, or receives passwords. Terminal handles the system prompt.
"""

import contextlib
import hashlib
import json
import os
import re
import shlex
import stat
import subprocess
import sys
import tempfile
import time
from pathlib import Path

if sys.platform == "darwin":
    import fcntl

if __name__ == "__main__" and not __package__:
    # Source worker invoked with -I. Ignore CWD, PYTHONPATH and user site.
    if not sys.flags.isolated or sys.platform != "darwin" or os.geteuid() != 0:
        raise SystemExit(2)
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    __package__ = "pmca.a7cr"

from . import Stop, files, host, require, transport

TTL = 300
TITLE = {
    "scan": "唯讀檢查",
    "fill": "僅補齊已確認缺檔",
    "verify": "重開後唯讀驗證",
    "check": "唯讀檢查中文旗標與字型",
    "enable": "實驗性中文旗標設定，需另外輸入確認",
}
WORKER = Path(__file__).resolve()


def _intent(args):
    return hashlib.sha256(json.dumps(args, separators=(",", ":")).encode("ascii")).digest()


@contextlib.contextmanager
def _directory(folder, uid):
    directory = os.open(folder, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        info = os.fstat(directory)
        require(info.st_uid == uid and info.st_mode & 0o077 == 0, "auth")
        yield directory
    finally:
        os.close(directory)


def _open_local(directory, name, uid, length):
    # All names are internal constants. Never follow operator-created links.
    fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=directory)
    try:
        s = os.fstat(fd)
        require(
            stat.S_ISREG(s.st_mode)
            and s.st_uid == uid
            and s.st_nlink == 1
            and s.st_mode & 0o077 == 0
            and s.st_size == length,
            "auth",
        )
        return os.fdopen(fd, "rb")
    except BaseException:
        os.close(fd)
        raise


def _parse(args):
    require(len(args) == 6, "auth")
    uid, mode, entry, port, mask, deadline = args
    require(all(re.fullmatch("[1-9][0-9]{0,19}", n) for n in (uid, entry, port, deadline)), "auth")
    require(re.fullmatch("-|[123]{1,3}", mask), "auth")
    approved = () if mask == "-" else tuple(map(int, mask))
    require(transport.mask(mode, approved) == mask, "auth")
    return int(uid), mode, int(entry), int(port), approved, int(deadline)


def _worker(folder, args):
    uid, mode, entry, port, plan, deadline = _parse(args)
    require(
        sys.platform == "darwin"
        and sys.flags.isolated
        and os.geteuid() == 0
        and os.getenv("SUDO_UID") == str(uid),
        "auth",
    )
    require(
        folder.parent == Path("/private/tmp")
        and re.fullmatch("pmca-7cr-[a-z0-9_]{8,32}", folder.name),
        "auth",
    )
    with (
        _directory(folder, uid) as directory,
        _open_local(directory, "request", uid, 32) as request,
    ):
        fcntl.flock(request, fcntl.LOCK_EX | fcntl.LOCK_NB)
        require(
            os.path.samestat(
                os.fstat(request.fileno()),
                os.stat("request", dir_fd=directory, follow_symlinks=False),
            )
            and request.read(33) == _intent(args)
            and 0 < deadline - time.time() <= TTL,
            "auth",
        )
        os.unlink("request", dir_fd=directory)
        assets = []
        for spec in files.specs():
            with _open_local(directory, spec.name, uid, spec.size) as stream:
                assets.append(stream.read(spec.size + 1))
        files.validate_assets(tuple(assets))
        device = host.identify(host.sony())
        require((device.entry, device.port) == (entry, port), "replaced")
        terminal = sys.stderr

        def log(text):
            print(text, file=terminal, flush=True)

        def approve_language(message, phrase):
            require(
                mode == "enable"
                and phrase == "ENABLE CHINESE"
                and sys.stdin.isatty()
                and terminal.isatty(),
                "Language confirmation requires a terminal.",
            )
            log(message)
            log("若要寫入設定，請輸入 ENABLE CHINESE 後按 Return。留空取消。")
            return sys.stdin.readline().rstrip("\r\n") == phrase

        return transport.execute(device, tuple(assets), mode, plan, approve_language, log)


def _launcher(folder, args):
    uid, mode, _, _, plan, _ = _parse(args)
    command = [
        "/usr/bin/sudo",
        "-k",
        "--",
        sys.executable,
        "-I",
        "-B",
        str(WORKER),
        str(folder),
        *args,
    ]
    details = [
        "A7CR  2.01   " + TITLE[mode],
        "Python  " + sys.executable,
        "程式所在位置  " + str(WORKER),
    ]
    details.extend("%s   %d B" % (files.specs()[i].name, files.specs()[i].size) for i in plan)
    details.append("請確認操作與來源可信。只在本機 Password 提示輸入密碼，請保持供電和 USB 連線。")
    lines = [
        "#!/bin/zsh -f",
        "emulate -L zsh",
        "umask 077",
        "export PATH=/usr/bin:/bin:/usr/sbin:/sbin",
        "cd " + shlex.quote(str(folder)) + " || exit 2",
        '[[ -t 0 && "$EUID" == "%d" && -f request ]] || exit 2' % uid,
        "/bin/mkdir lock 2>/dev/null || exit 2",
    ]
    lines.extend("print -r -- " + shlex.quote(text) for text in details)
    lines.extend(
        [
            "if " + " ".join(map(shlex.quote, command)) + " > partial; then",
            "  /bin/mv partial result || exit 2",
            "  print -r -- '請返回 PMCA 確認結果。先不要拔線或關機。'",
            "else",
            "  : > denied",
            "  print -r -- '授權或工作階段未完成。請回到 PMCA。'",
            "  exit 2",
            "fi",
            "",
        ]
    )
    return "\n".join(lines)


def _wait(folder, request, deadline, log, failed):
    started = None
    limit = time.monotonic() + TTL
    while True:
        claimed = not (folder / "request").exists()
        if claimed and started is None:
            log("已完成授權，請保持電源及連線。")
            started = time.monotonic()
        denied = failed or (folder / "denied").exists()
        expired = time.time() >= deadline or time.monotonic() >= limit
        result = folder / "result"
        if claimed or denied or expired or result.exists():
            try:
                fcntl.flock(request, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                # A running transfer must finish before its private files are removed.
                pass
            else:
                if not claimed:
                    (folder / "request").unlink(missing_ok=True)
                    raise Stop("授權已取消或逾時。")
                if result.is_file():
                    with result.open("rb") as f:
                        data = f.read(8193)
                    require(len(data) <= 8192, "Invalid service reply.")
                    reply = json.loads(data)
                    require(
                        type(reply) is dict
                        and set(reply) == {"events", "error"}
                        and type(reply["error"]) is bool,
                        "Invalid service reply.",
                    )
                    if reply["error"]:
                        raise Stop("服務階段未完成。請檢查 Terminal，保持電源並確認機身狀態。")
                    return reply["events"]
                if denied or time.monotonic() - started > 8:
                    raise Stop("服務階段未完成。請確認機身狀態。")
        time.sleep(0.25)


def authorize(device, assets, mode, plan, log):
    require(
        sys.platform == "darwin" and os.geteuid() > 0 and not getattr(sys, "frozen", False),
        "請以一般帳號從可信的原始碼執行 PMCA。",
    )
    files.validate_assets(assets)
    deadline = int(time.time()) + TTL
    args = [
        str(os.getuid()),
        mode,
        str(device.entry),
        str(device.port),
        transport.mask(mode, plan),
        str(deadline),
    ]
    with tempfile.TemporaryDirectory(prefix="pmca-7cr-", dir="/private/tmp") as tmp:
        folder = Path(tmp)
        launcher = folder / "PMCA-A7CR.command"
        launcher.write_text(_launcher(folder, args), encoding="utf-8")
        launcher.chmod(0o700)
        for i, spec in enumerate(files.specs()):
            path = folder / spec.name
            path.write_bytes(assets[i])
            path.chmod(0o600)
        ticket = folder / "request"
        ticket.write_bytes(_intent(args))
        ticket.chmod(0o600)
        with ticket.open("rb") as request:
            log("請在 Terminal 核對此次操作及程式路徑，再授權。")
            try:
                proc = subprocess.run(
                    [
                        "/usr/bin/open",
                        "-a",
                        "/System/Applications/Utilities/Terminal.app",
                        str(launcher),
                    ],
                    capture_output=True,
                    timeout=18,
                )
                failed = proc.returncode != 0
            except (OSError, subprocess.SubprocessError):
                failed = True
            return _wait(folder, request, deadline, log, failed)


if __name__ == "__main__":
    try:
        result = _worker(Path(sys.argv[1]), sys.argv[2:])
    except Stop as error:
        print(str(error), file=sys.stderr)
        print(json.dumps({"events": [], "error": True}), flush=True)
    except Exception:
        print(json.dumps({"events": [], "error": True}), flush=True)
    else:
        print(json.dumps({"events": result, "error": False}), flush=True)
