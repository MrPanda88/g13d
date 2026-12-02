"""Session D-Bus API: org.g13d on /org/g13d/Daemon, interface org.g13d.Daemon."""
from __future__ import annotations

import json
import logging
from typing import TYPE_CHECKING

from dbus_next import DBusError, RequestNameReply
from dbus_next.aio import MessageBus
from dbus_next.constants import PropertyAccess
from dbus_next.service import ServiceInterface, dbus_property, method, signal

from g13d import __version__

if TYPE_CHECKING:
    from .main import Daemon

log = logging.getLogger(__name__)

BUS_NAME = "org.g13d"
OBJECT_PATH = "/org/g13d/Daemon"
INTERFACE = "org.g13d.Daemon"


class DaemonInterface(ServiceInterface):
    def __init__(self, daemon: "Daemon"):
        super().__init__(INTERFACE)
        self._d = daemon

    # ---- properties -------------------------------------------------------
    @dbus_property(access=PropertyAccess.READ)
    def Version(self) -> "s":
        return __version__

    @dbus_property(access=PropertyAccess.READ)
    def Connected(self) -> "b":
        return self._d.connected

    @dbus_property(access=PropertyAccess.READ)
    def CurrentProfile(self) -> "s":
        return self._d.profile_name

    @dbus_property(access=PropertyAccess.READ)
    def CurrentMode(self) -> "u":
        return self._d.mode

    @dbus_property(access=PropertyAccess.READ)
    def Profiles(self) -> "as":
        return self._d.profile_names

    @dbus_property(access=PropertyAccess.READ)
    def Recording(self) -> "b":
        return self._d.recording

    @dbus_property(access=PropertyAccess.READ)
    def Macros(self) -> "as":
        return sorted(self._d.macros)

    @dbus_property(access=PropertyAccess.READ)
    def ActiveMacros(self) -> "as":
        return self._d.player.active

    @dbus_property(access=PropertyAccess.READ)
    def CurrentLcdPage(self) -> "s":
        return self._d.screen.current.name

    @dbus_property(access=PropertyAccess.READ)
    def LcdPages(self) -> "as":
        return self._d.screen.page_names

    @dbus_property(access=PropertyAccess.READ)
    def AvailableLcdPages(self) -> "as":
        return self._d.screen.available_pages()

    @dbus_property(access=PropertyAccess.READ)
    def FocusedApp(self) -> "s":
        return self._d.focused_app

    @dbus_property(access=PropertyAccess.READ)
    def FocusTracking(self) -> "b":
        """Whether the desktop reports the focused window (GNOME Shell extension present)."""
        return bool(self._d.focus and self._d.focus.available)

    @dbus_property(access=PropertyAccess.READ)
    def AutoSwitched(self) -> "b":
        """True while the current profile was chosen for the focused application, not by the user."""
        return self._d.auto_switched

    @dbus_property(access=PropertyAccess.READ)
    def AutoProfiles(self) -> "b":
        return self._d.settings.auto_profiles

    @dbus_property(access=PropertyAccess.READ)
    def LockedProfile(self) -> "s":
        """The profile kept active whatever the focused application ("" = none)."""
        return self._d.locked_profile

    # ---- methods ----------------------------------------------------------
    @method()
    def SetProfile(self, name: "s"):
        if name not in self._d.profiles:
            raise DBusError("org.g13d.Error.NoSuchProfile", f"no profile named {name!r}")
        self._d.set_profile(name)

    @method()
    def SetMode(self, mode: "u"):
        if mode not in (1, 2, 3):
            raise DBusError("org.g13d.Error.InvalidMode", "mode must be 1, 2 or 3")
        self._d.set_mode(mode)

    @method()
    def ReloadConfig(self):
        self._d.reload_config()

    @method()
    def SetBacklight(self, r: "u", g: "u", b: "u"):
        self._d.set_backlight((r, g, b))

    @method()
    def LcdPage(self, name: "s"):
        self._d.lcd_page(name)

    @method()
    def LcdText(self, text: "s", seconds: "d"):
        """seconds > 0: transient overlay; seconds <= 0: fill the persistent 'text' page."""
        self._d.lcd_text(text, seconds)

    @method()
    def RunMacro(self, name: "s"):
        macro = self._d.macros.get(name)
        if macro is None:
            raise DBusError("org.g13d.Error.NoSuchMacro", f"no macro named {name!r}")
        self._d.player.start(macro)

    @method()
    def StopMacros(self):
        self._d.player.stop_all()

    @method()
    def SetRecording(self, recording: "b"):
        """Lights the MR LED and shows MR on the LCD while the GUI records a macro."""
        self._d.set_recording(recording)

    @method()
    def GetStatus(self) -> "s":
        return json.dumps(self._d.status(), indent=1)

    @method()
    async def ListApps(self) -> "aa{ss}":
        """Windows currently open: key (what to store in a profile), label, ids, steam_appid ("" if none). No window
        title and no pid: any client of the session bus may call this."""
        if not self._d.focus:
            return []
        return [{"key": w.key, "label": w.label, "ids": ", ".join(w.identifiers()), "steam_appid": str(w.steam_appid or "")}
                for w in await self._d.focus.list_windows() if w.key]

    @method()
    def CaptureApp(self, profile: "s"):
        """Show the LCD capture page: the user switches to the application and presses LCD3."""
        if profile not in self._d.profiles:
            raise DBusError("org.g13d.Error.NoSuchProfile", f"no profile named {profile!r}")
        self._d.start_capture(profile)

    @method()
    def CancelCapture(self):
        self._d.cancel_capture()

    @method()
    def SetAutoProfiles(self, enabled: "b"):
        self._d.set_auto_profiles(enabled)

    @method()
    def SetLockedProfile(self, name: "s"):
        """Lock a profile (it becomes active and automatic switching stops); "" unlocks."""
        if name and name not in self._d.profiles:
            raise DBusError("org.g13d.Error.NoSuchProfile", f"no profile named {name!r}")
        self._d.set_locked_profile(name)

    # ---- signals ----------------------------------------------------------
    @signal()
    def ProfileChanged(self, name: str) -> "s":
        return name

    @signal()
    def ModeChanged(self, mode: int) -> "u":
        return mode

    @signal()
    def DeviceChanged(self, connected: bool) -> "b":
        return connected

    @signal()
    def KeyEvent(self, name: str, pressed: bool) -> "sb":
        return [name, pressed]

    @signal()
    def RecordingChanged(self, recording: bool) -> "b":
        return recording

    @signal()
    def LcdPageChanged(self, name: str) -> "s":
        return name

    @signal()
    def FocusChanged(self, app: str) -> "s":
        return app

    @signal()
    def ConfigChanged(self) -> "":
        """The daemon wrote a configuration file itself (e.g. linked a profile to an application)."""
        return None


async def start_bus(daemon: "Daemon") -> tuple[MessageBus, DaemonInterface]:
    bus = await MessageBus().connect()
    iface = DaemonInterface(daemon)
    bus.export(OBJECT_PATH, iface)
    reply = await bus.request_name(BUS_NAME)
    if reply != RequestNameReply.PRIMARY_OWNER:
        raise SystemExit(f"another g13d instance already owns {BUS_NAME} on the session bus")
    log.info("D-Bus: %s exported at %s", BUS_NAME, OBJECT_PATH)
    return bus, iface
