// The Cube Hub's page: the list of sessions on the left, the selected one on the right. The app
// (cubehub/hub.py) owns the state and sends it whole after each change.
import {cube, el} from './bridge.js';
import {LONG_LABEL, SHORT_LABEL} from './constants.js';
import {animateCubes, cube as cubeCanvas, phaseOf} from './cubes.js';
import {formatDuration, formatTokens} from './format.js';
import {Frames} from './frames.js';
import {icons} from './icons.js';

const $ = id => document.getElementById(id);
const list = $('list');
const ROW_GAP = 8, DRAG_START = 4;
let state = null;
let edit = null;        // the theme being named: {kind: 'new' | 'rename', id (theme) or key (card)}
let drag = null;
let redrawCubes = () => {};

// Texts

function statusLine(item, {short = false, tokens = false, fallback = item.fallback} = {}) {
    const s = item.session;
    if (!s)
        return el('div', {className: 'detail ellipsis', textContent: fallback});
    return el('div', {className: 'detail ellipsis'},
        el('span', {className: 'status', textContent: (short ? SHORT_LABEL : LONG_LABEL)[s.status]}),
        `  ·  ${formatDuration(s.startedAt)}${tokens ? `  ·  ${formatTokens(s.contextTokens)}` : ''}`);
}

const accent = (e, item) => {
    if (item.session)
        e.style.setProperty('--s', `var(--${item.session.status})`);
    return e;
};

const items = () => state.sections.flatMap(s => s.items);
const isSelected = i => state.selection && i.kind === state.selection[0] && i.objId === state.selection[1];

// The list

function renderList() {
    if (drag || edit?.input)
        return;     // nothing moves under the mouse, nor while a name is being typed
    const before = new Map([...list.querySelectorAll('[data-flip]')].map(e => [e.dataset.flip, e.getBoundingClientRect().top]));
    let position = 0;
    const out = [];
    const nothing = !state.hasThemes && !items().length;
    const newField = edit?.kind === 'new' ? () => field(state.nextColor, '') : null;
    let fieldPlaced = false;
    if (!nothing) {
        for (const sec of state.sections) {
            if (!sec.theme && newField) {
                out.push(newField());
                fieldPlaced = true;
            }
            out.push(section(sec, () => ++position));
        }
    }
    if (newField && !fieldPlaced)
        out.push(newField());
    out.push(el('button', {className: 'new', title: 'Nouvelle session Claude (Ctrl+Maj+N)', onclick: () => cube.send('newProject')},
        el('span', {className: 'box'}, icons.plus(14)),
        el('span', {className: 'texts'},
            el('span', {className: 'name', textContent: 'Nouveau cube'}),
            el('span', {className: 'detail ellipsis', textContent: 'Choisir un dossier pour y lancer Claude'}))));
    list.classList.toggle('themed', state.hasThemes);
    list.replaceChildren(...out);
    for (const p of list.querySelectorAll('.panel'))
        p.style.setProperty('--top', `${p.previousElementSibling.offsetHeight}px`);
    for (const e of list.querySelectorAll('[data-flip]')) {
        const old = before.get(e.dataset.flip), dy = old === undefined ? 0 : old - e.getBoundingClientRect().top;
        if (Math.abs(dy) > 1)
            e.animate([{transform: `translateY(${dy}px)`}, {transform: 'none'}], {duration: 220, easing: 'ease-out'});
    }
    if (edit?.input) {
        edit.input.focus();
        edit.input.select();
    }
    redrawCubes();
}

