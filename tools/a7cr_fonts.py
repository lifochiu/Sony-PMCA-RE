#!/usr/bin/env python3
"""Check ILCE-7CR 2.01 font resources in local files. No USB or network access."""

import argparse
import hashlib
import stat
import sys
import zlib
from collections import namedtuple
from pathlib import Path

File = namedtuple("File", ("name", "size", "crc32", "sha256"))
FONTS = (
    File("Sony_DI_Icons.ttf", 622344, "603c124b",
         "f4957fda675cad6c118c91297ed53828fbe4ef0ea28bc50ae2db3458bc5341c2"),
    File("MYingHeiC-Big5-SJ_wIcon.ltt", 1150740, "4f5e5327",
         "25f3afa8008c6d038e5bf61582c06539a70786a2de1c74fe63e73814d468ab9f"),
    File("MYingHeiC-GB18030-SJ_wIcon.ltt", 2054740, "df498135",
         "a8afccc2e226d5a519f3698796c2a76a0ad6e163f7e5fc9e35d5e89d58db3276"),
)
CONTROL = File("fontlist.dat", 360, "4c479fac",
               "8bbce5ce2949bcaf48d2fd954cf9df5da8ee923a1bd87686f5948c6b499ffa9c")
MANIFEST = File("appli.sum", 2740, "f625de20",
                "f147c73c2c03c1ac3a8a62689f6297f694712502a3e1766830fec997705526e8")
DEST = File("MainDest.txt", 32, "0137ee30",
            "c8bfee4738a077bc773de91d8294814b4f9086b7359e88d53bcbc6ed7d3a96ad")
CONFIG = File("config.yaml", 582, "18555137",
              "3886acfec32e2703ee72b1d0dd053c51eab38cb008548ef325094152086cbfc6")

IMAGES = Path("0800_appli/tmp/images")
LIST_DIR = Path("0700_part_image/dev/nflasha15_unpacked/share/app")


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
    if ("%08x" % zlib.crc32(data) != spec.crc32 or
            hashlib.sha256(data).hexdigest() != spec.sha256):
        return "content differs"
    return "match"


def inspect(label, files):
    print(label)
    matched = True
    for directory, spec in files:
        status = check(directory, spec)
        print("  %-33s %s" % (spec.name, status))
        if status != "match":
            matched = False
    return matched


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("firmware", type=Path,
                        help="local firmware.tar_unpacked directory with config.yaml beside it")
    parser.add_argument("--snapshot", type=Path, metavar="DIR",
                        help="local directory containing fontlist.dat and the three fonts")
    parser.add_argument("--after-restart", type=Path, metavar="DIR",
                        help="second local set collected independently after a restart")
    args = parser.parse_args(argv)
    if args.after_restart and not args.snapshot:
        parser.error("--after-restart requires --snapshot")
    root = args.firmware
    if args.after_restart:
        try:
            if args.snapshot.samefile(args.after_restart):
                parser.error("supply two distinct local directories")
        except OSError:
            print("Cannot identify both local directories.", file=sys.stderr)
            return 2
    if not inspect("ILCE-7CR 2.01 reference", [
            (root.parent, CONFIG), (root / "0110_backup", DEST),
            (root / "0801_appli_sum", MANIFEST), (root / LIST_DIR, CONTROL),
            *((root / IMAGES, item) for item in FONTS)]):
        print("Reference not verified. Skipping snapshot checks.")
        return 2
    if args.snapshot is None:
        print("Reference only. No camera or snapshot checked.")
        return 0
    ok = True
    for label, path in (("Local snapshot", args.snapshot),
                        ("Local post-restart snapshot", args.after_restart)):
        if path is not None:
            if not inspect(label, [(path, item) for item in (CONTROL,) + FONTS]):
                ok = False
    print("Local files only. This cannot establish the state of a camera or its menu.")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
