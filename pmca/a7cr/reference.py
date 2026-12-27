"""Pinned ILCE-7CR 2.01 files shared by the local tool and PMCA. Stdlib only."""

import hashlib
import stat
import zlib
from collections import namedtuple
from pathlib import Path

File = namedtuple("File", ("name", "size", "crc32", "sha256"))
FONTS = (
    File(
        "Sony_DI_Icons.ttf",
        622344,
        "603c124b",
        "f4957fda675cad6c118c91297ed53828fbe4ef0ea28bc50ae2db3458bc5341c2",
    ),
    File(
        "MYingHeiC-Big5-SJ_wIcon.ltt",
        1150740,
        "4f5e5327",
        "25f3afa8008c6d038e5bf61582c06539a70786a2de1c74fe63e73814d468ab9f",
    ),
    File(
        "MYingHeiC-GB18030-SJ_wIcon.ltt",
        2054740,
        "df498135",
        "a8afccc2e226d5a519f3698796c2a76a0ad6e163f7e5fc9e35d5e89d58db3276",
    ),
)
CONTROL = File(
    "fontlist.dat",
    360,
    "4c479fac",
    "8bbce5ce2949bcaf48d2fd954cf9df5da8ee923a1bd87686f5948c6b499ffa9c",
)
MANIFEST = File(
    "appli.sum",
    2740,
    "f625de20",
    "f147c73c2c03c1ac3a8a62689f6297f694712502a3e1766830fec997705526e8",
)
DEST = File(
    "MainDest.txt",
    32,
    "0137ee30",
    "c8bfee4738a077bc773de91d8294814b4f9086b7359e88d53bcbc6ed7d3a96ad",
)
CONFIG = File(
    "config.yaml",
    582,
    "18555137",
    "3886acfec32e2703ee72b1d0dd053c51eab38cb008548ef325094152086cbfc6",
)

IMAGES = Path("0800_appli/tmp/images")
LIST_DIR = Path("0700_part_image/dev/nflasha15_unpacked/share/app")


def matches(spec, data):
    """Match one complete buffer, including its length."""
    return (
        len(data) == spec.size
        and "%08x" % zlib.crc32(data) == spec.crc32
        and hashlib.sha256(data).hexdigest() == spec.sha256
    )


def reference_files(root):
    return [
        (root.parent, CONFIG),
        (root / "0110_backup", DEST),
        (root / "0801_appli_sum", MANIFEST),
        (root / LIST_DIR, CONTROL),
        *((root / IMAGES, item) for item in FONTS),
    ]


def check(directory, spec):
    """Return a status for a named local file without exposing paths or file data."""
    path = directory / spec.name
    try:
        info = path.lstat()
    except FileNotFoundError:
        return "absent locally"
    except OSError:
        return "unreadable"
    if not stat.S_ISREG(info.st_mode):
        return "not a regular file"
    if info.st_size != spec.size:
        return "size differs"
    try:
        with path.open("rb") as stream:
            data = stream.read(spec.size + 1)
    except OSError:
        return "unreadable"
    if len(data) != spec.size:
        return "unstable read"
    return "match" if matches(spec, data) else "content differs"
