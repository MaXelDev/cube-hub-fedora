// The small cubes of the pages (port of HubCube.swift): blue looking around (working), orange
// jumping (waiting), green (done), asleep and breathing (no session). One timer draws them all,
// only while the window can be seen.
import {Cube as C} from './constants.js';

const FPS = 20, GLOW = 0.32, JUMP = 0.14, ASLEEP = 0.55;
const COLOR = {working: '110,180,245', waiting: '229,103,26', done: '63,191,110'};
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

export function cube(size, mood, phase = 0) {
    const margin = Math.ceil(size * 0.16);
    const c = document.createElement('canvas');
    const w = Math.ceil(size + 2 * margin);
    c.className = 'cube';
    c.style.cssText = `width:${w}px;height:${w}px;margin:-${margin}px`;
    Object.assign(c, {width: w * devicePixelRatio, height: w * devicePixelRatio, cubeSize: size, mood, phase, margin});
    return c;
}

export function phaseOf(name) {
    let h = 0;
    for (const ch of name)
        h = (h * 31 + ch.charCodeAt(0)) % 1000;
    return h / 100;
}

function draw(c, frames) {
    const g = c.getContext('2d'), size = c.cubeSize, k = devicePixelRatio, w = c.width / k;
    const t = Date.now() / 1000 + c.phase;
    const color = COLOR[c.mood];
    const [tint, folder, n] = c.mood === 'working' ? ['blue', 'Travail', workingFrame(t * 1000)]
        : c.mood === 'waiting' ? ['orange', 'Travail', 1] : c.mood === 'done' ? ['green', 'Travail', 1] : ['blue', 'Sommeil', 10];
    const img = frames.get(tint, folder, n);
    if (!img)
        return;
    let lift = 0, breath = 1;
    if (c.mood === 'waiting') {
        const u = t % C.reminderJumpInterval;
        if (u < C.jumpDuration)
            lift = size * JUMP * Math.sin(Math.PI * u / C.jumpDuration);
    } else if (!color) {
        breath = 1 + C.breathAmplitude * (1 - Math.cos(t / C.breathPeriod * 2 * Math.PI)) / 2;
    }
    const pose = `${tint}${n}${lift.toFixed(1)}${breath.toFixed(3)}`;
    if (pose === c.pose)
        return;
    c.pose = pose;
    g.setTransform(k, 0, 0, k, 0, 0);
    g.clearRect(0, 0, w, w);
    if (color) {
        const glow = g.createRadialGradient(w / 2, w / 2, 0, w / 2, w / 2, w / 2);
        glow.addColorStop(0, `rgba(${color},${GLOW})`);
        glow.addColorStop(0.6, `rgba(${color},${GLOW * 0.6})`);
        glow.addColorStop(1, `rgba(${color},0)`);
        g.fillStyle = glow;
        g.fillRect(0, 0, w, w);
    }
    g.globalAlpha = color ? 1 : ASLEEP;
    g.imageSmoothingQuality = 'high';
    const h = size * breath, iw = h * img.naturalWidth / img.naturalHeight;
    g.drawImage(img, (w - iw) / 2, c.margin + size - h - lift, iw, h);
    g.globalAlpha = 1;
}

export function animateCubes(frames) {
    const tick = () => {
        if (!document.hidden) {
            for (const c of document.querySelectorAll('canvas.cube'))
                draw(c, frames);
        }
    };
    frames.onLoad = tick;
    document.addEventListener('visibilitychange', tick);
    setInterval(tick, 1000 / FPS);
    return tick;
}
