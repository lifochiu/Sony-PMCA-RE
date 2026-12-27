#!/usr/bin/env python3
"""Check ILCE-7CR 2.01 font resources in local files. No USB or network access."""

import argparse
import sys
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from pmca.a7cr import reference


def inspect(label, files):
    print(label)
    matched = True
    for directory, spec in files:
        status = reference.check(directory, spec)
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
    if not inspect("ILCE-7CR 2.01 reference", reference.reference_files(root)):
        print("Reference not verified. Skipping snapshot checks.")
        return 2
    if args.snapshot is None:
        print("Reference only. No camera or snapshot checked.")
        return 0
    ok = True
    for label, path in (("Local snapshot", args.snapshot),
                        ("Local post-restart snapshot", args.after_restart)):
        if path is not None:
            if not inspect(label, [(path, item) for item in (reference.CONTROL,) + reference.FONTS]):
                ok = False
    print("Local files only. This cannot establish the state of a camera or its menu.")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
