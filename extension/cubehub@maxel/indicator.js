// The icon in the top bar (port of MenuBarController + MenuBarCube): the mini cube, and on
// click the list of the sessions plus the app's options. The menu is rebuilt on each opening.

import Cairo from 'cairo';
import GLib from 'gi://GLib';
import GObject from 'gi://GObject';
import St from 'gi://St';

import * as PanelMenu from 'resource:///org/gnome/shell/ui/panelMenu.js';
import * as PopupMenu from 'resource:///org/gnome/shell/ui/popupMenu.js';

import {Cube as C, LONG_LABEL, MenuBar as M, STATUS_COLOR} from './constants.js';

// Frame of the working loop at a time (WorkingLoop.swift): the loop's durations, cycled.
const LOOP = Array.from({length: 21}, (_, i) => i + 1).map(n =>
    [n, C.workingBlinkFrames.has(n) ? C.blinkFrameMs : C.workingLongFramesMs[n] ?? C.workingFrameMs]);
const LOOP_MS = LOOP.reduce((s, [, d]) => s + d, 0);

function workingFrame(ms) {
    let t = ms % LOOP_MS;
    for (const [n, d] of LOOP) {
        if (t < d)
            return n;
        t -= d;
    }
    return 1;
}

export function hex([r, g, b]) {
    return `#${[r, g, b].map(v => v.toString(16).padStart(2, '0')).join('')}`;
}

