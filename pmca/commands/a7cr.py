"""One workflow for pmca-console and the Tweaks tab. Offline by default."""

import threading
from pathlib import Path

from ..a7cr import Stop, care, native, reference, require

ACTIONS = {
    "local": "Verify the local 2.01 files only (no USB)",
    "check": "Read Chinese flags and fonts using PMCA (read-only)",
    "scan": "Check for missing fonts using Font Care (read-only)",
    "repair": "Restore confirmed missing fonts and verify after restart (Font Care)",
    "enable": "Enable Chinese entries after a fresh PMCA check (experimental)",
}
RESULTS = {
    "local": "Reference only. No USB access. Camera state unknown.",
    "missing": "Missing fonts. Keep the current language. No files written.",
    "matched": "All resources match. No files written. Check language visibility separately.",
    "verified": "All resources match after restart. Language settings unchanged.",
    "hidden": "Resources match. One or both Chinese entries are disabled. Settings unchanged.",
    "ready": "Both flags and all resources match. Leave settings unchanged.",
    "enabled": "Chinese flags enabled and read back. Recheck after a normal restart.",
}
ACCEPTANCE = (
    "If listed, safely disconnect and check 繁體中文 on the camera and again after "
    "a normal restart. File checks cannot prove menu operation."
)


def run(root, action="local", prompt=input, log=print, cancel=None):
    if cancel is None:
        cancel = threading.Event()

    def confirm(message, phrase):
        require(not cancel.is_set(), "Cancelled. No further actions.")
        answer = prompt("%s\n\n請輸入「%s」確認，取消請留空。\n> " % (message, phrase))
        require(not cancel.is_set() and answer == phrase, "Cancelled. No further actions.")
        return True

    try:
        require(action in ACTIONS, "Unknown action.")
        root = Path(root)
        if (root / "firmware.tar_unpacked").is_dir():
            root /= "firmware.tar_unpacked"
        log("ILCE-7CR   CX89800_J1   2.01")
        for directory, spec in reference.reference_files(root):
            status = reference.check(directory, spec)
            log("%-33s %s" % (spec.name, status))
            require(status == "match", "Reference failed. No device session started.")
        result = "local"
        if action != "local":
            controller = care.controller() if action in ("scan", "repair") else None
            confirm(
                ACTIONS[action] + "\n限日規 A7CR。請先在相機選單確認 2.01，連接單台 MSC。"
                "\n請關閉相片與同步工具，保持電源及連線。"
                + ("\n請先安全卸載相機卷宗。" if controller is None else ""),
                "ILCE-7CR 2.01",
            )
            if controller is not None:
                result = care.run(controller, root, action == "repair", confirm, log, cancel)
            else:
                result = native.run(action == "enable", confirm, log)
        log(RESULTS[result])
        if result in ("ready", "enabled", "matched", "verified"):
            log(ACCEPTANCE)
        return 1 if result in ("missing", "hidden") else 0
    except (EOFError, KeyboardInterrupt):
        log("Stopped. Confirm the camera is idle before disconnecting.")
    except Stop as error:
        log("Stopped. " + str(error))
    except Exception:
        # Transport exceptions can carry serial numbers and local paths.
        log(
            "Stopped. Incomplete session. Keep power connected and check camera state. "
            "Do not repeat writes until the current state is known."
        )
    return 2
