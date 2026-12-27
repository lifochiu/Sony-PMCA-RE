"""Offline integration tests. No camera data, USB drivers, or elevation."""

import hashlib
import io
import struct
import sys
import threading
import unittest
import zlib
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from pmca.a7cr import Stop, care, native, reference
from pmca.backup import BackupFile
from pmca.commands import a7cr


def fake_backup(values=b"\x02\x02", region=native.REGION, attr=0):
    """Synthetic BK4 with two one-byte properties and an unrelated sentinel."""
    block, prop = divmod(native.CHINESE[0], 65536)
    table = 0x100 + 6 * (block + 1)
    count = prop + 2
    offset = table + 6 * count
    data = bytearray(offset + 3)
    struct.pack_into("<4sIIII", data, 12, b"BK4", block + 1, count, offset, 3)
    struct.pack_into("32s", data, 0xC0, region.encode("ascii"))
    struct.pack_into("<HI", data, 0x100 + block * 6, count, 0)
    for index in (0, 1):
        struct.pack_into(
            "<HI", data, table + 6 * (prop + index), attr, (1 << 24) | (offset + index)
        )
    data[offset:] = values + b"!"
    struct.pack_into("<I", data, 0x20, sum(data))
    return bytes(data)


class Camera:
    """The real PMCA parser and patch interface run against in-memory bytes."""

    def __init__(self):
        self.data = fake_backup()
        self.writes = []
        self.reads = []

    def getBackupData(self):
        return self.data

    def setBackupData(self, value):
        self.writes.append(value)
        self.data = value

    def readFile(self, path, out):
        self.reads.append(path)
        out.write(Path(path).name.encode("ascii"))


def fixture(spec):
    data = spec.name.encode("ascii")
    return spec._replace(
        size=len(data), crc32="%08x" % zlib.crc32(data), sha256=hashlib.sha256(data).hexdigest()
    )


class NativeTests(unittest.TestCase):
    def setUp(self):
        for key, value in (
            ("CONTROL", fixture(reference.CONTROL)),
            ("FONTS", tuple(map(fixture, reference.FONTS))),
        ):
            swap = patch.object(reference, key, value)
            swap.start()
            self.addCleanup(swap.stop)
        self.camera = Camera()
        self.ask = Mock(return_value=True)

    def run_check(self, enable=True):
        return native.check_camera(self.camera, enable, self.ask, lambda text: None)

    def test_inspect_is_read_only_and_checks_the_control_twice(self):
        self.assertEqual(self.run_check(False), "hidden")
        self.assertEqual(
            self.camera.reads,
            ["/usr/share/app/fontlist.dat"]
            + ["/tmp/images/" + f.name for f in reference.FONTS]
            + ["/usr/share/app/fontlist.dat"],
        )
        self.ask.assert_not_called()
        self.assertFalse(self.camera.writes)

    def test_enable_changes_only_the_missing_flags_and_checksum(self):
        for flags in (b"\x02\x02", b"\x01\x02", b"\x02\x01"):
            with self.subTest(flags=flags):
                self.camera = Camera()
                self.camera.data = fake_backup(flags)
                self.assertEqual(self.run_check(), "enabled")
                self.assertEqual(self.ask.call_args[0][1], "ENABLE CHINESE")
                self.assertEqual(self.camera.writes, [fake_backup(b"\x01\x01")])
                self.assertEqual(len(self.camera.reads), 10)
                self.assertEqual(
                    BackupFile(io.BytesIO(self.camera.data)).getRegion(), native.REGION
                )

    def test_ready_never_prompts_or_writes(self):
        self.camera.data = fake_backup(b"\x01\x01")
        self.assertEqual(self.run_check(), "ready")
        self.ask.assert_not_called()
        self.assertFalse(self.camera.writes)

    def test_wrong_model_bad_flag_or_protected_property(self):
        for data in [
            fake_backup(region="CX89801_CN2"),
            fake_backup(b"\x01\x00"),
            fake_backup(attr=1),
        ]:
            self.camera.data = data
            with self.assertRaises(Stop):
                self.run_check()
        self.ask.assert_not_called()
        self.assertFalse(self.camera.writes)

    def test_error_128_empty_read_and_corrupt_control_never_mean_missing(self):
        for response in (Exception("Senser file control error 128"), b"", b"unexpected"):

            def read(path, out, response=response):
                if isinstance(response, Exception):
                    raise response
                out.write(response)

            self.camera.readFile = read
            with self.assertRaises(Stop):
                self.run_check()
        self.ask.assert_not_called()
        self.assertFalse(self.camera.writes)

    def test_false_confirmation_is_not_approval(self):
        self.ask.return_value = False
        with self.assertRaises(Stop):
            self.run_check()
        self.assertFalse(self.camera.writes)

    def test_cancel_or_timeout_before_patch(self):
        self.ask.side_effect = Stop("cancel")
        with self.assertRaises(Stop):
            self.run_check()
        self.ask.side_effect = None
        with patch.object(native.time, "monotonic", side_effect=[0, 121]), self.assertRaises(Stop):
            self.run_check()
        self.assertFalse(self.camera.writes)

    def test_data_or_files_changed_during_confirmation(self):
        self.ask.side_effect = lambda *_: setattr(self.camera, "data", fake_backup(b"\x01\x02"))
        with self.assertRaises(Stop):
            self.run_check()
        self.ask.side_effect = lambda *_: setattr(self.camera, "readFile", Mock())
        with self.assertRaises(Stop):
            self.run_check()
        self.assertFalse(self.camera.writes)

    def test_failed_setting_readback_does_not_retry(self):
        self.camera.setBackupData = Mock()
        with self.assertRaisesRegex(Exception, "Cannot overwrite"):
            self.run_check()
        self.camera.setBackupData.assert_called_once()