export const Indicator = GObject.registerClass(
class CubeHubIndicator extends PanelMenu.Button {
    _init(ext) {
        super._init(0.5, 'Cube Hub');
        this._ext = ext;
        this._mood = 'sleeping';
        this._moodAt = 0;
        this._timer = 0;
        this._pose = null;
        const h = M.iconHeight;
        this._area = new St.DrawingArea({
            width: Math.ceil(h * ext.menubarFrames.aspect), height: Math.ceil(h + M.jumpHeight),
            y_align: 2 /* Clutter.ActorAlign.CENTER */,
        });
        this._area.connect('repaint', a => this._paint(a));
        this.add_child(this._area);
        this.menu.connect('open-state-changed', (m, open) => {
            if (open)
                this._rebuild();
        });
    }

    destroy() {
        if (this._timer)
            GLib.source_remove(this._timer);
        this._timer = 0;
        super.destroy();
    }

    // The mini cube shows what the widget's cube shows, at the same moment.
    show(mood) {
        if (mood === this._mood && this._pose)
            return;
        this._mood = mood;
        this._moodAt = GLib.get_monotonic_time() / 1000;
        if (this._timer)
            GLib.source_remove(this._timer);
        this._timer = 0;
        this._update();
        if (mood === 'working' || mood === 'waiting') {
            this._timer = GLib.timeout_add(GLib.PRIORITY_DEFAULT, Math.round(1000 / M.framesPerSecond), () => {
                this._update();
                return GLib.SOURCE_CONTINUE;
            });
        }
    }

    _update() {
        const now = GLib.get_monotonic_time() / 1000;
        let pose;
        switch (this._mood) {
        case 'working':
            pose = ['Travail', workingFrame(GLib.get_real_time() / 1000), 'blue', 0];
            break;
        case 'waiting': {
            const t = ((now - this._moodAt) / 1000) % C.reminderJumpInterval;
            const lift = t < C.jumpDuration ? M.jumpHeight * Math.sin(Math.PI * t / C.jumpDuration) : 0;
            pose = ['Travail', 1, 'orange', Math.round(lift * 4) / 4];
            break;
        }
        case 'celebrating':
        case 'done':
            pose = ['Travail', 1, 'green', 0];
            break;
        default:
            pose = ['Sommeil', M.sleepFrame, 'blue', 0];
        }
        if (this._pose && pose.every((v, i) => v === this._pose[i]))
            return;
        this._pose = pose;
        this._area.queue_repaint();
    }

    _paint(area) {
        const cr = area.get_context();
        const [folder, number, tint, lift] = this._pose ?? ['Sommeil', M.sleepFrame, 'blue', 0];
        const img = this._ext.menubarFrames.get(tint, folder, number);
        const [, h] = area.get_surface_size();
        if (img) {
            const scale = (h - M.jumpHeight * (h / (M.iconHeight + M.jumpHeight))) / img.getHeight();
            cr.translate(0, h - img.getHeight() * scale - lift * scale * img.getHeight() / M.iconHeight);
            cr.scale(scale, scale);
            cr.setSourceSurface(img, 0, 0);
            cr.getSource().setFilter(Cairo.Filter.GOOD);
            cr.paint();
        }
        cr.$dispose();
    }

    // Menu

    _rebuild() {
        const ext = this._ext, state = ext.state, menu = this.menu;
        menu.removeAll();
        const sessions = state?.sessions ?? [];
        if (!sessions.length) {
            const empty = new PopupMenu.PopupMenuItem('Aucune session', {reactive: false});
            menu.addMenuItem(empty);
        }
        sessions.forEach((s, i) => {
            const item = new PopupMenu.PopupMenuItem('');
            const c = hex(STATUS_COLOR[s.status]);
            item.label.clutter_text.set_markup(`<span foreground="${c}">●</span> ${GLib.markup_escape_text(s.projectName, -1)}` +
                `   <span foreground="${c}">${LONG_LABEL[s.status]}</span>`);
            item.setOrnament(i === 0 ? PopupMenu.Ornament.CHECK : PopupMenu.Ornament.NONE);
            // A session chosen here comes to the front and opens in the Hub.
            item.connect('activate', () => {
                ext.call('Activate', s.id);
                ext.call('OpenSession', s.id);
            });
            menu.addMenuItem(item);
        });
        menu.addMenuItem(new PopupMenu.PopupSeparatorMenuItem());
        menu.addAction('Ouvrir le Cube Hub', () => ext.call('OpenHub'));
        const widget = new PopupMenu.PopupSwitchMenuItem('Afficher le widget', state?.widget?.widgetVisible ?? true);
        widget.connect('toggled', (i, on) => ext.setSetting('widgetVisible', on));
        menu.addMenuItem(widget);
        const login = new PopupMenu.PopupSwitchMenuItem('Lancer au démarrage', !!state?.launchAtLogin);
        login.connect('toggled', (i, on) => ext.setSetting('launchAtLogin', on));
        menu.addMenuItem(login);
        menu.addAction('Réglages…', () => ext.call('OpenSettings', ''));
        menu.addMenuItem(new PopupMenu.PopupSeparatorMenuItem());
        menu.addMenuItem(this._telegramMenu(state?.telegram ?? {}));
        menu.addMenuItem(new PopupMenu.PopupSeparatorMenuItem());
        menu.addAction('Quitter Cube Hub', () => ext.call('Quit'));
    }

    // "Telegram ▸": the general switch, the setup page, the projects, the last sending error.
    _telegramMenu(tg) {
        const ext = this._ext;
        const sub = new PopupMenu.PopupSubMenuMenuItem(tg.lastError ? 'Telegram ⚠︎' : 'Telegram');
        const toggle = (label, key, on) => {
            const item = new PopupMenu.PopupSwitchMenuItem(label, !!on);
            item.connect('toggled', (i, value) => ext.setSetting(key, value));
            sub.menu.addMenuItem(item);
        };
        const line = text => sub.menu.addMenuItem(new PopupMenu.PopupMenuItem(text, {reactive: false}));
        toggle('Notifications Telegram', 'telegramEnabled', tg.enabled);
        toggle('Toujours envoyer (même si je suis devant l\'ordi)', 'telegramAlwaysSend', tg.alwaysSend);
        toggle('Activer par défaut pour les nouveaux projets', 'telegramOnForNewProjects', tg.onForNew);
        toggle('Commandes depuis Telegram (répondre à une notification)', 'telegramRemoteEnabled', tg.remoteEnabled);
        if (tg.remoteEnabled && tg.unlockedUntil && tg.unlockedUntil * 1000 > Date.now()) {
            const until = GLib.DateTime.new_from_unix_local(Math.floor(tg.unlockedUntil)).format('%H:%M');
            line(`🔓 Déverrouillé jusqu'à ${until}`);
            sub.menu.addAction('Verrouiller maintenant', () => ext.call('Debug', 'lock'));
        } else if (tg.remoteEnabled) {
            line('🔒 Verrouillé (envoie /unlock et le code)');
        }
        sub.menu.addAction('Code de déverrouillage…', () => ext.call('OpenSettings', 'telegramCommands'));
        sub.menu.addMenuItem(new PopupMenu.PopupSeparatorMenuItem('Telegram par projet'));
        const folders = Object.keys(tg.projects ?? {}).sort((a, b) =>
            GLib.path_get_basename(a).localeCompare(GLib.path_get_basename(b), undefined, {numeric: true}));
        if (!folders.length)
            line('Aucun projet pour l\'instant');
        for (const folder of folders) {
            const item = new PopupMenu.PopupSwitchMenuItem(GLib.path_get_basename(folder), tg.projects[folder] ?? tg.onForNew);
            item.connect('toggled', () => ext.call('ToggleTelegramProject', folder));
            sub.menu.addMenuItem(item);
        }
        sub.menu.addMenuItem(new PopupMenu.PopupSeparatorMenuItem());
        sub.menu.addAction('Configurer Telegram…', () => ext.call('OpenSettings', 'telegramConnection'));
        if (!tg.configured)
            line('Pas encore configuré');
        else if (tg.lastError)
            line(`⚠︎ Dernier envoi échoué : ${tg.lastError}`);
        return sub;
    }
});
