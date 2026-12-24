// Draws the pages described by cubehub/panel.py.
import {cube, el} from './bridge.js';

const act = (n, value = null) => cube.send('act', n, value);
let content = null, waiting = null, page = null;

function control(c) {
    const disabled = c.enabled === false;
    switch (c.type) {
    case 'switch':
        return el('input', {type: 'checkbox', className: 'switch', checked: c.value, disabled, onchange: e => act(c.action, e.target.checked)});
    case 'button':
        return el('button', {className: `btn ${c.style}`, textContent: c.text, title: c.tooltip ?? '', disabled, onclick: () => act(c.action)});
    case 'link':
        return el('button', {className: 'btn', textContent: c.text, onclick: () => cube.send('openUrl', c.url)});
    case 'select':
        return el('select', {onchange: e => act(c.action, e.target.selectedIndex)},
            ...c.options.map((text, i) => el('option', {textContent: text, selected: i === c.value})));
    case 'slider': {
        const percent = v => `${Math.round(v * 100)} %`;
        const out = el('output', {textContent: percent(c.value)});
        const range = el('input', {type: 'range', min: 0, max: 1, step: 0.01, value: c.value,
            oninput: e => (out.textContent = percent(+e.target.value)), onchange: e => act(c.action, +e.target.value)});
        return el('span', {className: 'slider'}, range, out,
            c.preview === null ? null : el('button', {className: 'btn icon', textContent: '▶', title: 'Écouter', onclick: () => act(c.preview, +range.value)}));
    }
    case 'entry': {
        const input = el('input', {type: c.password ? 'password' : 'text', placeholder: c.placeholder, value: c.value, spellcheck: false, autocomplete: 'off'});
        input.dataset.key = c.key;
        const good = () => c.digits ? input.value.replace(/\D/g, '').length === c.digits : !!input.value.trim();
        const save = () => {
            if (!good())
                return;
            const value = input.value;
            if (!c.live)
                input.value = '';       // a token or a code does not stay on screen
            delete input.dataset.typed;
            act(c.action, value);
        };
        const button = c.live ? null : el('button', {className: 'btn', textContent: c.submit, disabled: true, onclick: save});
        input.addEventListener('input', () => {
            input.dataset.typed = '1';
            if (button)
                button.disabled = !good();
        });
        input.addEventListener('keydown', e => e.key === 'Enter' && (c.live ? input.blur() : save()));
        if (c.live)
            input.addEventListener('change', save);
        return el('span', {className: `entry${c.digits ? ' digits' : ''}`}, input, button);
    }
    case 'spinner':
        return el('span', {className: 'spinner'});
    }
    return null;
}

function qr(rows) {
    const n = rows.length;
    const path = rows.flatMap((r, y) => [...r].map((on, x) => on === '1' ? `M${x} ${y}h1v1h-1z` : '')).join('');
    const t = document.createElement('template');
    t.innerHTML = `<div class="qr"><svg width="180" height="180" viewBox="0 0 ${n} ${n}" shape-rendering="crispEdges"><path d="${path}"/></svg></div>`;
    return t.content.firstChild;
}

function rowOf(r) {
    if (r.qr)
        return el('div', {className: 'row'}, qr(r.qr));
    if (r.preview)
        return el('details', {}, el('summary', {textContent: r.title}), el('pre', {className: 'mono', textContent: r.preview}));
    const e = el('div', {className: `row ${r.kind ?? ''}${r.bold ? ' bold' : ''}`});
    if (r.lead)
        e.append(el('span', {className: 'lead', textContent: r.lead}));
    if (r.color)
        e.append(el('span', {className: 'dot', style: {background: r.color}}));
    const label = el('div', {className: 'label'});
    if (r.title)
        label.append(el('div', {className: 'main', textContent: (r.kind === 'ok' ? '✓ ' : r.kind === 'bad' ? '⚠ ' : '') + r.title}));
    if (r.detail)
        label.append(el('div', {className: `sub${r.mono ? ' mono' : ''}`, textContent: r.detail}));
    e.append(label, ...(r.controls ?? []).map(control).filter(Boolean));
    return e;
}

function render() {
    const typed = new Map([...document.querySelectorAll('input[data-typed]')].map(i => [i.dataset.key, i.value]));
    const focused = document.activeElement?.dataset?.key;
    const main = document.querySelector('main'), aside = document.querySelector('aside');
    const scroll = page === content.page ? main.scrollTop : 0;
    aside.hidden = !content.pages;
    aside.replaceChildren(...(content.pages ?? []).flatMap(p => [
        p.header ? el('h4', {textContent: p.header}) : null,
        el('button', {className: p.id === content.page ? 'selected' : '', onclick: () => act(p.action)},
            el('i', {style: {background: p.color}}), p.title)]).filter(Boolean));
    const out = [];
    if (content.intro)
        out.push(el('div', {className: 'intro'}, el('img', {src: 'icon.png'}), el('div', {}, el('h2', {textContent: content.intro.title}), el('div', {className: 'sub', textContent: content.intro.text}))));
    for (const g of content.groups) {
        if (g.title)
            out.push(el('h3', {textContent: g.title}));
        out.push(el('div', {className: 'group'}, ...g.rows.map(rowOf)));
        if (g.footer || g.footerControls.length)
            out.push(el('div', {className: 'footer'}, el('span', {textContent: g.footer ?? ''}), ...g.footerControls.map(control)));
    }
    if (content.buttons)
        out.push(el('div', {className: 'buttons'}, ...content.buttons.map(control)));
    main.replaceChildren(...out);
    for (const input of document.querySelectorAll('input[data-key]')) {
        const {key} = input.dataset;
        if (page === content.page && typed.has(key)) {
            input.value = typed.get(key);
            input.dispatchEvent(new Event('input'));
        }
        if (key === focused)
            input.focus();
    }
    main.scrollTop = scroll;
    page = content.page;
}

// Not while a slider is held: it would drop out of the hand.
let held = false;
addEventListener('pointerdown', e => (held = e.target.type === 'range'));
addEventListener('pointerup', () => setTimeout(() => {
    held = false;
    if (waiting) {
        content = waiting;
        waiting = null;
        render();
    }
}));

cube.on('content', value => {
    if (held) {
        waiting = value;
        return;
    }
    content = value;
    render();
});
cube.ready();
