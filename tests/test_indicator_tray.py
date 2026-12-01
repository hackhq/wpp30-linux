#!/usr/bin/python3
"""Headless unit tests for wpp30-indicator StatusNotifierWatcher watching."""

import importlib.machinery
import importlib.util
import pathlib
import sys
import types
import unittest

INDICATOR_PATH = (
    pathlib.Path(__file__).resolve().parent.parent
    / "packaging"
    / "indicator"
    / "root"
    / "usr"
    / "bin"
    / "wpp30-indicator"
)


def make_fake_gi():
    """Create minimal fake gi/gi.repository modules for headless testing."""
    watch_calls = []
    unwatch_calls = []
    created_indicators = []
    bus_sync_calls = []

    class FakeGObject:
        def __init__(self, **_kwargs):
            self._signals = {}

        def connect(self, signal, cb):
            hid = len(self._signals) + 1
            self._signals[hid] = (signal, cb)
            return hid

        def handler_block(self, _hid):
            pass

        def handler_unblock(self, _hid):
            pass

    class FakeGtkApplication(FakeGObject):
        def __init__(self, application_id=None, flags=None):
            super().__init__()
            self.application_id = application_id
            self.flags = flags
            self.held = False
            self.quit_called = False
            self.shutdown_called = False
            self.notifications = []

        def hold(self):
            self.held = True

        def quit(self):
            self.quit_called = True

        def send_notification(self, nid, note):
            self.notifications.append((nid, note))

        def do_shutdown(self):
            self.shutdown_called = True

    class FakeMenuItem(FakeGObject):
        def __init__(self, label=""):
            super().__init__()
            self.label = label
            self.sensitive = True
            self.active = False

        def set_sensitive(self, sensitive):
            self.sensitive = sensitive

        def set_label(self, label):
            self.label = label

        def set_active(self, active):
            self.active = active

        def get_active(self):
            return self.active

    class FakeMenu(FakeGObject):
        def __init__(self):
            super().__init__()
            self.items = []

        def append(self, item):
            self.items.append(item)

        def show_all(self):
            pass

    class FakeIndicator:
        def __init__(self, ind_id, icon, category):
            self.id = ind_id
            self.icon = icon
            self.category = category
            self.title = None
            self.menu = None
            self.status = None
            self.icon_desc = None
            created_indicators.append(self)

        @classmethod
        def new(cls, ind_id, icon, category):
            return cls(ind_id, icon, category)

        def set_title(self, title):
            self.title = title

        def set_menu(self, menu):
            self.menu = menu

        def set_status(self, status):
            self.status = status

        def set_icon_full(self, icon, desc):
            self.icon = icon
            self.icon_desc = desc

    class FakeSubprocess:
        def __init__(self, args):
            self.args = args

        @classmethod
        def new(cls, args, _flags):
            return cls(args)

        def communicate_utf8_async(self, _stdin, _cancellable, _cb):
            pass

        def get_successful(self):
            return True

    class FakeBus:
        def call_sync(self, *_args):
            bus_sync_calls.append(_args)
            return types.SimpleNamespace(unpack=lambda: (False,))

    def fake_bus_watch_name(bus_type, name, flags, appeared_cb, vanished_cb):
        watch_id = len(watch_calls) + 101
        watch_calls.append(
            {
                "id": watch_id,
                "bus_type": bus_type,
                "name": name,
                "flags": flags,
                "appeared_cb": appeared_cb,
                "vanished_cb": vanished_cb,
            }
        )
        return watch_id

    def fake_bus_unwatch_name(watch_id):
        unwatch_calls.append(watch_id)

    gio = types.ModuleType("gi.repository.Gio")
    gio.ApplicationFlags = types.SimpleNamespace(HANDLES_COMMAND_LINE=1)
    gio.BusType = types.SimpleNamespace(SESSION=2)
    gio.BusNameWatcherFlags = types.SimpleNamespace(NONE=0)
    gio.SubprocessFlags = types.SimpleNamespace(STDOUT_PIPE=1, STDERR_SILENCE=2)
    gio.DBusCallFlags = types.SimpleNamespace(NONE=0)
    gio.Subprocess = FakeSubprocess
    gio.Notification = types.SimpleNamespace(
        new=lambda title: types.SimpleNamespace(
            title=title, body="", icon=None, set_body=lambda b: None, set_icon=lambda i: None
        )
    )
    gio.ThemedIcon = types.SimpleNamespace(new=lambda name: name)
    gio.bus_watch_name = fake_bus_watch_name
    gio.bus_unwatch_name = fake_bus_unwatch_name
    gio.bus_get_sync = lambda *_args: FakeBus()

    glib = types.ModuleType("gi.repository.GLib")
    glib.Error = RuntimeError
    glib.SOURCE_REMOVE = False
    glib.Variant = lambda fmt, val: (fmt, val)
    glib.VariantType = lambda fmt: fmt
    glib.timeout_add_seconds = lambda _sec, _cb: 1
    glib.source_remove = lambda _sid: None

    gtk = types.ModuleType("gi.repository.Gtk")
    gtk.Application = FakeGtkApplication
    gtk.ApplicationWindow = type("FakeApplicationWindow", (FakeGObject,), {})
    gtk.Menu = FakeMenu
    gtk.MenuItem = FakeMenuItem
    gtk.CheckMenuItem = FakeMenuItem
    gtk.SeparatorMenuItem = lambda: FakeMenuItem("---")
    gtk.CssProvider = type("FakeCssProvider", (), {"load_from_data": lambda self, d: None})
    gtk.StyleContext = types.SimpleNamespace(add_provider_for_screen=lambda *a: None)
    gtk.STYLE_PROVIDER_PRIORITY_APPLICATION = 600

    ayatana = types.ModuleType("gi.repository.AyatanaAppIndicator3")
    ayatana.Indicator = FakeIndicator
    ayatana.IndicatorCategory = types.SimpleNamespace(HARDWARE=1)
    ayatana.IndicatorStatus = types.SimpleNamespace(PASSIVE=0, ACTIVE=1)

    repo = types.ModuleType("gi.repository")
    repo.Gio = gio
    repo.GLib = glib
    repo.Gtk = gtk
    repo.AyatanaAppIndicator3 = ayatana

    gi = types.ModuleType("gi")
    gi.require_version = lambda _ns, _ver: None
    gi.repository = repo

    return {
        "gi": gi,
        "gi.repository": repo,
        "gi.repository.Gio": gio,
        "gi.repository.GLib": glib,
        "gi.repository.Gtk": gtk,
        "gi.repository.AyatanaAppIndicator3": ayatana,
    }, {
        "watch_calls": watch_calls,
        "unwatch_calls": unwatch_calls,
        "created_indicators": created_indicators,
        "bus_sync_calls": bus_sync_calls,
    }


