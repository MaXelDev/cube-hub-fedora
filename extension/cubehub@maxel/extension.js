// Cube Hub for GNOME Shell: draws the widget (always on top, on every workspace), the
// top-bar icon and the Ctrl+Alt+W shortcut. The app (python, io.github.CubeHub on D-Bus)
// owns the sessions and settings: it sends its state, this extension sends clicks back.
// Only the Shell can keep a window above the others and read the pointer under Wayland,
// which is why the drawing lives here (port of WidgetWindowController + CardStackView).

import Clutter from 'gi://Clutter';
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import Meta from 'gi://Meta';
import Shell from 'gi://Shell';
import St from 'gi://St';

import {Extension} from 'resource:///org/gnome/shell/extensions/extension.js';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';
import * as PopupMenu from 'resource:///org/gnome/shell/ui/popupMenu.js';

import {CubeAnimator} from './animator.js';
import {LONG_LABEL, Window as W} from './constants.js';
import {Frames} from './frames.js';
import {Indicator} from './indicator.js';
import {Widget, canvasSize} from './widget.js';

const BUS_NAME = 'io.github.CubeHub';
const PATH = '/io/github/CubeHub';

const SHELL_IFACE = `<node><interface name="io.github.CubeHub.Shell">
  <method name="FocusPid"><arg type="u" name="pid"/><arg type="b" direction="out"/></method>
</interface></node>`;

export default class CubeHubExtension extends Extension {
    enable() {
        this.state = null;
        this.cardFrames = new Frames(`${this.path}/frames/card`);
        this.menubarFrames = new Frames(`${this.path}/frames/menubar`);
        this._appRunning = false;
        this._repaintId = 0;
        this._click = null;

        this._cube = new CubeAnimator('sleeping', {
            onChange: () => this._queueRepaint(),
            playSound: name => this.call('PlaySound', name),
            mouseOffset: () => this._mouseOffset(),
        });
        this._widget = new Widget(this.cardFrames, this._cube);

        // The whole drawing (cards + halo margin) never catches the mouse; only `_hit`,
        // kept on the cards' area, does: elsewhere, clicks reach the windows below.
        this._container = new St.Widget({reactive: false, visible: false});
        this._area = new St.DrawingArea({reactive: false});
        this._area.connect('repaint', a => this._paint(a));
        this._hit = new St.Widget({reactive: true, track_hover: true});
        this._container.add_child(this._area);
        this._container.add_child(this._hit);
        Main.layoutManager.addTopChrome(this._container, {affectsInputRegion: false, trackFullscreen: true});
        Main.layoutManager.trackChrome(this._hit, {affectsInputRegion: true});
        this._hit.connect('button-press-event', (a, e) => this._press(e));
        this._hit.connect('button-release-event', (a, e) => this._release(e));
        this._hit.connect('motion-event', (a, e) => this._motion(e));
        this._hit.connect('leave-event', () => {
            this._widget.hover = null;
            this._queueRepaint();
        });
        this._monitorsId = Main.layoutManager.connect('monitors-changed', () => this._place());

        this._indicator = new Indicator(this);
        Main.panel.addToStatusArea(this.uuid, this._indicator);
        this._indicator.visible = false;

        // Ctrl+Alt+W, from any app: same setting as "Afficher le widget".
        this._settings = this.getSettings();
        Main.wm.addKeybinding('toggle-widget', this._settings, Meta.KeyBindingFlags.NONE,
            Shell.ActionMode.NORMAL | Shell.ActionMode.OVERVIEW,
            () => this.setSetting('widgetVisible', !(this.state?.widget?.widgetVisible ?? true)));

        // Focusing a session's terminal (the app may not raise another app's window).
        this._shellObject = Gio.DBusExportedObject.wrapJSObject(SHELL_IFACE, this);
        this._shellObject.export(Gio.DBus.session, '/io/github/CubeHub/Shell');

        this._signals = ['StateChanged', 'CueSound'].map(name => Gio.DBus.session.signal_subscribe(
            BUS_NAME, BUS_NAME, name, PATH, null, Gio.DBusSignalFlags.NONE,
            (c, s, p, i, sig, params) => this._onSignal(sig, params.deep_unpack()[0])));
        this._watch = Gio.bus_watch_name(Gio.BusType.SESSION, BUS_NAME, Gio.BusNameWatcherFlags.NONE,
            () => this._appeared(), () => this._vanished());
        // Starts the app (D-Bus activation) if it does not run yet.
        this._fetchState(true);
    }

