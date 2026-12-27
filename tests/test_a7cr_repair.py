"""No hardware, firmware, Terminal or network needed. All bytes are synthetic."""

import hashlib
import itertools
import os
import sys
import struct
import tempfile
import threading
import unittest
import zlib
from contextlib import ExitStack, nullcontext
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from pmca.a7cr import Stop, care, files, host, native, reference, terminal, transport
from pmca.a7cr import windows
from pmca.commands import a7cr


def sample(spec):
    data = ("fixture for " + spec.name).encode()
    return spec._replace(
        size=len(data), crc32="%08x" % zlib.crc32(data), sha256=hashlib.sha256(data).hexdigest()
    ), data


class MemoryCamera:
    """Four named resources, only valid in-memory operations and exact payloads."""

    def __init__(self, assets, absent=()):
        self.dev = self
        self.assets = assets
        self.data = {i: raw for i, raw in enumerate(assets) if i not in absent}
        self.writes = []
        self.reads = []
        self.selected = None
        self.before_read = lambda i: None
        self.write_error = False
        self.select_error = False
        self.corrupt = False

    def sendSenserPacket(self, service, payload):
        assert service == 0x40
        header, op = struct.unpack_from("<HH", payload)
        assert header == 0x1001
        data = payload[4:]
        if op == 15:
            assert data[0] == data[-1] == 0
            path = data[1:-1].decode("ascii")
            assert ".." not in path and path in files.PATHS
            self.selected = files.PATHS.index(path)
            return 0, struct.pack("<I", files.MISSING if self.select_error else 0)
        index, self.selected = self.selected, None
        assert index is not None
        if op == 17:
            assert data == b"\x00\xff\x00"
            self.reads.append(index)
            special = self.before_read(index)
            if special is not None:
                return special
            if index not in self.data:
                return 0, struct.pack("<I", files.MISSING)
            return 0, bytes(4) + self.data[index]
        assert op == 16 and index in files.FONTS and index not in self.data
        assert data == b"\x00\xff\x00" + self.assets[index]
        self.writes.append(index)
        self.data[index] = b"corrupt" if self.corrupt else data[3:]
        return 0, struct.pack("<I", 1 if self.write_error else 0)


class Fixtures(unittest.TestCase):
    def setUp(self):
        self.stack = ExitStack()
        self.addCleanup(self.stack.close)
        specs = [sample(spec) for spec in files.specs()]
        self.assets = tuple(pair[1] for pair in specs)
        self.swap(reference, "CONTROL", specs[0][0])
        self.swap(reference, "FONTS", tuple(pair[0] for pair in specs[1:]))
        self.dev = host.Attachment(1, 42, b"dummy")
        self.camera = MemoryCamera(self.assets, (1, 2, 3))

    def swap(self, module, key, value):
        return self.stack.enter_context(patch.object(module, key, value))

    def task(self, mode, plan=()):
        events = [("service", 0)]
        files.operate(self.camera, self.assets, mode, plan, lambda k, i: events.append((k, i)))
        events.append(("closed", 0))
        files.validate(events, mode, plan)
        return events


