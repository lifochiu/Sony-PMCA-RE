"""Pinned ILCE-7CR 2.01 files shared by the local tool and PMCA. Stdlib only."""

import hashlib
import stat
import zlib
from collections import namedtuple
from pathlib import Path

from . import Stop, require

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


def _read(directory, spec):
    path = directory / spec.name
    try:
        info = path.lstat()
    except FileNotFoundError:
        return "absent locally", None
    except OSError:
        return "unreadable", None
    if not stat.S_ISREG(info.st_mode):
        return "not a regular file", None
    if info.st_size != spec.size:
        return "size differs", None
    try:
        with path.open("rb") as stream:
            data = stream.read(spec.size + 1)
    except OSError:
        return "unreadable", None
    if len(data) != spec.size:
        return "unstable read", None
    return ("match", data) if matches(spec, data) else ("content differs", None)


def check(directory, spec):
    """Return a status for a named local file without exposing paths or file data."""
    return _read(directory, spec)[0]


# Byte positions in ONE fingerprinted stock archive. The control is inside
# a partition image. No archive member is extracted, followed, or executed.
ARCHIVE = (1134543360, "09b5d53fc278810b3fc970cf3037332c58b9f23ce7017077b68419ea0c7f1bd6")
BODYDATA = (1140252120, "6f0e088e2aea121fcb6fc32bf57b225c68705939a284741d529d477f0ad90128")
OFFSETS = (6144, 1134371328, 386075648, 1133708288, 1130501120, 1131652608)


def _fingerprint(stream, profile):
    length, digest = profile
    require(
        stream.seek(0, 2) == length, "Unexpected package size. Only ILCE-7CR 2.01 is supported."
    )
    stream.seek(0)
    h = hashlib.sha256()
    for block in iter(lambda: stream.read(1024 * 1024), b""):
        h.update(block)
    require(h.hexdigest() == digest, "Package does not match the ILCE-7CR 2.01 reference.")


def _package(path, log):
    require(stat.S_ISREG(path.lstat().st_mode), "Choose a regular local file.")
    with path.open("rb") as stream:
        if path.name.upper() == "BODYDATA.DAT":
            _fingerprint(stream, BODYDATA)
            log("BODYDATA.DAT  2.01  match")
            return None
        _fingerprint(stream, ARCHIVE)
        log("firmware.tar  2.01  match")
        resources = []
        for i, spec in enumerate((DEST, MANIFEST, CONTROL) + FONTS):
            stream.seek(OFFSETS[i])
            data = stream.read(spec.size)
            require(matches(spec, data), "Invalid archive resource: " + spec.name)
            resources.append(data)
            log("%-33s match" % spec.name)
        return tuple(resources[2:])


def load(source, log):
    """Read the source once and retain only four immutable verified buffers."""
    source = Path(source)
    try:
        dat = source.name.upper() == "BODYDATA.DAT" and not source.is_dir()
        if dat:
            _package(source, log)
            source = source.parent
        if not source.is_dir():
            return _package(source, log)
        for base in (source, source / "unpacked"):
            root = (
                base / "firmware.tar_unpacked"
                if (base / "firmware.tar_unpacked").is_dir()
                else base
            )
            if (root / IMAGES).is_dir():
                data = []
                for directory, spec in reference_files(root):
                    status, raw = _read(directory, spec)
                    log("%-33s %s" % (spec.name, status))
                    require(status == "match", "Reference failed. No device session started.")
                    data.append(raw)
                return tuple(data[3:])
            if (base / "firmware.tar").is_file():
                return _package(base / "firmware.tar", log)
        if not dat and (source / "BODYDATA.DAT").is_file():
            _package(source / "BODYDATA.DAT", log)
        raise Stop(
            "請提供原廠 2.01 firmware.tar 或完整解包目錄。單一 BODYDATA.DAT 只能核對版本，無法直接讀取字型。"
        )
    except OSError:
        raise Stop("Cannot read the local reference. No USB session started.") from None