    disable() {
        Main.wm.removeKeybinding('toggle-widget');
        this._signals.forEach(id => Gio.DBus.session.signal_unsubscribe(id));
        Gio.bus_unwatch_name(this._watch);
        this._shellObject.unexport();
        Main.layoutManager.disconnect(this._monitorsId);
        if (this._repaintId)
            GLib.source_remove(this._repaintId);
        if (this._click?.timer)
            GLib.source_remove(this._click.timer);
        this._menu?.destroy();
        this._menuSource?.destroy();
        this._cube.destroy();
        this._indicator.destroy();
        Main.layoutManager.untrackChrome(this._hit);
        Main.layoutManager.removeChrome(this._container);
        this._container.destroy();
        this._settings = this._indicator = this._container = this._area = this._hit = null;
        this._cube = this._widget = this._shellObject = this._menu = this._menuSource = null;
        this.state = null;
    }

    // D-Bus

    call(method, ...args) {
        const sig = {SetSetting: '(ss)', Activate: '(s)', OpenSession: '(s)', OpenSettings: '(s)', PlaySound: '(s)',
            ToggleTelegramProject: '(s)', ToggleRemoteProject: '(s)', Debug: '(s)'}[method];
        Gio.DBus.session.call(BUS_NAME, PATH, BUS_NAME, method, sig ? new GLib.Variant(sig, args) : null, null,
            Gio.DBusCallFlags.NONE, -1, null, (c, res) => {
                try {
                    c.call_finish(res);
                } catch (e) {
                    console.warn(`Cube Hub: ${method} failed: ${e.message}`);
                }
            });
    }

    setSetting(key, value) {
        this.call('SetSetting', key, JSON.stringify(value));
    }

    _fetchState(autoStart) {
        Gio.DBus.session.call(BUS_NAME, PATH, BUS_NAME, 'GetState', null, new GLib.VariantType('(s)'),
            autoStart ? Gio.DBusCallFlags.NONE : Gio.DBusCallFlags.NO_AUTO_START, -1, null, (c, res) => {
                try {
                    this._apply(JSON.parse(c.call_finish(res).deep_unpack()[0]));
                } catch (e) {
                    console.warn(`Cube Hub: app unavailable: ${e.message}`);
                }
            });
    }

    _appeared() {
        this._appRunning = true;
        this._fetchState(false);
    }

    // The app quit: the widget and the icon go away with it, like on macOS.
    _vanished() {
        this._appRunning = false;
        if (!this._container)
            return;
        this._container.hide();
        this._indicator.visible = false;
        this.state = null;
    }

    _onSignal(name, value) {
        if (name === 'CueSound')
            this._cube.cue(value);
        else
            this._apply(JSON.parse(value));
    }

    _apply(state) {
        if (!this._container)
            return;
        const first = !this.state;
        const old = this.state?.widget ?? {};
        this.state = state;
        const w = state.widget;
        this._widget.telegram = state.telegram;
        if (w.widgetScale !== old.widgetScale)
            this._widget.scale = w.widgetScale;
        this._widget.setCollapsed(w.widgetCollapsed, !first);
        this._widget.setState(state);
        this._cube.mood = state.mood;
        this._indicator.visible = true;
        this._indicator.show(state.mood);
        if (first || w.widgetScale !== old.widgetScale || JSON.stringify(w.widgetTopLeft) !== JSON.stringify(old.widgetTopLeft))
            this._place();
        this._container.visible = !!w.widgetVisible;
        this._updateHitArea();
        this._queueRepaint();
    }

    // Placement

    _place() {
        const [w, h] = canvasSize(this._widget.scale);
        this._area.set_size(w, h);
        this._container.set_size(w, h);
        const saved = this.state?.widget?.widgetTopLeft;
        let [x, y] = saved ?? [null, null];
        // Ignore the saved spot if it is no longer on any screen (display unplugged).
        const onScreen = x !== null && Main.layoutManager.monitors.some(m =>
            x >= m.x - 1 && x <= m.x + m.width && y >= m.y - 1 && y <= m.y + m.height);
        if (!onScreen) {
            // Top-right corner of the main screen (the card, not the halo, at the inset).
            const area = Main.layoutManager.getWorkAreaForMonitor(Main.layoutManager.primaryIndex);
            const m = W.haloMargin * this._widget.scale;
            x = area.x + area.width - (w - m) - W.defaultScreenInset;
            y = area.y + W.defaultScreenInset - m;
        }
        this._container.set_position(Math.round(x), Math.round(y));
    }

    _updateHitArea() {
        const [x, y, w, h] = this._widget.cardsArea();
        this._hit.set_position(Math.round(x), Math.round(y));
        this._hit.set_size(Math.ceil(w), Math.ceil(h));
    }

    // Drawing

    _queueRepaint() {
        if (!this._area)
            return;
        this._area.queue_repaint();
        // Keeps drawing every frame while something moves.
        if (!this._repaintId && this._widget.isAnimating()) {
            this._repaintId = GLib.timeout_add(GLib.PRIORITY_DEFAULT, 16, () => {
                this._area.queue_repaint();
                if (this._widget.isAnimating())
                    return GLib.SOURCE_CONTINUE;
                this._repaintId = 0;
                return GLib.SOURCE_REMOVE;
            });
        }
    }

