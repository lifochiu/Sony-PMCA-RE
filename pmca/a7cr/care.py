"""High-level integration with an installed A7CR Font Care controller.

The controller owns USB, Terminal authorization, file transfer, readback and
device identity. Never accept camera paths, file bytes or a plan from the CLI.
"""

from . import Stop, require
from .reference import CONTROL, FONTS


def controller():
    try:
        from a7cr_fontcare import flow
    except ImportError:
        raise Stop(
            "Install the local A7CR Font Care 1.2.0 controller first. "
            "No USB session started. See docs/A7CR-Fonts.md."
        ) from None
    specs = tuple((f.name, f.size, f.sha) for f in flow.FILES)
    require(
        flow.svc.VERSION == "1.2.0"
        and flow.svc.PROFILE == "2.01"
        and specs == tuple((f.name, f.size, f.sha256) for f in (CONTROL,) + FONTS),
        "Incompatible Font Care controller.",
    )
    return flow


def run(flow, root, repair, ask, log, cancel):
    session = flow.Session()
    session.root = root

    def operate(action, plan=()):
        # The controller independently validates the event order, the exact
        # file list, the live device, the source bytes and the authorization.
        first = len(session.events)
        try:
            session.operate(action, ("2.01", plan), log)
        finally:
            for event in session.events[first:]:
                log(event)

    try:
        require(not session.demo, "A simulation cannot authorize service.")
        session.inspect()
        operate("scan")
        if session.stage == "ok":
            require(session.body == ["match"] * 4, "Incomplete scan.")
            return "matched"
        plan = session.pending
        require(
            session.stage == "fill"
            and plan
            and all(type(i) is int for i in plan)
            and plan == tuple(i for i in (1, 2, 3) if i in plan)
            and session.body
            == ["match"] + ["missing" if i in plan else "match" for i in (1, 2, 3)],
            "No verified restore plan.",
        )
        names = "\n".join(
            "%s   %s B" % (FONTS[i - 1].name, format(FONTS[i - 1].size, ",")) for i in plan
        )
        log("Confirmed missing files\n" + names)
        if not repair:
            return "missing"
        approved = ask(
            "僅補齊以下缺檔，逐檔讀回。保持電源和 USB 連線。\n"
            "中斷寫入可能造成相機無法開機。已完成的檔案不會自動回復。\n\n" + names,
            "補齊 %d 檔" % len(plan),
        )
        require(approved is True, "No restore approved.")
        operate("fill", plan)
        require(
            session.stage == "restart" and session.body == ["match"] + ["final"] * 3,
            "Final verification incomplete. Keep USB connected.",
        )
        log("現在可以關機。等存取燈熄滅再拔線，保持關機約 15 秒，接回原 USB 埠，開機選 MSC。")
        session.reconnected(flow.watch_restart(session.device, cancel, log))
        require(
            ask("確認你已實際關機再開機。下一步只會讀回清單與三檔。", "已重開機") is True,
            "Power cycle unconfirmed.",
        )
        operate("verify")
        require(
            session.stage == "done" and session.body == ["match"] + ["persist"] * 3,
            "Post-restart verification incomplete.",
        )
        return "verified"
    except flow.Stop as error:
        raise Stop(
            flow.HELP.get(str(error), "Font Care did not finish. Check the camera.")
        ) from None