class TransferTests(Fixtures):
    def test_every_missing_subset_and_post_restart(self):
        for count in range(4):
            for plan in itertools.combinations(files.FONTS, count):
                with self.subTest(plan=plan):
                    self.camera = MemoryCamera(self.assets, plan)
                    result = self.task("scan")
                    self.assertEqual(files.validate(result, "scan", ()), plan)
                    self.assertFalse(self.camera.writes)
                    for i in files.FONTS:
                        self.assertEqual(self.camera.reads.count(i), 2 if i in plan else 1)
                    if plan:
                        result = self.task("fill", plan)
                        self.assertEqual([i for tag, i in result if tag == "immediate"], list(plan))
                        self.assertEqual(self.camera.reads[-4:], [1, 2, 3, 0])
                    self.task("verify")
                    self.assertEqual(self.camera.writes, list(plan))
                    self.assertEqual(self.camera.data, dict(enumerate(self.assets)))

    def test_unknown_status_denial_and_empty_read_are_not_absence(self):
        for response in (
            (128, b""),
            (0, b""),
            (0, bytes(4)),
            (0, struct.pack("<I", 128)),
            (0, struct.pack("<I", files.MISSING) + b"x"),
        ):
            self.camera.before_read = lambda i, r=response: r if i == 1 else None
            with self.assertRaises(Stop):
                self.task("fill", (1, 2, 3))
        self.camera.select_error = True
        with self.assertRaises(Stop):
            self.task("fill", (1, 2, 3))
        self.assertFalse(self.camera.writes)

    def test_control_absent_and_different_existing_file(self):
        for index in (0, 1, 2, 3):
            self.camera = MemoryCamera(self.assets, (1, 2, 3))
            self.camera.data[index] = b"something else"
            with self.assertRaises(Stop):
                self.task("fill", (1, 2, 3))
            self.assertFalse(self.camera.writes)
        self.camera = MemoryCamera(self.assets, (0,))
        with self.assertRaises(Stop):
            self.task("scan")

    def test_missing_must_repeat_and_still_be_missing_before_write(self):
        for number in (2, 3):
            self.camera = MemoryCamera(self.assets, (1, 2, 3))

            def change(i, when=number):
                if i == 1 and self.camera.reads.count(i) == when:
                    self.camera.data[i] = self.assets[i]

            self.camera.before_read = change
            with self.assertRaises(Stop):
                self.task("fill", (1, 2, 3))
            self.assertFalse(self.camera.writes)

    def test_bad_ack_or_readback_stops_before_next_file(self):
        for key in ("write_error", "corrupt"):
            self.camera = MemoryCamera(self.assets, (1, 2, 3))
            setattr(self.camera, key, True)
            with self.assertRaises(Stop):
                self.task("fill", (1, 2, 3))
            self.assertEqual(self.camera.writes, [1])

    def test_change_before_final_check_and_after_restart(self):
        def disappear(i):
            if self.camera.writes == [1, 2, 3] and i == 1:
                self.camera.data.pop(1, None)

        self.camera.before_read = disappear
        with self.assertRaises(Stop):
            self.task("fill", (1, 2, 3))
        with self.assertRaises(Stop):
            self.task("verify")
        self.assertEqual(self.camera.writes, [1, 2, 3])

    def test_only_approved_indices_and_pinned_bytes(self):
        for plan in ((), (0,), (True,), (1, 1), (3, 1), (4,), (1, 3)):
            with self.assertRaises(Stop):
                self.task("fill", plan)
        for mode in ("scan", "verify", "wrong"):
            with self.assertRaises(Stop):
                self.task(mode, (1,))
        with self.assertRaises(Stop):
            files.StockFiles(self.camera, self.assets[:-1] + (b"other",), "fill", (3,))
        storage = files.StockFiles(self.camera, self.assets, "scan", ())
        for index in (0, 1, 2, 3):
            with self.assertRaises(Stop):
                storage.restore(index)
        self.assertFalse(self.camera.writes)

    def test_receipt_proves_order_and_complete_readback(self):
        events = self.task("fill", (1, 2, 3))
        for i in range(len(events)):
            with self.assertRaises(Stop):
                files.validate(events[:i] + events[i + 1 :], "fill", (1, 2, 3))
        for invalid in (events[::-1], events + [("closed", 0)], events[:-1] + [("closed", False)]):
            with self.assertRaises(Stop):
                files.validate(invalid, "fill", (1, 2, 3))


