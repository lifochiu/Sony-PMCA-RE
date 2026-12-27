"""Windows-only PnP metadata. No driver management, volume changes or traffic here."""

import ctypes as ct
import hashlib
import re
import sys
import uuid

from . import require as need
from .host import MSC_PID

USB_BINDINGS = {"winusb", "libusbk", "libusb0"}


def single(nodes):
    """Translate one non-interface Sony device. Never persist the ID or full location."""
    need(len(nodes) <= 1, "multiple")
    if not nodes:
        return None
    row = nodes[0]
    pid = row["product"]
    need(pid in (MSC_PID, 0x0336), "msc")
    need(row["location"] and row["arrival"] > 0, "identity")
    need(row["driver"].casefold() in USB_BINDINGS and row["leaf"], "win_driver")
    if pid == MSC_PID:
        need(row["model"].strip().upper() == "ILCE-7CR", "msc")
        # No fallback to a location-generated instance suffix.
        need(row["instance"] and "&" not in row["instance"], "identity")
    return {
        "idVendor": 0x054C,
        "idProduct": pid,
        "USB Product Name": row["model"].strip().upper(),
        "USB Serial Number": row["instance"],
        "locationID": int.from_bytes(
            hashlib.sha256(row["location"].upper().encode()).digest()[:8], "big"
        ),
        "IORegistryEntryID": row["arrival"],
    }


class PropertyKey(ct.Structure):
    _fields_ = [("guid", ct.c_ubyte * 16), ("pid", ct.c_uint32)]


def sony():
    need(sys.platform == "win32", "system")
    cm = ct.WinDLL("cfgmgr32.dll", winmode=0x800)
    u = ct.c_uint32
    ref = ct.byref
    enum = ct.c_wchar_p("USB")
    length = u()
    flags = 0x101  # Present nodes of this enumerator
    need(
        cm.CM_Get_Device_ID_List_SizeW(ref(length), enum, flags) == 0
        and 0 < length.value < 1048576,
        "system",
    )
    buf = ct.create_unicode_buffer(length.value)
    need(cm.CM_Get_Device_ID_ListW(enum, buf, length, flags) == 0, "system")
    hits = []
    for name in buf[:].split("\0"):
        parts = name.split("\\")
        if (
            len(parts) != 3
            or not parts[1].upper().startswith("VID_054C&")
            or "&MI_" in parts[1].upper()
        ):
            continue
        pid = re.fullmatch(r"VID_054C&PID_([0-9A-Fa-f]{4})", parts[1], re.I)
        need(pid, "identity")
        hits.append((name, int(pid.group(1), 16), parts[2]))
    need(len(hits) <= 1, "multiple")
    if not hits:
        return None
    name, product, instance = hits[0]
    dn = u()
    need(cm.CM_Locate_DevNodeW(ref(dn), ct.c_wchar_p(name), 0) == 0, "identity")

    def value(guid, index, kind):
        key = PropertyKey((ct.c_ubyte * 16).from_buffer_copy(uuid.UUID(guid).bytes_le), index)
        data = ct.create_string_buffer(32768)
        size = u(len(data))
        typ = u()
        rc = cm.CM_Get_DevNode_PropertyW(dn, ref(key), ref(typ), data, ref(size), 0)
        need(
            rc == 0 and typ.value == kind and 0 < size.value <= len(data),
            "win_driver" if index == 6 else "identity",
        )
        raw = data.raw[: size.value]
        if kind == 0x10:
            need(len(raw) == 8, "identity")
            return int.from_bytes(raw, "little")
        return raw.decode("utf-16-le").split("\0")[0]

    guid = "a45c254e-df1c-4efd-8020-67d146a850e0"
    status, problem = u(), u()
    need(
        cm.CM_Get_DevNode_Status(ref(status), ref(problem), dn, 0) == 0
        and status.value & 8
        and not problem.value,
        "win_driver",
    )
    leaf = cm.CM_Get_Child(ref(u()), dn, 0) == 0x0D  # CR_NO_SUCH_DEVNODE
    return single(
        [
            dict(
                product=product,
                instance=instance,
                leaf=leaf,
                driver=value(guid, 6, 0x12),
                location=value(guid, 37, 0x2012),
                arrival=value("83da6326-97a6-4088-9453-a1923f573b29", 102, 0x10),
                model=value("540b947e-8b40-45bc-a8a2-6a0b894cbda2", 4, 0x12)
                if product == MSC_PID
                else "",
            )
        ]
    )