    _paint(area) {
        const cr = area.get_context();
        this._widget.paint(cr);
        cr.$dispose();
    }

    // Where the mouse is, compared to the cube's center (for the "task completed" eyes).
    _mouseOffset() {
        if (!this._container?.visible)
            return null;
        const [px, py] = global.get_pointer();
        const [cx, cy] = this._widget.cubeCenter();
        const [x, y] = this._container.get_position();
        return {dx: px - (x + cx), dy: py - (y + cy)};
    }

    // Mouse

    _local(event) {
        const [sx, sy] = event.get_coords();
        const [x, y] = this._container.get_position();
        return [sx - x, sy - y];
    }

    _motion(event) {
        const [lx, ly] = this._local(event);
        this._widget.hover = {x: lx, y: ly};
        const press = this._press_;
        if (press) {
            const [sx, sy] = event.get_coords();
            if (!press.dragging && Math.hypot(sx - press.sx, sy - press.sy) > W.dragThreshold)
                press.dragging = true;
            if (press.dragging)
                this._container.set_position(Math.round(press.x + sx - press.sx), Math.round(press.y + sy - press.sy));
        }
        this._queueRepaint();
        return Clutter.EVENT_PROPAGATE;
    }

    _press(event) {
        const button = event.get_button();
        if (button === Clutter.BUTTON_SECONDARY) {
            this._openMenu(event);
            return Clutter.EVENT_STOP;
        }
        if (button !== Clutter.BUTTON_PRIMARY)
            return Clutter.EVENT_PROPAGATE;
        const [sx, sy] = event.get_coords();
        const [x, y] = this._container.get_position();
        this._press_ = {sx, sy, x, y, dragging: false};
        return Clutter.EVENT_STOP;
    }

    _release(event) {
        const press = this._press_;
        this._press_ = null;
        if (!press || event.get_button() !== Clutter.BUTTON_PRIMARY)
            return Clutter.EVENT_PROPAGATE;
        if (press.dragging) {
            const [x, y] = this._container.get_position();
            this.state.widget.widgetTopLeft = [x, y];   // avoids a jump back before the app answers
            this.setSetting('widgetTopLeft', [x, y]);
            return Clutter.EVENT_STOP;
        }
        const [lx, ly] = this._local(event);
        const hit = this._widget.hitTest(lx, ly);
        if (hit?.kind === 'bell') {
            this.call('ToggleTelegramProject', hit.folder);
            return Clutter.EVENT_STOP;
        }
        if (hit?.kind === 'reply') {
            this.call('ToggleRemoteProject', hit.folder);
            return Clutter.EVENT_STOP;
        }
        this._registerClick(lx, ly);
        return Clutter.EVENT_STOP;
    }

    // Tells single and double clicks apart with a short delay: a single click acts as soon
    // as no second click can follow.
    _registerClick(x, y) {
        const now = GLib.get_monotonic_time() / 1e6;
        const last = this._click;
        if (last && now - last.at < W.doubleClickWindow && Math.hypot(x - last.x, y - last.y) < 6) {
            GLib.source_remove(last.timer);
            this._click = null;
            // Double click: opens the card's session in the Cube Hub (a card below comes first).
            const back = this._widget.backCardAt(x, y);
            if (back)
                this.call('Activate', back.id);
            this.call('OpenSession', (back ?? this.state?.sessions?.[0])?.id ?? '');
            return;
        }
        if (last)
            GLib.source_remove(last.timer);
        const click = {at: now, x, y};
        click.timer = GLib.timeout_add(GLib.PRIORITY_DEFAULT, W.doubleClickWindow * 1000, () => {
            if (this._click === click)
                this._click = null;
            // One click: front card (or the folded cube) folds or unfolds; a card below comes forward.
            const back = this._widget.backCardAt(x, y);
            if (back)
                this.call('Activate', back.id);
            else
                this.setSetting('widgetCollapsed', !this.state?.widget?.widgetCollapsed);
            return GLib.SOURCE_REMOVE;
        });
        this._click = click;
    }

    // Right-click menu (WidgetRootView's contextMenu)