class PreflightTests(unittest.TestCase):
    def test_msc_model_and_version_before_service(self):
        camera = Mock()
        camera.getCameraInfo.return_value.modelName = "ILCE-7CR"
        updater = Mock()
        updater.getFirmwareVersion.return_value = ("2.01", "")
        mock = SimpleNamespace(
            SonyMscExtCmdDevice=Camera,
            SonyExtCmdCamera=lambda _: camera,
            SonyUpdaterCamera=lambda _: updater,
        )
        with patch.dict(sys.modules, {"pmca.usb.sony": mock}):
            native.preflight(Camera())
            for bad in (None, object()):
                with self.assertRaises(Stop):
                    native.preflight(bad)
            updater.getFirmwareVersion.return_value = ("2.02", "")
            with self.assertRaises(Stop):
                native.preflight(Camera())
            updater.getFirmwareVersion.return_value = ("2.01", "")
            camera.getCameraInfo.return_value.modelName = "ILCE-7CM2"
            with self.assertRaises(Stop):
                native.preflight(Camera())
            camera.getCameraInfo.side_effect = RuntimeError("sensitive")
            with self.assertRaisesRegex(Stop, "Cannot confirm"):
                native.preflight(Camera())


class FakeSession:
    def __init__(self, missing=(1, 2, 3)):
        self.demo = False
        self.device = object()
        self.pending = missing
        self.events = []
        self.calls = []
        self.fail = ""

    def inspect(self):
        self.stage = "scan"

    def operate(self, mode, consent, log):
        assert self.stage == mode
        self.calls.append((mode, consent))
        if self.fail == mode:
            raise ValueError("transport")
        if mode == "scan":
            self.stage = "fill" if self.pending else "ok"
            self.body = ["match"] + ["missing" if i in self.pending else "match" for i in (1, 2, 3)]
        elif mode == "fill":
            self.stage = "restart"
            self.body = ["match"] + ["final"] * 3
        else:
            self.stage = "done"
            self.body = ["match"] + ["persist"] * 3

    def reconnected(self, camera):
        assert self.stage == "restart" and camera is self.device
        self.stage = "verify"


