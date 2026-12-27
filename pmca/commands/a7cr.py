"""One workflow for pmca-console and the Tweaks tab. Offline by default."""

import sys
import threading

from ..a7cr import Stop, care, native, reference, require

ACTIONS = {
    "local": "Verify the local 2.01 files only (no USB)",
    "check": "Read Chinese flags and fonts using PMCA (read-only)",
    "scan": "Check for missing fonts (read-only)",
    "repair": "Restore confirmed missing fonts and verify after restart",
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
        log("ILCE-7CR   CX89800_J1   2.01")
        assets = reference.load(root, log)
        result = "local"
        if action != "local":
            resource_action = action in ("scan", "repair")
            confirm(
                ACTIONS[action] + "\n限日規 A7CR。請先在相機選單確認 2.01，連接單台 MSC。"
                "\n請關閉相片與同步工具，保持電源及連線。"
                + ("\n請先安全卸載相機卷宗。" if sys.platform not in ("darwin", "win32") else ""),
                "ILCE-7CR 2.01",
            )
            if resource_action:
                result = care.run(assets, action == "repair", confirm, log, cancel)
            elif sys.platform in ("darwin", "win32"):
                result = care.language(assets, action == "enable", confirm, log)
            else:
                result = native.run(action == "enable", confirm, log)
        log(RESULTS[result])
        if result in ("ready", "enabled", "matched", "verified"):
            log(ACCEPTANCE)
        return 1 if result in ("missing", "hidden") else 0
    except (EOFError, KeyboardInterrupt):
        log("Stopped. Confirm the camera is idle before disconnecting.")
    except Stop as error:
        reasons = {
            "absent": "請接上日規 A7CR，選擇 MSC。",
            "multiple": "請只連接一台相機。",
            "msc": "請確認機型與 MSC 模式。",
            "identity": "無法確認相機或連接埠。",
            "replaced": "相機或連接埠已改變。",
            "media": "儲存卷無法安全辨識。",
            "mounted": "相機儲存卷仍掛載中。",
            "busy": "儲存卷忙碌，請先結束相片與同步程式。",
            "cycle": "未確認斷線與重新連接。",
            "system": "裝置檢查需要相容的 macOS 或 Windows 環境。",
            "timeout": "未確認相機返回 MSC，請核對機身狀態。",
            "win_driver": "Windows 驅動或磁碟狀態不符。",
        }
        log("Stopped. " + reasons.get(str(error), str(error)))
    except Exception:
        # Transport exceptions can carry serial numbers and local paths.
        log(
            "Stopped. Incomplete session. Keep power connected and check camera state. "
            "Do not repeat writes until the current state is known."
        )
    return 2
