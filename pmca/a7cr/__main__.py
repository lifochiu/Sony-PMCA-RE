"""Use the A7CR workflow without loading PMCA's app-store or USB dependencies at startup."""

import argparse
import sys

from ..commands import a7cr


def main(argv=None):
    parser = argparse.ArgumentParser(description="Japanese ILCE-7CR 2.01 Chinese menu")
    parser.add_argument("firmware", nargs="?", help="firmware.tar or firmware.tar_unpacked")
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument(
        "--gui", action="store_true", help="open the Tk workflow, offline by default"
    )
    modes.add_argument("--action", choices=list(a7cr.ACTIONS), default="local")
    args = parser.parse_args(argv)
    if args.gui:
        from ..ui import UiRoot
        from ..ui.a7cr import ChineseMenu

        root = UiRoot()
        root.withdraw()
        window = ChineseMenu(root, args.firmware or "", standalone=True)
        root.wait_window(window)
        root.destroy()
        return 0
    if not args.firmware:
        parser.error("supply a firmware source or use --gui")
    if args.action != "local" and not sys.stdin.isatty():
        parser.error("Live A7CR actions require an interactive terminal.")
    return a7cr.run(args.firmware, args.action)


if __name__ == "__main__":
    sys.exit(main())