function section(sec, nextPosition) {
    const e = el('div', {className: `section${sec.theme ? ' theme' : ''}${sec.collapsed ? ' collapsed' : ''}`});
    if (sec.color)
        e.style.setProperty('--c', sec.color);
    const head = el('div', {className: 'head'});
    head.dataset.flip = `header-${sec.id}`;
    if (edit?.kind === 'rename' && edit.id === sec.id) {
        head.append(field(sec.color, sec.name));
    } else {
        head.append(el('div', {
            className: 'tab', onclick: () => cube.send('toggleSection', sec.id),
            oncontextmenu: ev => menu(ev, 'sectionMenu', sec.id),
        }, sec.theme ? el('span', {className: 'dot'}) : null, el('span', {className: 'ellipsis', textContent: sec.name}),
        el('span', {className: 'count', textContent: sec.items.length}), icons.chevron(10)));
    }
    e.append(head);
    if (sec.collapsed)
        return e;
    if (sec.theme)
        e.append(el('div', {className: 'panel'}));
    const cards = el('div', {className: 'cards'});
    if (!sec.items.length) {
        const empty = el('div', {className: 'empty', textContent: 'Vide · glisse une session ici'});
        empty.dataset.flip = `empty-${sec.id}`;
        cards.append(empty);
    }
    for (const item of sec.items)
        cards.append(row(item, nextPosition()));
    e.append(cards);
    return e;
}

function row(item, position) {
    const s = item.session;
    const card = accent(el('div', {className: `card${isSelected(item) ? ' selected' : ''}`}), item);
    card.append(cubeCanvas(40, s?.status, phaseOf(item.name)),
        el('div', {className: 'texts'},
            el('div', {className: 'top'}, el('span', {className: 'name ellipsis', textContent: item.name}),
                item.inTerminal ? el('span', {className: 'tag', textContent: 'Terminal'}) : null),
            statusLine(item, {short: true}),
            s?.currentTask ? el('div', {className: 'detail ellipsis', textContent: s.currentTask}) : null));
    if (state.telegram.enabled && item.folder) {
        const button = (kind, on, message, title) => el('button', {
            className: on ? 'on' : '', title, onpointerdown: ev => ev.stopPropagation(),
            onclick: ev => (ev.stopPropagation(), cube.send(message, item.folder)),
        }, icons[kind](13, on));
        card.append(el('div', {className: 'tg'},
            state.telegram.remoteEnabled ? button('reply', item.reply, 'toggleRemote', 'Répondre depuis Telegram à ce projet') : null,
            button('bell', item.bell, 'toggleTelegram', 'Notifications Telegram pour ce projet')));
    }
    card.title = [item.name, s ? LONG_LABEL[s.status] : item.fallback, s && formatDuration(s.startedAt), s?.currentTask,
        item.inTerminal && 'dans un terminal', item.folder].filter(Boolean).join(' · ');
    card.addEventListener('pointerdown', ev => ev.button === 0 && pressCard(ev, item, card));
    card.addEventListener('contextmenu', ev => menu(ev, 'rowMenu', item.id));
    const r = el('div', {className: 'row'}, el('span', {className: 'position', textContent: position}), card);
    r.dataset.flip = `row-${item.id}`;
    return r;
}

function menu(ev, name, ...args) {
    ev.preventDefault();
    ev.stopPropagation();
    cube.send(name, ...args);
}

// Naming a theme

function field(color, value) {
    const input = el('input', {value, placeholder: 'Nom du thème (Freelance, Projet perso…)', spellcheck: false});
    edit.input = input;
    const finish = save => {
        if (edit?.input !== input)
            return;
        const {kind, id, key} = edit, name = input.value.trim();
        edit = null;
        if (save && name && kind === 'new')
            cube.send('addTheme', name, key ?? null);
        else if (save && name && name !== value)
            cube.send('renameTheme', id, name);
        renderList();
    };
    input.addEventListener('keydown', ev => {
        ev.stopPropagation();
        if (ev.key === 'Enter' || ev.key === 'Escape')
            finish(ev.key === 'Enter');
    });
    input.addEventListener('blur', () => finish(true));
    const f = el('div', {className: 'field'}, el('span', {className: 'dot'}), input);
    f.style.setProperty('--c', color);
    return f;
}

function startEdit(kind, value) {
    edit = kind === 'new' ? {kind, key: value} : {kind, id: value};
    renderList();
}

