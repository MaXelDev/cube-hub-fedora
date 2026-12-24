// The widget's page: draws the cards and the cube, and turns the mouse into actions (port of the
// Fedora extension's mouse code). The window itself is moved by cubehub/widget.py.
import {CubeAnimator} from './animator.js';
import {cube as app} from './bridge.js';
import {Context} from './canvas.js';
import {Window as W} from './constants.js';
import {Frames} from './frames.js';
import {Widget, canvasSize} from './widget.js';

const canvas = document.getElementById('canvas');
const cr = new Context(canvas);
let state = null, mouse = null, ready = false;
let frame = 0, timer = 0;
const GLOW_MS = 1000 / 20;

// Each image shown is costly (the window is transparent), so changes wait for the next one planned.
function repaint() {
    if (!frame && !timer && ready)
        frame = requestAnimationFrame(paint);
}

function paint() {
    frame = 0;
    widget.paint(cr);
    if (!widget.isAnimating())
        return;
    // The running light and the breath alone are smooth enough at 20 images per second, and much
    // lighter for the battery.
    if (widget.isOnlyGlowing())
        timer = setTimeout(() => {
            timer = 0;
            repaint();
        }, GLOW_MS - 8);
    else
        repaint();
}

const frames = await Frames.load('card', repaint);
const cube = new CubeAnimator('sleeping', {
    onChange: repaint,
    playSound: name => app.send('sound', name),
    mouseOffset: () => {
        if (!mouse)
            return null;
        const [cx, cy] = widget.cubeCenter();
        return {dx: mouse[0] - cx, dy: mouse[1] - cy};
    },
});
const widget = new Widget(frames, cube);
ready = true;

let area = '', follows = null;
app.on('state', next => {
    const first = !state;
    state = next;
    const w = state.widget;
    widget.telegram = state.telegram;
    widget.scale = w.widgetScale;
    widget.setCollapsed(w.widgetCollapsed, !first);
    widget.setState(state);
    cube.mood = state.mood;
    const [width, height] = canvasSize(widget.scale), k = devicePixelRatio;
    if (canvas.width !== Math.round(width * k) || canvas.height !== Math.round(height * k)) {
        Object.assign(canvas, {width: Math.round(width * k), height: Math.round(height * k)});
        canvas.style.width = `${width}px`;
        canvas.style.height = `${height}px`;
    }
    const cards = widget.cardsArea();
    if (area !== String(cards)) {
        area = String(cards);
        app.send('area', ...cards);
    }
    const follow = state.mood === 'celebrating' || state.mood === 'done';
    if (follow !== follows) {
        follows = follow;
        app.send('followMouse', follow);
    }
    repaint();
});
app.on('cue', name => cube.cue(name));
app.on('mouse', position => {
    mouse = position;
});
setInterval(repaint, 20000);        // the durations

// Mouse

let press = null, click = null;

canvas.addEventListener('pointerdown', ev => {
    if (ev.button === 0)
        press = {x: ev.clientX, y: ev.clientY, sx: ev.screenX, sy: ev.screenY};
});
canvas.addEventListener('pointermove', ev => {
    widget.hover = {x: ev.clientX, y: ev.clientY};
    if (press && !(ev.buttons & 1))
        press = null;
    if (press && Math.hypot(ev.screenX - press.sx, ev.screenY - press.sy) > W.dragThreshold) {
        app.send('dragStart', press.x, press.y);
        press = null;
    }
    repaint();
});
canvas.addEventListener('pointerleave', () => {
    widget.hover = null;
    repaint();
});
canvas.addEventListener('pointerup', ev => {
    if (ev.button !== 0 || !press)
        return;
    press = null;
    const hit = widget.hitTest(ev.clientX, ev.clientY);
    if (hit?.kind === 'bell')
        app.send('toggleTelegram', hit.folder);
    else if (hit?.kind === 'reply')
        app.send('toggleRemote', hit.folder);
    else if (hit)
        registerClick(ev.clientX, ev.clientY);
});
canvas.addEventListener('contextmenu', ev => {
    ev.preventDefault();
    const back = widget.backCardAt(ev.clientX, ev.clientY);
    app.send('menu', back?.id ?? (widget.collapsed ? null : state?.sessions[0]?.id ?? null));
});

// Tells single and double clicks apart with a short delay: a single click acts as soon as no
// second click can follow.
function registerClick(x, y) {
    const back = widget.backCardAt(x, y);
    if (click && Math.hypot(x - click.x, y - click.y) < 6) {
        // Double click: opens the card's session in the Cube Hub (a card below comes first).
        clearTimeout(click.timer);
        click = null;
        if (back)
            app.send('activate', back.id);
        app.send('openSession', (back ?? state?.sessions[0])?.id ?? '');
        return;
    }
    clearTimeout(click?.timer);
    const timer = setTimeout(() => {
        click = null;
        // One click: the front card (or the folded cube) folds or unfolds; a card below comes forward.
        if (back)
            app.send('activate', back.id);
        else
            app.send('toggleCollapsed');
    }, W.doubleClickWindow * 1000);
    click = {x, y, timer};
}

app.ready();
