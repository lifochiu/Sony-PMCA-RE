"""User-facing stock-file workflow shared by the GUI and console."""

import sys
import time

from . import Stop, files, host, require, transport


def session(device, assets, mode, plan, log, ask=None):
    transport.mask(mode, plan)
    files.validate_assets(assets)
    require(host.identify(host.sony()) == device, "replaced")
    host.unmount(device)
    try:
        if sys.platform == "darwin":
            from .terminal import authorize

            events = authorize(device, assets, mode, plan, log)
        elif sys.platform == "win32":
            if mode in transport.LANGUAGE:
                events = transport.execute(device, assets, mode, plan, ask, log)
            else:
                events = transport.execute(device, assets, mode, plan)
        else:
            raise Stop("本機補檔僅支援 macOS 和 Windows。")
        result = transport.validate(events, mode, plan)
    except Exception:
        log("作業未完成。請先確認相機已回到正常模式，請勿直接重試。")
        raise
    for tag, i in events:
        if tag in ("match", "missing", "immediate", "final", "control"):
            label = {
                "match": "一致",
                "missing": "兩次確認缺檔",
                "immediate": "逐檔讀回一致",
                "final": "退出前複查一致",
                "control": "清單一致",
            }[tag]
            log(label + "   " + files.specs()[i].name)
    log("等待同一台相機回到 MSC。")
    returned = host.await_msc(device)
    require(device.same(returned) and device.entry != returned.entry, "replaced")
    return returned, result


def language(assets, enable, ask, log):
    files.validate_assets(assets)
    transport.prepare()
    device = host.identify(host.sony())
    mode = "enable" if enable else "check"
    if enable and sys.platform == "darwin":
        log("請在 Terminal 查看檢查結果。寫入語言設定前會要求另一項確認。")
    _, status = session(device, assets, mode, (), log, ask)
    return status


def run(assets, repair, ask, log, cancel):
    files.validate_assets(assets)
    require(not cancel.is_set(), "Cancelled.")
    transport.prepare()
    device = host.identify(host.sony())
    device, plan = session(device, assets, "scan", (), log)
    if not plan:
        return "matched"
    files.plan_mask("fill", plan)
    names = "\n".join(
        "%s   %s B" % (files.specs()[i].name, format(files.specs()[i].size, ",")) for i in plan
    )
    log("缺少檔案\n" + names)
    if not repair:
        return "missing"

    expires = time.monotonic() + 600
    approved = ask(
        "僅補齊以下缺檔，逐檔讀回。保持電源和 USB 連線。\n"
        "中斷寫入可能造成相機無法開機。已完成的檔案不會自動回復。\n\n" + names,
        "補齊 %d 檔" % len(plan),
    )
    require(
        approved is True and not cancel.is_set() and time.monotonic() < expires,
        "未確認本次補檔，或清單已過期。",
    )
    device, checked = session(device, assets, "fill", plan, log)
    require(checked == plan, "Final response does not match the approval.")
    host.unmount(device)
    log("現在可以關機。等存取燈熄滅再拔線，保持關機約 15 秒，接回原 USB 埠，開機選 MSC。")
    after = host.watch_restart(device, cancel, log)
    require(device.same(after) and device.entry != after.entry, "replaced")
    require(
        ask("確認你已實際關機再開機。下一步只會讀回清單與三檔。", "已重開機") is True
        and not cancel.is_set(),
        "Power cycle unconfirmed.",
    )
    _, missing = session(after, assets, "verify", (), log)
    require(not missing, "Post-restart verification failed.")
    return "verified"