class PipelineTests(Fixtures):
    def setUp(self):
        super().setUp()
        self.swap(transport, "prepare", Mock())
        self.actions = []
        self.ask = Mock(return_value=True)
        self.cancel = threading.Event()
        self.log = []
        self.swap(host, "sony", lambda: self.dev)
        self.swap(host, "identify", lambda x: x)
        self.swap(host, "unmount", Mock())
        self.swap(host, "await_msc", self.next_entry)
        self.swap(host, "watch_restart", self.next_entry)
        self.swap(transport, "execute", self.transfer)
        self.swap(terminal, "authorize", self.transfer)
        self.swap(care, "sys", SimpleNamespace(platform="darwin"))

    def transfer(self, device, assets, mode, plan, *args):
        self.assertEqual(device, self.dev)
        self.assertEqual(assets, self.assets)
        self.actions.append((mode, plan))
        return self.task(mode, plan)

    def next_entry(self, current, *args):
        self.dev = current._replace(entry=current.entry + 1)
        return self.dev

    def run_repair(self, write=True):
        return care.run(self.assets, write, self.ask, self.log.append, self.cancel)

    def test_full_gui_console_path_and_partial_plan(self):
        self.camera = MemoryCamera(self.assets, (1, 3))
        self.swap(reference, "load", lambda *_: self.assets)
        replies = iter(("ILCE-7CR 2.01", "補齊 2 檔", "已重開機"))
        self.assertEqual(a7cr.run(".", "repair", lambda _: next(replies), self.log.append), 0)
        self.assertEqual(self.actions, [("scan", ()), ("fill", (1, 3)), ("verify", ())])
        self.assertEqual(self.camera.writes, [1, 3])
        self.assertTrue(any("現在可以關機" in s for s in self.log))

    def test_scan_and_already_matching_are_read_only(self):
        self.assertEqual(self.run_repair(False), "missing")
        self.camera = MemoryCamera(self.assets)
        self.assertEqual(self.run_repair(), "matched")
        self.ask.assert_not_called()
        self.assertEqual(self.actions, [("scan", ()), ("scan", ())])

    def test_stop_before_write_on_cancel_expiry_or_device_change(self):
        for cause in ("cancel", "expired", "swap"):
            self.actions.clear()

            def confirm(*args, cause=cause):
                if cause == "swap":
                    self.dev = self.dev._replace(identity=b"other")
                return cause != "cancel"

            self.ask.side_effect = confirm
            with patch.object(
                care.time, "monotonic", side_effect=[1, 700 if cause == "expired" else 2]
            ):
                with self.assertRaises(Stop):
                    self.run_repair()
            self.assertEqual(self.actions, [("scan", ())])
            self.assertFalse(self.camera.writes)

    def test_decline_restart_and_stop_on_wrong_reconnected_body(self):
        self.ask.side_effect = [True, False]
        with self.assertRaises(Stop):
            self.run_repair()
        self.assertEqual(len(self.actions), 2)
        self.camera = MemoryCamera(self.assets, (1,))
        self.ask.side_effect = None
        self.swap(host, "watch_restart", lambda dev, *_: dev._replace(identity=b"other"))
        with self.assertRaises(Stop):
            self.run_repair()
        self.assertEqual(len(self.actions), 4)

    def test_incomplete_final_receipt_does_not_prompt_for_restart(self):
        def incomplete(*args):
            events = self.transfer(*args)
            return [e for e in events if e != ("final", 1)]

        self.swap(terminal, "authorize", incomplete)
        with self.assertRaises(Stop):
            self.run_repair()
        self.assertFalse(any("現在可以關機" in s for s in self.log))

    def test_windows_path_does_not_elevate(self):
        self.swap(care, "sys", SimpleNamespace(platform="win32"))
        self.swap(terminal, "authorize", Mock(side_effect=AssertionError()))
        self.assertEqual(self.run_repair(), "verified")
        terminal.authorize.assert_not_called()