class CareTests(unittest.TestCase):
    def setUp(self):
        self.session = FakeSession()
        self.flow = SimpleNamespace(
            Session=lambda: self.session,
            Stop=ValueError,
            HELP={},
            watch_restart=Mock(return_value=self.session.device),
        )
        self.ask = Mock(return_value=True)

    def operate(self, repair=True):
        return care.run(
            self.flow, Path("."), repair, self.ask, lambda text: None, threading.Event()
        )

    def test_repair_exact_subset_then_read_only_verify(self):
        self.session.pending = (1, 3)
        self.assertEqual(self.operate(), "verified")
        self.assertEqual(
            self.session.calls,
            [("scan", ("2.01", ())), ("fill", ("2.01", (1, 3))), ("verify", ("2.01", ()))],
        )
        prompt, phrase = self.ask.call_args_list[0][0]
        self.assertEqual(phrase, "補齊 2 檔")
        self.assertIn(reference.FONTS[0].name, prompt)
        self.assertNotIn(reference.FONTS[1].name, prompt)
        self.assertEqual(self.ask.call_args[0][1], "已重開機")

    def test_read_only_or_already_matching(self):
        self.assertEqual(self.operate(False), "missing")
        self.session.pending = ()
        self.assertEqual(self.operate(), "matched")
        self.assertEqual([item[0] for item in self.session.calls], ["scan", "scan"])
        self.ask.assert_not_called()

    def test_confirmation_must_be_explicit(self):
        self.ask.return_value = None
        with self.assertRaises(Stop):
            self.operate()
        self.assertEqual(self.session.calls, [("scan", ("2.01", ()))])

    def test_wrong_target_or_replayed_plan(self):
        for invalid in ((0,), (3, 2), (1, 1), (4,), (True,)):
            self.session = FakeSession(invalid)
            with self.assertRaises(Stop):
                self.operate()
            self.assertEqual(len(self.session.calls), 1)
        self.ask.assert_not_called()

    def test_cancel_and_immediate_readback_failure_do_not_advance(self):
        self.ask.side_effect = Stop("cancel")
        with self.assertRaises(Stop):
            self.operate()
        self.assertEqual(len(self.session.calls), 1)
        self.ask.side_effect = None
        self.session.fail = "fill"
        with self.assertRaises(Stop):
            self.operate()
        self.flow.watch_restart.assert_not_called()

    def test_wrong_device_or_persistence_failure_never_succeeds(self):
        self.flow.watch_restart.side_effect = ValueError("replaced")
        with self.assertRaises(Stop):
            self.operate()
        self.assertEqual(len(self.session.calls), 2)
        self.flow.watch_restart.side_effect = None
        self.session.fail = "verify"
        with self.assertRaises(Stop):
            self.operate()


class WorkflowTests(unittest.TestCase):
    def test_default_bad_reference_and_cancel_are_offline(self):
        with patch.object(native, "run") as usb, patch.object(care, "controller") as plugin:
            for action in a7cr.ACTIONS:
                self.assertEqual(a7cr.run(".", action, log=Mock()), 2)
            with patch.object(reference, "check", return_value="match"):
                self.assertEqual(a7cr.run(".", log=Mock()), 0)
                self.assertEqual(a7cr.run(".", "enable", prompt=lambda _: "", log=Mock()), 2)
            usb.assert_not_called()
            plugin.assert_not_called()

    def test_transport_details_are_not_reported(self):
        output = []
        with (
            patch.object(reference, "check", return_value="match"),
            patch.object(native, "run", side_effect=OSError("private")),
        ):
            self.assertEqual(a7cr.run(".", "check", lambda _: "ILCE-7CR 2.01", output.append), 2)
        self.assertNotIn("private", " ".join(output))


if __name__ == "__main__":
    unittest.main()
