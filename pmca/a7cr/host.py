"""Device presence, same-camera checks and safe release of camera volumes."""

import hashlib
import plistlib
import re
import subprocess
import sys
import time
from collections import namedtuple

from . import Stop, require as need

MSC_PID = 0x0E86


def tree(n):
    yield n
    for c in n.get("IORegistryEntryChildren", []):
        yield from tree(c)


def command(args, timeout=15):
    result = subprocess.run(args, capture_output=True, timeout=timeout, check=False)
    need(result.returncode == 0, "system")
    return result.stdout


def sony():
    if sys.platform == "win32":
        from .windows import sony as windows_sony

        return windows_sony()
    need(sys.platform == "darwin", "system")
    raw = command(["/usr/sbin/ioreg", "-a", "-l", "-r", "-c", "IOUSBHostDevice"])
    devices = [n for n in plistlib.loads(raw) if n.get("idVendor") == 0x54C] if raw.strip() else []
    need(len(devices) <= 1, "multiple")
    return devices[0] if devices else None


class Attachment(namedtuple("_Attachment", "entry port identity")):
    __slots__ = ()

    def __repr__(self):
        return "<local camera>"

    def same(self, other):
        return self.identity == other.identity and self.port == other.port


def identify(node):
    need(node is not None, "absent")
    need(
        node.get("idVendor") == 0x54C
        and node.get("idProduct") == MSC_PID
        and node.get("USB Product Name") == "ILCE-7CR",
        "msc",
    )
    secret = node.get("USB Serial Number")
    need(
        isinstance(secret, str)
        and secret.strip()
        and node.get("locationID")
        and node.get("IORegistryEntryID"),
        "identity",
    )
    # Held for this window only. Never put identity into argv, a report or a file.
    return Attachment(
        int(node["IORegistryEntryID"]),
        int(node["locationID"]),
        hashlib.sha256(secret.encode("utf8")).digest(),
    )


def media_ids(dev):
    node = sony()
    need(identify(node) == dev, "replaced")
    ids = {n["BSD Name"] for n in tree(node) if n.get("BSD Name")}
    need(ids and all(re.fullmatch(r"disk[0-9]+(?:s[0-9]+)?", d) for d in ids), "media")
    return ids


def still_mounted(dev):
    if sys.platform == "win32":
        need(identify(sony()) == dev, "replaced")
        return False  # Only a driver-bound leaf is allowed, with no storage children.
    ids = media_ids(dev)
    mounted = command(["/sbin/mount"]).decode(errors="replace")
    return any(
        re.search(r"^/dev/" + re.escape(d) + r"(?:s[0-9]+)* on ", mounted, re.M) for d in ids
    )


def await_msc(dev, timeout=100):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        time.sleep(1)
        node = sony()
        if node and node.get("idProduct") == MSC_PID and node.get("IORegistryEntryID") != dev.entry:
            current = identify(node)
            need(dev.same(current), "replaced")
            time.sleep(8)
            need(identify(sony()) == current, "replaced")
            return current
    raise Stop("timeout")


def unmount(dev):
    """Normal unmount of this body's known removable media only. No force or whole-disk operation."""
    if sys.platform == "win32":
        need(not still_mounted(dev), "mounted")
        return
    group = media_ids(dev)
    if not still_mounted(dev):
        return
    pending = []
    for name in sorted(group):
        if re.fullmatch("disk[0-9]+", name):
            continue
        info = plistlib.loads(command(["/usr/sbin/diskutil", "info", "-plist", "/dev/" + name]))
        need(
            info.get("DeviceIdentifier") == name
            and info.get("ParentWholeDisk") in group
            and info.get("BusProtocol") == "USB"
            and info.get("Internal") is False
            and info.get("Removable") is True,
            "media",
        )
        if not info.get("MountPoint"):
            continue
        # Only regular removable FAT/exFAT partitions reported by this camera.
        need(
            info.get("FilesystemType") in ("exfat", "msdos")
            and isinstance(info.get("MountPoint"), str)
            and info["MountPoint"].startswith("/Volumes/"),
            "media",
        )
        pending.append(name)
    need(pending, "mounted")
    for name in pending:
        need(group == media_ids(dev), "replaced")
        done = subprocess.run(
            ["/usr/sbin/diskutil", "unmount", "/dev/" + name],
            capture_output=True,
            timeout=45,
            check=False,
        )
        need(done.returncode == 0, "busy")
    need(not still_mounted(dev), "mounted")


def watch_restart(original, cancel, update, timeout=600):
    """Observe OS registry only, no USB commands. Actual power off must be confirmed by owner."""
    misses = 0
    detached = False
    until = time.monotonic() + timeout
    while time.monotonic() < until and not cancel.wait(1):
        d = sony()
        if d is None:
            misses += 1
            if not detached and misses >= 3:
                detached = True
                update("已偵測到斷線。關機約 15 秒後接回同一個 USB 埠，開機選 MSC。")
            continue
        misses = 0
        if not detached:
            need(identify(d) == original, "cycle")
        elif d.get("idProduct") == MSC_PID:
            now = identify(d)
            need(original.same(now) and original.entry != now.entry, "replaced")
            if cancel.wait(6):
                break
            need(identify(sony()) == now, "replaced")
            return now
    raise Stop("cycle")