class TransportTests(Fixtures):
    """Exercise the existing PMCA callback boundary without importing real USB."""

    def setUp(self):
        super().setUp()
        self.node = {"idProduct": 0x0336, "locationID": 42}
        self.msc = Mock()
        self.swap(transport, "_driver", nullcontext)
        self.swap(host, "identify", lambda _: self.dev)
        self.swap(host, "sony", lambda: self.node)
        self.swap(host, "still_mounted", lambda _: False)
        self.preflight = self.swap(native, "preflight", Mock())
        self.camera.getBackupPresetDataStatus = Mock(return_value=bytes(20) + b"CX89800_J1\x00")
        self.camera.getBackupPresetData = Mock(side_effect=AssertionError("unexpected backup"))

        def transfer(driverName, complete, preflight):
            self.assertEqual(driverName, "libusb")
            preflight(self.msc)
            complete(self.camera)

        self.stack.enter_context(
            patch.dict(
                sys.modules, {"pmca.commands.usb": SimpleNamespace(senserShellCommand=transfer)}
            )
        )

    def test_font_request_never_accesses_backup_data(self):
        reply = transport.execute(self.dev, self.assets, "fill", (1, 2, 3))
        self.assertEqual(transport.validate(reply, "fill", (1, 2, 3)), (1, 2, 3))
        self.camera.getBackupPresetData.assert_not_called()
        self.preflight.assert_called_once_with(self.msc)

    def test_wrong_region_port_and_mount_refuse_before_access(self):
        for fault in ("region", "port", "mounted"):
            self.camera.getBackupPresetDataStatus.return_value = bytes(20) + (
                b"CX89801_CN2" if fault == "region" else b"CX89800_J1"
            )
            self.node["locationID"] = 43 if fault == "port" else 42
            with patch.object(host, "still_mounted", return_value=fault == "mounted"):
                with self.assertRaises(Stop):
                    transport.execute(self.dev, self.assets, "fill", (1, 2, 3))
            self.assertFalse(self.camera.reads)
            self.assertFalse(self.camera.writes)

    def test_language_requires_all_four_files_and_separate_confirmation(self):
        if __package__:
            from .test_a7cr_menu import fake_backup
        else:
            from test_a7cr_menu import fake_backup
        setting = [fake_backup()]
        self.camera.getBackupPresetData = lambda _: setting[0]

        def set_data(op, data):
            self.assertEqual(op, 2)
            setting[0] = data

        self.camera.setBackupPresetData = set_data
        ask = Mock(return_value=True)

        def request(mode):
            events = transport.execute(self.dev, self.assets, mode, (), ask, Mock())
            return transport.validate(events, mode, ())

        with self.assertRaises(Stop):
            request("enable")
        self.camera.data = dict(enumerate(self.assets))
        self.assertEqual(request("check"), "hidden")
        ask.assert_not_called()
        self.assertEqual(request("enable"), "enabled")
        ask.assert_called_once()
        self.assertEqual(setting[0], fake_backup(b"\x01\x01"))
        self.assertEqual(request("check"), "ready")
        self.assertFalse(self.camera.writes)
        with self.assertRaises(Stop):
            transport.execute(self.dev, self.assets, "enable", (1,), ask, Mock())

    def test_authorization_is_limited_to_one_operation(self):
        args = ["501", "fill", "10", "2", "123", "500"]
        for mode in ("scan", "verify", "check", "enable"):
            with self.assertRaises(Stop):
                terminal._parse([args[0], mode, *args[2:]])
        self.assertNotEqual(terminal._intent(args), terminal._intent(args[:-1] + ["501"]))

    def test_reconnect_requires_detach_same_device_and_stable_port(self):
        camera = self.dev
        self.swap(host, "identify", lambda x: x["device"])
        new = camera._replace(entry=9)
        ok = {"device": new, "idProduct": host.MSC_PID}
        cancel = Mock()
        cancel.wait.return_value = False
        with patch.object(host, "sony", side_effect=[None, None, None, ok, ok]):
            self.assertEqual(host.watch_restart(camera, cancel, Mock()), new)
        for invalid in (camera, new._replace(port=44), new._replace(identity=b"other")):
            wrong = {**ok, "device": invalid}
            with patch.object(host, "sony", side_effect=[None, None, None, wrong]):
                with self.assertRaises(Stop):
                    host.watch_restart(camera, cancel, Mock())