// Dragging a card (port of HubSidebar's reorderable/drop logic). Positions are measured when the
// drag starts; the list does not change meanwhile, its elements only slide to make room.

function pressCard(ev, item, card) {
    const start = ev.clientY, x = ev.clientX;
    card.setPointerCapture(ev.pointerId);
    const move = e => {
        if (!drag && Math.hypot(e.clientY - start, e.clientX - x) >= DRAG_START)
            beginDrag(item);
        if (drag)
            updateDrag(e.clientY - start);
    };
    const up = e => {
        card.removeEventListener('pointermove', move);
        card.removeEventListener('pointerup', up);
        card.removeEventListener('pointercancel', up);
        if (drag)
            endDrag(e.type === 'pointerup');
        else if (e.type === 'pointerup')
            cube.send('select', item.kind, item.objId);
    };
    card.addEventListener('pointermove', move);
    card.addEventListener('pointerup', up);
    card.addEventListener('pointercancel', up);
}

function beginDrag(item) {
    const places = [];
    [...list.querySelectorAll('.section')].forEach((sec, section) => {
        for (const e of sec.querySelectorAll('[data-flip]')) {
            const r = e.getBoundingClientRect(), id = e.dataset.flip;
            places.push({e, id, kind: id.split('-')[0], section, top: r.top, bottom: r.bottom});
        }
    });
    const from = places.findIndex(p => p.id === `row-${item.id}`);
    if (from < 0)
        return;
    drag = {item, places, from, dy: 0, slot: places[from].bottom - places[from].top + ROW_GAP};
    places[from].e.classList.add('dragging');
    for (const p of places) {
        if (p !== places[from])
            p.e.style.transition = 'transform .22s ease-out';
    }
    for (const p of list.querySelectorAll('.panel'))
        p.style.transition = 'transform .22s ease-out, bottom .22s ease-out';
}

// Top of the dragged card if it came after `count` other places.
function topAfter(count) {
    const {places, from, slot} = drag;
    const previous = count - 1 < from ? count - 1 : count;
    const p = places[previous];
    return p.bottom - (previous > from ? slot : 0) + (p.kind === 'header' ? 8 : ROW_GAP);
}

function insertion() {
    const top = drag.places[drag.from].top + drag.dy;
    let best = 1;
    for (let c = 1; c < drag.places.length; c++) {
        if (Math.abs(topAfter(c) - top) < Math.abs(topAfter(best) - top))
            best = c;
    }
    return best;
}

function destination(count) {
    const {places, from, item} = drag;
    const p = places[count - 1 < from ? count - 1 : count];
    const sec = state.sections[p.section];
    const cards = sec.items.filter(i => i.id !== item.id).map(i => `row-${i.id}`);
    if (p.kind === 'header')
        return [p.section, sec.collapsed ? cards.length : 0];
    if (p.kind === 'empty')
        return [p.section, 0];
    return [p.section, cards.indexOf(p.id) + 1];
}

function updateDrag(dy) {
    const {places, from, slot} = drag;
    const top = places[from].top;
    drag.dy = Math.min(Math.max(dy, topAfter(1) - top), topAfter(places.length - 1) - top);
    const count = insertion();
    const [target] = destination(count), source = places[from].section;
    const shift = i => i > from && i - 1 < count ? -slot : i < from && i >= count ? slot : 0;
    places.forEach((p, i) => {
        p.e.style.transform = `translateY(${i === from ? drag.dy : shift(i)}px)`;
    });
    [...list.querySelectorAll('.section')].forEach((sec, i) => {
        sec.classList.toggle('lit', i === target && i !== source);
        const panel = sec.querySelector('.panel');
        if (panel) {
            const y = shift(places.findIndex(p => p.section === i));
            const grow = (i === target ? slot : 0) - (i === source ? slot : 0);
            panel.style.transform = `translateY(${y}px)`;
            panel.style.bottom = `${-grow}px`;
        }
    });
}

