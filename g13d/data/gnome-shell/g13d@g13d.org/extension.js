// g13d focus tracker: tells the g13d daemon which window is focused.
// Object /org/g13d/Shell on gnome-shell's connection (destination org.gnome.Shell), interface org.g13d.Shell.
// Private to the daemon: the methods answer only the owner of org.g13d, FocusChanged is sent to it alone (not
// broadcast), and window titles are never sent (rules match application ids, not titles).
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import Shell from 'gi://Shell';
import {Extension} from 'resource:///org/gnome/shell/extensions/extension.js';

const IFACE = `
<node>
  <interface name="org.g13d.Shell">
    <method name="GetFocus"><arg type="a{sv}" direction="out" name="window"/></method>
    <method name="ListWindows"><arg type="aa{sv}" direction="out" name="windows"/></method>
    <signal name="FocusChanged"><arg type="a{sv}" name="window"/></signal>
    <property name="Version" type="u" access="read"/>
  </interface>
</node>`;

const OBJECT_PATH = '/org/g13d/Shell';
const IFACE_NAME = 'org.g13d.Shell';
const DAEMON = 'org.g13d';
const VERSION = 2;

function str(s) {
    return GLib.Variant.new_string(s ?? '');
}

function describe(win) {
    if (!win)
        return {};
    let app = null;
    try {
        app = Shell.WindowTracker.get_default().get_window_app(win);
    } catch (_e) {
        app = null;
    }
    return {
        'wm_class': str(win.get_wm_class()),
        'wm_class_instance': str(win.get_wm_class_instance()),
        'pid': GLib.Variant.new_int32(win.get_pid() ?? 0),
        'app_id': str(app ? app.get_id() : ''),
        'app_name': str(app ? app.get_name() : ''),
        'sandboxed_app_id': str(win.get_sandboxed_app_id()),
        'gtk_app_id': str(win.get_gtk_application_id()),
    };
}

export default class G13dFocusExtension extends Extension {
    enable() {
        this._dbus = Gio.DBusExportedObject.wrapJSObject(IFACE, this);
        this._dbus.export(Gio.DBus.session, OBJECT_PATH);
        this._focusId = global.display.connect('notify::focus-window', () => this._emit());
    }

    disable() {
        if (this._focusId) {
            global.display.disconnect(this._focusId);
            this._focusId = 0;
        }
        if (this._dbus) {
            this._dbus.unexport();
            this._dbus = null;
        }
    }

    get Version() {
        return VERSION;
    }

    // Answer `invocation` with reply() when it comes from the g13d daemon, refuse anyone else.
    _forDaemon(invocation, reply) {
        Gio.DBus.session.call('org.freedesktop.DBus', '/org/freedesktop/DBus', 'org.freedesktop.DBus',
            'GetNameOwner', new GLib.Variant('(s)', [DAEMON]), new GLib.VariantType('(s)'),
            Gio.DBusCallFlags.NONE, -1, null, (conn, res) => {
                let owner = '';
                try {
                    [owner] = conn.call_finish(res).deepUnpack();
                } catch (_e) {
                    owner = '';
                }
                if (owner && owner === invocation.get_sender()) {
                    invocation.return_value(reply());
                } else {
                    invocation.return_dbus_error('org.freedesktop.DBus.Error.AccessDenied',
                        'only the g13d daemon may ask which windows are open');
                }
            });
    }

    GetFocusAsync(_params, invocation) {
        this._forDaemon(invocation, () => new GLib.Variant('(a{sv})', [describe(global.display.focus_window)]));
    }

    ListWindowsAsync(_params, invocation) {
        this._forDaemon(invocation, () => new GLib.Variant('(aa{sv})', [this._windows()]));
    }

    _windows() {
        const seen = new Set();
        const out = [];
        for (const actor of global.get_window_actors()) {
            const win = actor.meta_window;
            if (!win || win.is_skip_taskbar())
                continue;
            const d = describe(win);
            const key = `${d.wm_class.unpack()}|${d.pid.unpack()}`;
            if (seen.has(key))
                continue;
            seen.add(key);
            out.push(d);
        }
        return out;
    }

    _emit() {
        if (!this._dbus)
            return;
        try {
            // unicast to the daemon: other clients of the session bus do not see the focus history
            Gio.DBus.session.emit_signal(DAEMON, OBJECT_PATH, IFACE_NAME, 'FocusChanged',
                new GLib.Variant('(a{sv})', [describe(global.display.focus_window)]));
        } catch (_e) {
            // daemon not running
        }
    }
}