class InputTests(Fixtures):
    def test_archive_and_raw_dat_limit(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            dest, manifest = sample(reference.DEST), sample(reference.MANIFEST)
            self.swap(reference, "DEST", dest[0])
            self.swap(reference, "MANIFEST", manifest[0])
            chunks = [dest[1], manifest[1], *self.assets]
            tar = b"".join(chunks)
            self.swap(reference, "OFFSETS", tuple(sum(map(len, chunks[:i])) for i in range(6)))
            self.swap(reference, "ARCHIVE", (len(tar), hashlib.sha256(tar).hexdigest()))
            dat = base / "BODYDATA.DAT"
            dat.write_bytes(b"test")
            self.swap(reference, "BODYDATA", (4, hashlib.sha256(b"test").hexdigest()))
            with self.assertRaises(Stop):
                reference.load(dat, Mock())
            archive = base / "firmware.tar"
            archive.write_bytes(tar)
            self.assertEqual(reference.load(dat, Mock()), self.assets)
            self.assertEqual(reference.load(archive, Mock()), self.assets)
            archive.write_bytes(b"X" + tar[1:])
            with self.assertRaises(Stop):
                reference.load(archive, Mock())

    def test_terminal_args_and_no_code_in_request(self):
        args = ["501", "fill", "14", "1", "13", "999"]
        self.assertEqual(terminal._parse(args)[4], (1, 3))
        text = terminal._launcher(Path("/private/tmp/pmca-7cr-abcdefgh"), args)
        self.assertIn("-I -B", text)
        self.assertNotIn("sudo -S", text)
        self.assertIn(reference.FONTS[0].name, text)
        self.assertNotIn(reference.FONTS[1].name, text)
        for mask in ("-", "0", "1234", "11", "1;", "31"):
            with self.assertRaises(Stop):
                terminal._parse(args[:4] + [mask, "999"])

    @unittest.skipUnless(sys.platform == "darwin", "macOS private directory checks")
    def test_terminal_request_cannot_be_linked_or_public(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            path = root / "request"
            path.write_bytes(b"TEST")
            path.chmod(0o600)
            with terminal._directory(root, os.getuid()) as directory:
                with terminal._open_local(directory, "request", os.getuid(), 4) as stream:
                    self.assertEqual(stream.read(), b"TEST")
                path.chmod(0o644)
                with self.assertRaises(Stop):
                    terminal._open_local(directory, "request", os.getuid(), 4)
                path.chmod(0o600)
                (root / "link").symlink_to(path)
                with self.assertRaises(OSError):
                    terminal._open_local(directory, "link", os.getuid(), 4)
                os.link(path, root / "hardlink")
                with self.assertRaises(Stop):
                    terminal._open_local(directory, "request", os.getuid(), 4)

    @unittest.skipUnless(sys.platform == "darwin", "macOS authorization expiry")
    def test_expired_ticket_revoked_without_launch(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            ticket = root / "request"
            ticket.write_bytes(b"test")
            with ticket.open("rb") as handle, self.assertRaises(Stop):
                terminal._wait(root, handle, 0, Mock(), False)
            self.assertFalse(ticket.exists())

    def test_unavailable_environment_stops_before_enumeration(self):
        with (
            patch.object(transport, "prepare", side_effect=Stop("system")),
            patch.object(host, "sony", side_effect=AssertionError) as device,
        ):
            with self.assertRaises(Stop):
                care.run(self.assets, True, Mock(), Mock(), threading.Event())
            device.assert_not_called()

    def test_wrong_source_rejected_before_host_access(self):
        with patch.object(host, "sony", side_effect=AssertionError) as device:
            with self.assertRaises(Stop):
                care.run(self.assets[:-1], True, Mock(), Mock(), threading.Event())
            device.assert_not_called()

    def test_windows_requires_one_driver_bound_camera(self):
        row = dict(
            product=host.MSC_PID,
            model="ILCE-7CR",
            leaf=True,
            driver="WinUSB",
            location="port",
            arrival=1,
            instance="fixture",
        )
        self.assertEqual(host.identify(windows.single([row])).entry, 1)
        for change in ({"leaf": False}, {"driver": "USBSTOR"}, {"model": "other"}):
            with self.assertRaises(Stop):
                windows.single([{**row, **change}])
        with self.assertRaises(Stop):
            windows.single([row, row])


if __name__ == "__main__":
    unittest.main()