function endDrag(drop) {
    const [section, index] = destination(insertion()), item = drag.item;
    drag = null;
    if (drop)
        cube.send('drop', item.id, section, index);     // the new state comes back at once
    else
        renderList();
}

// Terminals (xterm.js), one per project, kept alive while another one is shown

const terminals = new Map();

function terminalOf(id) {
    let t = terminals.get(id);
    if (t)
        return t;
    const box = el('div', {className: 'terminal-box', hidden: true});
    $('terminals').append(box);
    const term = new Terminal({
        fontFamily: '"Cascadia Mono", Consolas, monospace', fontSize: 13, scrollback: 10000, allowProposedApi: true,
        windowsPty: {backend: 'conpty', buildNumber: 22621}, cursorBlink: false,
        theme: {background: '#000000', foreground: '#E6E6E6', cursor: '#E6E6E6', selectionBackground: '#3A5F8A'},
        linkHandler: {activate: (e, url) => cube.send('openUrl', url)},
    });
    const fit = new FitAddon.FitAddon();
    term.loadAddon(fit);
    term.loadAddon(new WebLinksAddon.WebLinksAddon((e, url) => cube.send('openUrl', url)));
    term.loadAddon(new Unicode11Addon.Unicode11Addon());
    term.unicode.activeVersion = '11';
    term.onData(text => t.replaying || cube.send('input', id, text));
    term.onResize(({cols, rows}) => cube.send('size', id, cols, rows));
    term.attachCustomKeyEventHandler(ev => terminalKey(ev, id, term));
    box.addEventListener('contextmenu', ev => {     // like Windows Terminal: copy the selection, else paste
        ev.preventDefault();
        copy(term) || cube.send('paste', id);
    });
    t = {box, term, fit, opened: false, replaying: false, timer: 0};
    terminals.set(id, t);
    return t;
}

function copy(term) {
    if (!term.hasSelection())
        return false;
    cube.send('copy', term.getSelection());
    term.clearSelection();
    return true;
}

// Returns false for the keys that must not reach Claude.
function terminalKey(ev, id, term) {
    if (isShortcut(ev))
        return false;
    const key = ev.key.toLowerCase();
    if (ev.ctrlKey && !ev.altKey && key === 'c' && (ev.shiftKey || term.hasSelection())) {
        if (ev.type === 'keydown')
            copy(term);
        ev.preventDefault();
        return false;
    }
    if (ev.ctrlKey && !ev.altKey && key === 'v') {
        if (ev.type === 'keydown')
            cube.send('paste', id);
        ev.preventDefault();
        return false;
    }
    if (ev.key === 'Enter' && ev.shiftKey && !ev.ctrlKey) {     // a new line in Claude's prompt
        if (ev.type === 'keydown')
            cube.send('input', id, '\x1b\r');
        ev.preventDefault();
        return false;
    }
    return true;
}

function showTerminal(item) {
    for (const [id, t] of terminals)
        t.box.hidden = id !== item?.objId;
    if (!item)
        return;
    const t = terminalOf(item.objId);
    t.box.hidden = false;
    if (!t.opened) {
        t.opened = true;
        t.term.open(t.box);
    }
    t.fit.fit();
    if (!item.started && !item.running)
        cube.send('termStart', item.objId, t.term.cols, t.term.rows);
}

function sendScreen(id, t) {
    if (!state?.telegram.remoteEnabled || t.timer)
        return;
    t.timer = setTimeout(() => {
        t.timer = 0;
        const b = t.term.buffer.active;
        cube.send('screen', id, Array.from({length: t.term.rows}, (_, i) => b.getLine(b.viewportY + i)?.translateToString(true) ?? ''));
    }, 120);
}

// The right side

let detailKey = '';

