"""Self-contained tests with synthetic files, no Sony firmware required."""

import hashlib
import io
import sys
import tempfile
import unittest
import zlib
from contextlib import ExitStack, redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from pmca.a7cr import reference as fonts
from tools import a7cr_fonts


def sample(name):
    data = ("fixture " + name).encode("ascii")
    spec = fonts.File(name, len(data), "%08x" % zlib.crc32(data),
                      hashlib.sha256(data).hexdigest())
    return spec, data


class LocalCheck(unittest.TestCase):
    def setUp(self):
        ctx = ExitStack()
        self.addCleanup(ctx.close)
        home = Path(ctx.enter_context(tempfile.TemporaryDirectory()))
        self.root = home / "firmware.tar_unpacked"
        self.before = home / "first"
        self.after = home / "second"
        self.before.mkdir()
        self.after.mkdir()
        for key, folder in (("CONFIG", home), ("DEST", self.root / "0110_backup"),
                            ("MANIFEST", self.root / "0801_appli_sum"),
                            ("CONTROL", self.root / fonts.LIST_DIR)):
            spec, data = sample(getattr(fonts, key).name)
            ctx.enter_context(patch.object(fonts, key, spec))
            folder.mkdir(parents=True, exist_ok=True)
            (folder / spec.name).write_bytes(data)
        images = self.root / fonts.IMAGES
        images.mkdir(parents=True)
        fixtures = [sample(original.name) for original in fonts.FONTS]
        ctx.enter_context(patch.object(fonts, "FONTS", tuple(x[0] for x in fixtures)))
        for spec, data in fixtures:
            (images / spec.name).write_bytes(data)
        for folder in (self.before, self.after):
            for spec in (fonts.CONTROL,) + fonts.FONTS:
                (folder / spec.name).write_bytes(sample(spec.name)[1])

    def invoke(self, *extra):
        output = io.StringIO()
        with redirect_stdout(output):
            result = a7cr_fonts.main([str(self.root)] + [str(a) for a in extra])
        self.assertNotIn(str(self.root.parent), output.getvalue())
        return result, output.getvalue()

    def test_reference_only_is_explicit(self):
        rc, text = self.invoke()
        self.assertEqual(rc, 0)
        self.assertIn("Reference only", text)
        self.assertEqual(text.count("match"), 7)

    def test_reference_mismatch_blocks_snapshot(self):
        for path in (self.root.parent / fonts.CONFIG.name,
                     self.root / "0110_backup" / fonts.DEST.name,
                     self.root / "0801_appli_sum" / fonts.MANIFEST.name,
                     self.root / fonts.LIST_DIR / fonts.CONTROL.name,
                     self.root / fonts.IMAGES / fonts.FONTS[0].name):
            with self.subTest(name=path.name):
                data = path.read_bytes()
                path.write_bytes(b"x" + data[1:])
                rc, text = self.invoke("--snapshot", self.before)
                self.assertEqual(rc, 2)
                self.assertNotIn("Local snapshot", text)
                path.write_bytes(data)

    def test_complete_snapshots(self):
        rc, text = self.invoke("--snapshot", self.before, "--after-restart", self.after)
        self.assertEqual(rc, 0)
        self.assertEqual(text.count("match"), 15)

    def test_three_files_absent_locally(self):
        for spec in fonts.FONTS:
            (self.before / spec.name).unlink()
        rc, text = self.invoke("--snapshot", self.before, "--after-restart", self.after)
        self.assertEqual(rc, 1)
        self.assertEqual(text.count("absent locally"), 3)
        self.assertIn("Local post-restart snapshot", text)

    def test_bad_control_and_post_restart_corruption(self):
        (self.before / fonts.CONTROL.name).write_bytes(b"")
        path = self.after / fonts.FONTS[1].name
        path.write_bytes(b"x" + path.read_bytes()[1:])
        rc, text = self.invoke("--snapshot", self.before, "--after-restart", self.after)
        self.assertEqual(rc, 1)
        self.assertIn("size differs", text)
        self.assertIn("content differs", text)

    def test_read_failure_is_not_absence(self):
        with patch.object(Path, "open", side_effect=PermissionError("private path")):
            self.assertEqual(fonts.check(self.before, fonts.CONTROL), "unreadable")

    def test_non_regular_file(self):
        path = self.before / fonts.CONTROL.name
        path.unlink()
        path.mkdir()
        self.assertEqual(fonts.check(self.before, fonts.CONTROL), "not a regular file")

    def test_symlink_is_not_followed(self):
        path = self.before / fonts.CONTROL.name
        path.unlink()
        try:
            path.symlink_to(self.after / fonts.CONTROL.name)
        except (OSError, NotImplementedError):
            self.skipTest("No symlink support")
        self.assertEqual(fonts.check(self.before, fonts.CONTROL), "not a regular file")

    def test_duplicate_or_unpaired_restart_input(self):
        for args in (["--after-restart", self.after],
                     ["--snapshot", self.before, "--after-restart", self.before]):
            with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as error:
                self.invoke(*args)
            self.assertEqual(error.exception.code, 2)

    def test_sha256_is_required_even_if_crc_matches(self):
        spec = fonts.FONTS[0]._replace(sha256="0" * 64)
        self.assertEqual(fonts.check(self.before, spec), "content differs")


if __name__ == "__main__":
    unittest.main()
