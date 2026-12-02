#!/usr/bin/python3
"""Unit tests for WPP30 USB personality detection across firmware descriptor lengths."""

import importlib.machinery
import importlib.util
import pathlib
import struct
import sys
import tempfile
import unittest

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent
DOCK_PATH = REPO_ROOT / "packaging" / "byod" / "root" / "usr" / "lib" / "wpp30" / "wpp30-dock"
MODE_PATH = REPO_ROOT / "packaging" / "tools" / "root" / "usr" / "lib" / "wpp30" / "wpp30-mode"
CTL_PATH = REPO_ROOT / "packaging" / "tools" / "root" / "usr" / "bin" / "wpp30ctl"


def load_script(name, path):
    prev_bytecode = sys.dont_write_bytecode
    sys.dont_write_bytecode = True
    try:
        loader = importlib.machinery.SourceFileLoader(name, str(path))
        spec = importlib.util.spec_from_loader(name, loader)
        mod = importlib.util.module_from_spec(spec)
        loader.exec_module(mod)
        return mod
    finally:
        sys.dont_write_bytecode = prev_bytecode


def build_descriptors(total_len, iface_classes):
    """Build synthetic sysfs USB descriptors (device + config + interface descriptors)."""
    dev_desc = struct.pack("<BBHBBBBHHHBBBB", 18, 1, 0x0200, 0, 0, 0, 64, 0x6993, 0xB090, 0x0202, 1, 2, 3, 1)
    cfg_desc = struct.pack("<BBHBBBBB", 9, 2, total_len, len(iface_classes), 1, 0, 0x80, 250)
    ifaces = b"".join(
        struct.pack("<BBBBBBBBB", 9, 4, idx, 0, 0, cls, 0, 0, 0)
        for idx, cls in enumerate(iface_classes)
    )
    return dev_desc + cfg_desc + ifaces


class UsbPersonalityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dock_mod = load_script("wpp30_dock_test", DOCK_PATH)
        cls.mode_mod = load_script("wpp30_mode_test", MODE_PATH)
        cls.ctl_mod = load_script("wpp30_ctl_test", CTL_PATH)

    def _assert_personality(self, desc, expected_dock, expected_ctl):
        self.assertEqual(self.dock_mod.has_uvc(desc), expected_dock)

        with tempfile.TemporaryDirectory() as tmpdir:
            dev = pathlib.Path(tmpdir)
            (dev / "descriptors").write_bytes(desc)
            self.assertEqual(self.mode_mod.is_dock(str(dev)), expected_dock)
            self.assertEqual(self.ctl_mod.personality(str(dev)), expected_ctl)

    def test_dock_658_with_uvc(self):
        desc = build_descriptors(658, [0x08, 0x03, 0xFF, 0x03, 0x01, 0x01, 0x0E, 0x0E, 0x01, 0x01, 0x01])
        self._assert_personality(desc, True, "byod")

    def test_dock_657_with_uvc(self):
        desc = build_descriptors(657, [0x08, 0x03, 0xFF, 0x03, 0x01, 0x01, 0x0E, 0x0E, 0x01, 0x01, 0x01])
        self._assert_personality(desc, True, "byod")

    def test_dock_future_660_with_uvc(self):
        desc = build_descriptors(660, [0x08, 0x03, 0xFF, 0x03, 0x01, 0x01, 0x0E, 0x0E, 0x01, 0x01, 0x01])
        self._assert_personality(desc, True, "byod")

    def test_casting_220_without_uvc(self):
        desc = build_descriptors(220, [0x08, 0x03, 0xFF, 0x03, 0x01, 0x01])
        self._assert_personality(desc, False, "casting")

    def test_malformed_and_empty_descriptors(self):
        for bad in (b"", b"\x00\x00", b"\x01\x04", b"\x09\x04\x00\x00\x00"):
            self._assert_personality(bad, False, "unknown")


if __name__ == "__main__":
    unittest.main()