function renderDetail() {
    const item = items().find(isSelected);
    const key = JSON.stringify([state.selection, item, state.transcript, Math.floor(Date.now() / 60000)]);
    if (key === detailKey)
        return;
    const focusTerminal = !detailKey || JSON.parse(detailKey)[0]?.[1] !== state.selection?.[1];
    detailKey = key;
    const header = $('header'), page = $('page');
    header.replaceChildren();
    page.replaceChildren();
    document.querySelector('.closed')?.remove();
    const isProject = item?.kind === 'project';
    if (isProject || state.transcript) {
        header.style.removeProperty('--s');
        accent(header, item);
        header.append(cubeCanvas(50, item.session?.status),
            el('div', {className: 'texts'}, el('div', {className: 'name ellipsis', textContent: item.name}),
                statusLine(item, {tokens: true, fallback: item.running ? 'terminal ouvert' : 'terminal fermé'}),
                item.session?.currentTask ? el('div', {className: 'detail ellipsis', textContent: item.session.currentTask}) : null));
        if (isProject)
            header.append(el('button', {title: 'Ouvrir un terminal dans ce dossier', onclick: () => cube.send('openTerminal', item.folder)}, icons.terminal(18)));
    }
    $('terminals').style.display = isProject ? '' : 'none';
    showTerminal(isProject ? item : null);
    if (isProject) {
        if (item.started && !item.running) {
            $('terminals').append(el('div', {className: 'closed'}, el('div', {}, cubeCanvas(70, null),
                el('div', {textContent: item.error ? `Impossible d'ouvrir le terminal : ${item.error}` : 'Le terminal de ce projet est fermé.'}),
                el('button', {className: 'btn main', textContent: 'Relancer Claude (reprend la conversation)', onclick: () => cube.send('restart', item.objId)}))));
        } else if (focusTerminal) {
            terminals.get(item.objId)?.term.focus();
        }
    } else if (state.transcript) {
        page.append(el('pre', {className: 'demo', textContent: state.transcript}));
    } else if (item) {
        page.append(outside(item));
    } else {
        page.append(el('div', {className: 'center'}, cubeCanvas(130, null),
            el('div', {textContent: state.selection ? 'Cette session est fermée.' : 'Choisis une session dans la liste, ou ouvre un dossier pour y lancer Claude.'}),
            el('button', {className: 'btn', textContent: 'Nouvelle session…', onclick: () => cube.send('newProject')})));
    }
    redrawCubes();
}

function outside(item) {
    const s = item.session;
    return accent(el('div', {className: 'center'}, cubeCanvas(130, s.status),
        el('div', {className: 'big', textContent: item.name}), statusLine(item, {tokens: true}),
        s.currentTask ? el('div', {textContent: s.currentTask}) : null,
        el('div', {textContent: 'Cette session tourne dans un terminal.', style: {marginTop: '14px'}}),
        el('div', {className: 'buttons'},
            el('button', {className: 'btn', textContent: 'Afficher le terminal', disabled: s.pid === null, onclick: () => cube.send('showTerminal', s.id)}),
            el('button', {className: 'btn main', textContent: 'Ramener dans le Hub', disabled: !item.canBring, onclick: () => cube.send('bring', s.id)})),
        el('div', {className: 'caption', textContent: item.canBring
            ? 'Claude sera fermé dans le terminal, puis la conversation reprendra ici.'
            : 'Possible quand Claude a fini de répondre (statut « terminé »).'})), item);
}

// Toolbar

function renderToolbar() {
    const on = state.widgetVisible;
    $('widget').className = on ? '' : 'off';
    $('widget').title = `${on ? "Le widget est affiché : clic pour le masquer" : "Le widget est masqué : clic pour l'afficher"} (Ctrl+Alt+W)`;
    $('widget').replaceChildren(icons.stack(18, on), 'Widget');
    const waves = !state.soundsOn || state.volume <= 0 ? 0 : 1 + [0.34, 0.67].filter(t => state.volume >= t).length;
    $('volume').replaceChildren(icons.speaker(18, waves));
    $('percent').textContent = `${Math.round(state.volume * 100)} %`;
    if (!$('slider').matches(':active'))
        $('slider').value = state.volume;
    $('sounds').checked = state.soundsOn;
}