def load_indicator_module():
    modules, state = make_fake_gi()
    saved = {name: sys.modules.get(name) for name in modules}
    prev_bytecode = sys.dont_write_bytecode
    sys.dont_write_bytecode = True
    sys.modules.update(modules)
    try:
        loader = importlib.machinery.SourceFileLoader("wpp30_indicator_test", str(INDICATOR_PATH))
        spec = importlib.util.spec_from_loader("wpp30_indicator_test", loader)
        mod = importlib.util.module_from_spec(spec)
        loader.exec_module(mod)
    finally:
        sys.dont_write_bytecode = prev_bytecode
        for name, orig in saved.items():
            if orig is None:
                sys.modules.pop(name, None)
            else:
                sys.modules[name] = orig
    # Bind the fake modules directly onto mod so runtime calls stay isolated
    mod.Gio = modules["gi.repository.Gio"]
    mod.GLib = modules["gi.repository.GLib"]
    mod.Gtk = modules["gi.repository.Gtk"]
    return mod, state


class FakeCommandLine:
    def __init__(self, args):
        self._args = args

    def get_arguments(self):
        return self._args


class IndicatorTrayWatchTests(unittest.TestCase):
    def test_watches_status_notifier_watcher_and_builds_indicator_on_late_appear(self):
        mod, state = load_indicator_module()
        app = mod.App()

        rc = app.do_command_line(FakeCommandLine(["wpp30-indicator", "--background"]))
        self.assertEqual(rc, 0)
        self.assertEqual(state["bus_sync_calls"], [])
        self.assertEqual(len(state["watch_calls"]), 1)
        watch = state["watch_calls"][0]
        self.assertEqual(watch["bus_type"], mod.Gio.BusType.SESSION)
        self.assertEqual(watch["name"], "org.kde.StatusNotifierWatcher")
        self.assertEqual(watch["flags"], mod.Gio.BusNameWatcherFlags.NONE)
        self.assertIsNone(app.indicator)
        self.assertEqual(len(state["created_indicators"]), 0)

        # Simulate Quickshell / StatusNotifierWatcher starting after autostart
        watch["appeared_cb"](object(), "org.kde.StatusNotifierWatcher", ":1.42")
        self.assertIsNotNone(app.indicator)
        self.assertEqual(len(state["created_indicators"]), 1)
        self.assertEqual(app.indicator.status, mod.AppIndicator.IndicatorStatus.PASSIVE)

    def test_watcher_restart_does_not_duplicate_indicator(self):
        mod, state = load_indicator_module()
        app = mod.App()
        app.do_command_line(FakeCommandLine(["wpp30-indicator", "--background"]))
        watch = state["watch_calls"][0]

        watch["appeared_cb"](object(), "org.kde.StatusNotifierWatcher", ":1.42")
        app.status = {"state": "byod", "present": True, "autostart": True}
        watch["appeared_cb"](object(), "org.kde.StatusNotifierWatcher", ":1.99")

        self.assertEqual(len(state["created_indicators"]), 1)
        self.assertEqual(app.indicator.status, mod.AppIndicator.IndicatorStatus.ACTIVE)

    def test_no_watcher_keeps_indicator_none(self):
        mod, state = load_indicator_module()
        app = mod.App()
        app.do_command_line(FakeCommandLine(["wpp30-indicator", "--background"]))

        app._on_status({"state": "casting", "present": True, "autostart": True})
        self.assertIsNone(app.indicator)
        self.assertEqual(len(state["created_indicators"]), 0)

    def test_missing_appindicator_skips_watch(self):
        mod, state = load_indicator_module()
        mod.AppIndicator = None
        app = mod.App()

        rc = app.do_command_line(FakeCommandLine(["wpp30-indicator", "--background"]))
        self.assertEqual(rc, 0)
        self.assertEqual(state["watch_calls"], [])
        self.assertIsNone(app.indicator)

    def test_shutdown_unwatches_bus_name(self):
        mod, state = load_indicator_module()
        app = mod.App()
        app.do_command_line(FakeCommandLine(["wpp30-indicator", "--background"]))
        watch_id = state["watch_calls"][0]["id"]

        app.do_shutdown()
        self.assertEqual(state["unwatch_calls"], [watch_id])
        self.assertEqual(app._tray_watch_id, 0)


if __name__ == "__main__":
    unittest.main()
