#!/usr/bin/env python3
"""Prepare the optional, unprivileged macOS Font Care 1.2.0 controller offline.

Use only with your own matching local release including its Python sources.
The signed application remains intact and owns all privileged operations.
No module from the supplied directory is imported by this tool.
"""

import argparse
import hashlib
import inspect
import os
import subprocess
import sys
import tempfile
from pathlib import Path

APP_NAME = "A7CR Font Care 1.2.0"
FLOW = "4f5d8ed263c0205c72d72fca4f3b4362d05d9ab7e5b2448f859531b00ac1228e"
SERVICE = "03034a5df8be00d700b525604649f351775364f6048544dc28b8e5e0fd53ed56"
EXECUTABLE = "15b6128863dd04b097712f971c746ba9e3df534d81dee29def9fdb97b3873fd6"
RESOURCES = "ac3fb375055f4db131b72de2c97e7c869b3cb8f9cca8ff5b53e8eecd0cb13194"


def pinned(path, expected):
    if path.is_symlink() or not path.is_file() or path.stat().st_size > 200000:
        raise ValueError("Expected a regular source file")
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != expected:
        raise ValueError("Unexpected source version")
    return data.decode("utf-8")


def bind(release, destination):
    if sys.platform != "darwin" or os.geteuid() == 0:
        raise ValueError("Use a normal macOS account")
    root = Path(__file__).resolve().parents[1]
    if root == destination or root in destination.parents:
        raise ValueError("Choose a location outside the checkout")
    app = release / (APP_NAME + ".app")
    sources = release / "Python/src"
    service = pinned(sources / "service.py", SERVICE)
    flow = pinned(sources / "flow.py", FLOW)
    check_app(app)
    # Only retain the existing unprivileged controller and its dependencies.
    # Exclude all USB implementations, worker entry points and local defaults.
    client = (
        service[: service.index("def resources(")]
        + service[service.index("def plan_mask(") : service.index("def record_camera(")]
        + service[service.index("def tree(") : service.index("def use_owner_tools(")]
        + service[service.index("def intent_digest(") : service.index("@contextlib.contextmanager")]
    )
    client = "".join(
        line
        for line in client.splitlines(True)
        if not line.startswith(("SONY =", "DEFAULT_ROOT =", "UNPACKED ="))
    )
    # The controller normally relaunches itself. Bind this source build only
    # to the original signed app. Its own frozen-helper checks still apply.
    flow = flow.replace("import service as svc", "from . import service as svc")
    flow = flow.replace("from service import", "from .service import")
    flow = (
        flow[: flow.index("LOCAL = ")]
        + "from .binding import APP, ASSET, SERVICE, check_app\nLOCAL = None\n\n\n"
        "def runtime(home, write):\n    check_app(APP)\n\n\n" + flow[flow.index("def prepare(") :]
    )
    flow = (
        flow[: flow.index('    if getattr(sys, "frozen"')]
        + '    need(svc.digest(script) == SERVICE, "source")\n'
        + flow[flow.index("    for i, raw in enumerate(package.data)") :]
    )
    flow = flow.replace(
        "app = Path(sys.executable).resolve()", 'app = APP / "Contents/MacOS" / APP.stem'
    )
    flow = flow.replace('and getattr(sys, "frozen", False)', "and check_app(APP)")
    flow = flow.replace("svc.check_environment(Path.home(), True)", "check_app(APP)")
    binding = (
        "from pathlib import Path\nimport hashlib, os, subprocess, sys\n"
        "APP = Path(%r)\nASSET = APP / 'Contents/Resources/assets/service.py'\n"
        "EXECUTABLE = %r\nRESOURCES = %r\nSERVICE = %r\n"
        % (str(app), EXECUTABLE, RESOURCES, SERVICE)
    )
    binding += inspect.getsource(check_app)
    package = destination / "a7cr_fontcare"
    if package.exists():
        raise ValueError("Choose an unused destination")
    destination.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=destination) as temp:
        folder = Path(temp) / package.name
        folder.mkdir(mode=0o700)
        for name, source in (
            ("__init__", ""),
            ("service", client),
            ("flow", flow),
            ("binding", binding),
        ):
            compile(source, name, "exec")
            (folder / (name + ".py")).write_text(source, encoding="utf-8")
        folder.rename(package)


def check_app(app):
    if sys.platform != "darwin" or os.geteuid() == 0 or app.is_symlink():
        raise ValueError("Expected a local macOS app and a normal account")
    contents = app / "Contents"
    for file, digest in (
        (contents / "MacOS" / app.stem, EXECUTABLE),
        (contents / "_CodeSignature/CodeResources", RESOURCES),
        (contents / "Resources/assets/service.py", SERVICE),
    ):
        if file.is_symlink() or not file.is_file() or file.stat().st_size > 128 * 1024 * 1024:
            raise ValueError("Invalid bundle")
        if hashlib.sha256(file.read_bytes()).hexdigest() != digest:
            raise ValueError("Unexpected app version")
    subprocess.run(
        ["/usr/bin/codesign", "--verify", "--deep", "--strict", str(app)],
        check=True,
        timeout=30,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    return True


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("release", type=Path, help="local 1.2.0 folder containing .app and Python/")
    parser.add_argument("destination", type=Path, help="private Python path outside the repository")
    args = parser.parse_args()
    try:
        bind(args.release.resolve(), args.destination.resolve())
    except (OSError, ValueError, subprocess.SubprocessError):
        sys.exit(
            "Binding failed. Check the original 1.2.0 release and choose a new private directory."
        )
    print("Local controller prepared. No camera or network access.")