$('new').append(icons.plus(16));
$('settings').append(icons.gear(18));
$('add-theme').prepend(icons.plus(11));
$('new').onclick = () => cube.send('newProject');
$('settings').onclick = () => cube.send('settings');
$('widget').onclick = () => cube.send('toggleWidget');
$('add-theme').onclick = () => startEdit('new', null);
$('volume').onclick = ev => {
    ev.stopPropagation();
    $('volume-popover').hidden = !$('volume-popover').hidden;
};
$('volume-popover').addEventListener('pointerdown', ev => ev.stopPropagation());
addEventListener('pointerdown', ev => ev.target.closest('#volume') || ($('volume-popover').hidden = true));
$('slider').oninput = ev => cube.send('volume', +ev.target.value, false);
$('slider').onchange = ev => cube.send('volume', +ev.target.value, true);
$('sounds').onchange = ev => cube.send('sounds', ev.target.checked);
$('scroll').addEventListener('contextmenu', ev => menu(ev, 'listMenu'));
$('splitter').addEventListener('pointerdown', ev => {
    const move = e => ($('sidebar').style.width = `${Math.min(Math.max(e.clientX, 220), innerWidth / 2)}px`);
    ev.target.setPointerCapture(ev.pointerId);
    ev.target.addEventListener('pointermove', move);
    ev.target.addEventListener('pointerup', () => ev.target.removeEventListener('pointermove', move), {once: true});
});

// Keyboard

const SHORTCUTS = {n: ['newProject'], w: ['closeSelected'], pagedown: ['step', 1], pageup: ['step', -1], q: ['quit']};

function shortcutOf(ev) {
    if (!ev.ctrlKey || ev.altKey)
        return null;
    return ev.shiftKey ? SHORTCUTS[ev.key.toLowerCase()] : ev.key === ',' ? ['settings'] : null;
}

const isShortcut = ev => !!shortcutOf(ev);

addEventListener('keydown', ev => {
    const s = shortcutOf(ev);
    if (s) {
        ev.preventDefault();
        cube.send(...s);
    } else if (ev.key === 'F5' || (ev.ctrlKey && ev.key.toLowerCase() === 'r' && !ev.target.closest('.xterm'))) {
        ev.preventDefault();
    }
}, true);

new ResizeObserver(() => {
    for (const t of terminals.values()) {
        if (t.opened && !t.box.hidden && t.box.clientWidth)
            t.fit.fit();
    }
}).observe($('terminals'));

// Messages of the app

function render() {
    renderList();
    renderDetail();
    renderToolbar();
}

cube.on('state', value => {
    state = value;
    for (const [id, t] of terminals) {
        if (!state.projects.includes(id)) {
            t.term.dispose();
            t.box.remove();
            terminals.delete(id);
        }
    }
    render();
});
cube.on('output', ([id, text]) => {
    const t = terminalOf(id);
    t.term.write(text, () => sendScreen(id, t));
});
// After a reload: what the terminal was showing. It must not answer again the questions in it.
cube.on('replay', ([id, text]) => {
    const t = terminalOf(id);
    t.replaying = true;
    t.term.write(text, () => (t.replaying = false));
});
cube.on('reset', id => {
    const t = terminalOf(id);
    t.term.reset();
    cube.send('termStart', id, t.term.cols, t.term.rows);
});
cube.on('paste', ([id, text]) => terminals.get(id)?.term.paste(text));
cube.on('editTheme', ([kind, value]) => startEdit(kind, value));
cube.on('focus', () => state?.selection && terminals.get(state.selection[1])?.term.focus());

redrawCubes = animateCubes(await Frames.load('card'));
await document.fonts.load('13px "Cascadia Mono"').catch(() => {});
setInterval(() => state && !document.hidden && render(), 20000);     // the durations
cube.ready();
