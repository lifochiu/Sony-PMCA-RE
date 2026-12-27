"""Maintenance of four fixed stock resources in an authenticated PMCA session."""

import struct

from . import reference, require

FONTS = (1, 2, 3)
MISSING = 0x10000006
READ_ERROR = "讀取失敗，不能確認缺檔。請保留現有語言。"
PATHS = ("/usr/share/app/fontlist.dat",) + tuple("/tmp/images/" + f.name for f in reference.FONTS)


def specs():
    return (reference.CONTROL,) + reference.FONTS


def validate_assets(assets):
    require(type(assets) is tuple and len(assets) == 4, "Invalid reference set.")
    for i, item in enumerate(specs()):
        require(
            type(assets[i]) is bytes and reference.matches(item, assets[i]),
            "Invalid reference bytes for " + item.name,
        )


def plan_mask(mode, plan):
    require(
        mode in ("scan", "fill", "verify")
        and type(plan) is tuple
        and all(type(i) is int for i in plan)
        and plan == tuple(i for i in FONTS if i in plan)
        and bool(plan) == (mode == "fill"),
        "Invalid file approval.",
    )
    return "".join(map(str, plan)) or "-"


def _response(result):
    status, packet = result
    require(status == 0 and isinstance(packet, bytes) and len(packet) >= 4, READ_ERROR)
    return struct.unpack_from("<I", packet)[0], packet[4:]


class StockFiles:
    """Only canonical paths, through the authenticated file service.

    No user-supplied path, path rewriting, arbitrary payload or fallback on
    access denial. Only a successful selection may yield a missing read.
    """

    def __init__(self, camera, assets, mode, plan):
        validate_assets(assets)
        plan_mask(mode, plan)
        self._device = camera.dev
        self._assets = assets
        self._remaining = list(plan)

    def _select(self, index):
        require(type(index) is int and 0 <= index < len(PATHS), "Invalid resource.")
        name = PATHS[index].encode("ascii")
        code, _ = _response(
            self._device.sendSenserPacket(
                0x40, struct.pack("<HH", 0x1001, 15) + b"\0" + name + b"\0"
            )
        )
        require(code == 0, "相機拒絕選取標準檔案路徑，已停止。")

    def observe(self, index):
        self._select(index)
        code, data = _response(
            self._device.sendSenserPacket(0x40, struct.pack("<HH", 0x1001, 17) + b"\0\xff\0")
        )
        if index in FONTS and code == MISSING and data == b"":
            return "missing"
        require(code == 0 and data, READ_ERROR)
        require(
            data == self._assets[index] and reference.matches(specs()[index], data),
            "內容不同，禁止覆寫 " + specs()[index].name,
        )
        return "match"

    def restore(self, index):
        require(
            type(index) is int and self._remaining and self._remaining[0] == index,
            "Unapproved or repeated file.",
        )
        self._remaining.pop(0)
        require(self.observe(index) == "missing", "檔案狀態已改變，停止補檔。")
        data = self._assets[index]
        require(reference.matches(specs()[index], data), "Reference changed.")
        self._select(index)
        code, _ = _response(
            self._device.sendSenserPacket(0x40, struct.pack("<HH", 0x1001, 16) + b"\0\xff\0" + data)
        )
        require(code == 0, "未收到成功的寫入回應，請勿重試。")
        require(self.observe(index) == "match", "逐檔讀回失敗，停止補檔。")


def operate(camera, assets, mode, approved, emit):
    storage = StockFiles(camera, assets, mode, approved)

    def control():
        require(storage.observe(0) == "match", "Control does not match.")
        emit("control", 0)

    control()
    missing = []
    for i in FONTS:
        state = storage.observe(i)
        if state == "missing":
            require(storage.observe(i) == "missing", "兩次缺檔狀態不符。")
            missing.append(i)
        emit(state, i)
    control()
    if mode == "scan":
        return
    if mode == "verify":
        require(not missing, "重開後未保留全部字型，請勿切換語言。")
        return

    require(tuple(missing) == approved, "缺檔清單已改變，請重新檢查。")
    for i in approved:
        storage.restore(i)
        emit("immediate", i)
    for i in FONTS:
        require(storage.observe(i) == "match", "退出前複查失敗。")
        emit("final", i)
    control()


def validate(events, mode, approved):
    """Never advance on a stale, partial, reordered or extra worker event."""
    plan_mask(mode, approved)
    require(isinstance(events, list) and len(events) <= 16, "Invalid service result.")
    result = []
    for pair in events:
        require(
            type(pair) in (tuple, list)
            and len(pair) == 2
            and type(pair[0]) is str
            and type(pair[1]) is int,
            "Invalid service event.",
        )
        result.append(tuple(pair))
    absent = tuple(i for i in FONTS if ("missing", i) in result)
    expected = [("service", 0), ("control", 0)]
    expected += [("missing" if i in absent else "match", i) for i in FONTS]
    expected.append(("control", 0))
    if mode == "fill":
        require(absent == approved, "Restore result does not match approval.")
        expected += [("immediate", i) for i in approved]
        expected += [("final", i) for i in FONTS] + [("control", 0)]
    if mode == "verify":
        require(not absent, "Post-restart check failed.")
    require(result == expected + [("closed", 0)], "Incomplete service result.")
    return absent