    _openMenu(event) {
        this._menu?.destroy();
        this._menuSource?.destroy();
        const [sx, sy] = event.get_coords();
        this._menuSource = new St.Widget({x: sx, y: sy, width: 1, height: 1});
        Main.uiGroup.add_child(this._menuSource);
        const menu = new PopupMenu.PopupMenu(this._menuSource, 0, St.Side.TOP);
        this._menu = menu;
        Main.uiGroup.add_child(menu.actor);
        this._menuManager ??= new PopupMenu.PopupMenuManager(this._hit);
        this._menuManager.addMenu(menu);
        this._fillMenu(menu, event);
        menu.connect('open-state-changed', (m, open) => {
            if (!open) {
                GLib.idle_add(GLib.PRIORITY_DEFAULT, () => {
                    if (this._menu === menu) {
                        menu.destroy();
                        this._menuSource?.destroy();
                        this._menu = this._menuSource = null;
                    }
                    return GLib.SOURCE_REMOVE;
                });
            }
        });
        menu.open(true);
    }

    _fillMenu(menu, event) {
        const state = this.state ?? {sessions: [], widget: {}, telegram: {}};
        const [lx, ly] = this._local(event);
        const hovered = this._widget.backCardAt(lx, ly) ?? (this._widget.collapsed ? null : state.sessions[0]);
        // The card under the mouse offers its Telegram setting.
        if (hovered?.folder && state.telegram.enabled) {
            const on = state.telegram.projects?.[hovered.folder] ?? state.telegram.onForNew;
            const item = new PopupMenu.PopupSwitchMenuItem(`Telegram pour ${hovered.projectName}`, !!on);
            item.connect('toggled', () => this.call('ToggleTelegramProject', hovered.folder));
            menu.addMenuItem(item);
            menu.addMenuItem(new PopupMenu.PopupSeparatorMenuItem());
        }
        if (state.sessions.length) {
            menu.addMenuItem(new PopupMenu.PopupSeparatorMenuItem('Sessions'));
            state.sessions.forEach((s, i) => {
                menu.addAction(`${i === 0 ? '✓ ' : ''}${s.projectName} — ${LONG_LABEL[s.status]}`, () => {
                    this.call('Activate', s.id);
                    this.call('OpenSession', s.id);
                });
            });
        }
        menu.addAction('Nouvelle session…', () => this.call('NewSession'));
        menu.addAction('Ouvrir le Cube Hub', () => this.call('OpenHub'));
        menu.addMenuItem(new PopupMenu.PopupSeparatorMenuItem());
        menu.addAction(state.widget.widgetCollapsed ? 'Déplier' : 'Replier',
            () => this.setSetting('widgetCollapsed', !state.widget.widgetCollapsed));
        const size = new PopupMenu.PopupSubMenuMenuItem('Taille du widget');
        for (const choice of W.scaleChoices) {
            const item = size.menu.addAction(`${Math.round(choice * 100)} %`, () => this.setSetting('widgetScale', choice));
            item.setOrnament(choice === state.widget.widgetScale ? PopupMenu.Ornament.CHECK : PopupMenu.Ornament.NONE);
        }
        menu.addMenuItem(size);
        menu.addAction('Réglages…', () => this.call('OpenSettings', ''));
        menu.addMenuItem(new PopupMenu.PopupSeparatorMenuItem());
        const debug = new PopupMenu.PopupSubMenuMenuItem('Debug');
        const d = (label, action) => debug.menu.addAction(label, () => this.call('Debug', action));
        d('Fenêtre d\'accueil', 'welcome');
        d('Hub de démo (marche / arrêt)', 'hubDemo');
        d('Vraies sessions', 'real');
        debug.menu.addMenuItem(new PopupMenu.PopupSeparatorMenuItem('Démo · projet actif'));
        d('Aucune session', 'none');
        d('Bosse', 'working');
        d('Attend ta réponse', 'waiting');
        d('Réponse terminée', 'finishAnswer');
        d('Tâche terminée', 'completeTask');
        debug.menu.addMenuItem(new PopupMenu.PopupSeparatorMenuItem('Démo · cartes du dessous'));
        d('Une carte passe en attente', 'backWaits');
        for (const n of [0, 1, 2, 3])
            d(n === 3 ? '3 (une reste cachée)' : `${n}`, `back${n}`);
        menu.addMenuItem(debug);
        menu.addMenuItem(new PopupMenu.PopupSeparatorMenuItem());
        menu.addAction('Quitter Cube Hub', () => this.call('Quit'));
    }

    // D-Bus method of the Shell side: brings to the front the window of the terminal
    // that runs this process (the window whose process is one of its parents).
    FocusPid(pid) {
        const chain = new Set();
        for (let p = pid; p > 1 && chain.size < 32;) {
            chain.add(p);
            try {
                const [, bytes] = GLib.file_get_contents(`/proc/${p}/stat`);
                const text = new TextDecoder().decode(bytes);
                p = parseInt(text.slice(text.lastIndexOf(')') + 2).split(' ')[1], 10);
            } catch {
                break;
            }
        }
        const win = global.get_window_actors().map(a => a.meta_window)
            .find(w => chain.has(w.get_pid()));
        if (!win)
            return false;
        Main.activateWindow(win);
        return true;
    }
}

