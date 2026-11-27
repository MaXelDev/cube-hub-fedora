// The widget: a stack of cards (front card = active project, up to 2 cards below), the halo
// around the front card and the cube (port of CardStackView, SessionCardView, HaloView,
// RunningLightView, CubeView, StackGeometry). Everything is drawn with cairo in one area,
// by `paint(cr)`: no St here, so the same code runs in the Shell and in the test harness.

import Cairo from 'cairo';
import GLib from 'gi://GLib';
import Pango from 'gi://Pango';
import PangoCairo from 'gi://PangoCairo';

import {Fade, Spring, easeIn, easeInOutCubic, easeOut, now} from './anim.js';
import {BackCard as Back, Colors, Cube, FrontCard as Front, Halo as H, LONG_LABEL, SHORT_LABEL,
    STATUS_COLOR, Telegram as T, Window as W} from './constants.js';

const FONT = 'Adwaita Sans';

// Positions of the cards, at 100 % scale, from the top-left corner of the front card.
export function cardRect(role, collapsed) {
    if (collapsed)
        return [0, 0, Front.collapsedSide, Front.collapsedSide];
    if (role === 'front')
        return [0, 0, Front.width, Front.height];
    const height = Back.visibleHeight + Back.hiddenHeight;
    const bottom = Front.height + Back.visibleHeight * (role + 1);
    return [0, bottom - height, Front.width, height];
}

export function stackSize(backCount, collapsed) {
    if (collapsed)
        return [Front.collapsedSide, Front.collapsedSide];
    return [Front.width, Front.height + Back.visibleHeight * backCount];
}

// Size of the whole drawing (largest stack + halo margin), at a scale.
export function canvasSize(scale) {
    const [w, h] = stackSize(Back.maxCount, false);
    return [Math.ceil((w + 2 * W.haloMargin) * scale), Math.ceil((h + 2 * W.haloMargin) * scale)];
}

function rgba(cr, [r, g, b], a = 1) {
    cr.setSourceRGBA(r / 255, g / 255, b / 255, a);
}

function roundedRect(cr, x, y, w, h, r) {
    r = Math.max(0, Math.min(r, w / 2, h / 2));
    cr.newSubPath();
    cr.arc(x + w - r, y + r, r, -Math.PI / 2, 0);
    cr.arc(x + w - r, y + h - r, r, 0, Math.PI / 2);
    cr.arc(x + r, y + h - r, r, Math.PI / 2, Math.PI);
    cr.arc(x + r, y + r, r, Math.PI, 1.5 * Math.PI);
    cr.closePath();
}

// The card's outline as a function u ∈ [0, 1) → point, starting at the middle of the top
// edge and going clockwise (like HaloView.outline).
function outline(x, y, w, h, r) {
    r = Math.max(0, Math.min(r, h / 2, w / 2));
    const straightH = w - 2 * r, straightV = h - 2 * r, arc = Math.PI * r / 2;
    const segs = [
        ['line', x + w / 2, y, x + w - r, y, straightH / 2],
        ['arc', x + w - r, y + r, -Math.PI / 2, arc],
        ['line', x + w, y + r, x + w, y + h - r, straightV],
        ['arc', x + w - r, y + h - r, 0, arc],
        ['line', x + w - r, y + h, x + r, y + h, straightH],
        ['arc', x + r, y + h - r, Math.PI / 2, arc],
        ['line', x, y + h - r, x, y + r, straightV],
        ['arc', x + r, y + r, Math.PI, arc],
        ['line', x + r, y, x + w / 2, y, straightH / 2],
    ];
    const total = segs.reduce((s, g) => s + (g[0] === 'line' ? g[5] : g[4]), 0);
    const point = u => {
        let d = (((u % 1) + 1) % 1) * total;
        for (const g of segs) {
            const len = g[0] === 'line' ? g[5] : g[4];
            if (d <= len || g === segs[segs.length - 1]) {
                const f = len > 0 ? Math.min(1, d / len) : 0;
                if (g[0] === 'line')
                    return [g[1] + (g[3] - g[1]) * f, g[2] + (g[4] - g[2]) * f];
                const a = g[3] + f * Math.PI / 2;
                return [g[1] + r * Math.cos(a), g[2] + r * Math.sin(a)];
            }
            d -= len;
        }
        return [x + w / 2, y];
    };
    return {point, total};
}

// Strokes the part [u0, u1] of an outline (u0 may be negative: wraps around).
function strokePart(cr, ol, u0, u1) {
    const n = Math.max(2, Math.ceil((u1 - u0) * ol.total / 3));
    for (let i = 0; i <= n; i++) {
        const [px, py] = ol.point(u0 + (u1 - u0) * i / n);
        if (i === 0)
            cr.moveTo(px, py);
        else
            cr.lineTo(px, py);
    }
    cr.stroke();
}

function strokeWhole(cr, ol) {
    strokePart(cr, ol, 0, 1);
}

// A soft glow: the same stroke several times, wider and fainter (cairo has no blur).
function glow(cr, width, blur, alpha, strokeFn) {
    const passes = 5;
    for (let i = passes; i >= 1; i--) {
        cr.setLineWidth(width + 2 * blur * i / passes);
        strokeFn(alpha * 0.32 * (1 - (i - 1) / passes));
    }
}

// Jump of the cube: lift (0 → 1 → 0) and squash (see CubeView's keyframes).
function jumpPose(t) {
    const d = Cube.jumpDuration, sq = Cube.landingSquash;
    if (t < 0 || t >= d)
        return {lift: 0, sx: 1, sy: 1};
    const p = t / d;
    let lift;
    if (p < 0.40)
        lift = easeOut(p / 0.40);
    else if (p < 0.75)
        lift = 1 - easeIn((p - 0.40) / 0.35);
    else
        lift = 0;
    const track = (a, b, c) => {
        if (p < 0.15)
            return 1 + (a - 1) * easeOut(p / 0.15);
        if (p < 0.75)
            return a + (1 - a) * ((p - 0.15) / 0.60);
        if (p < 0.85)
            return 1 + (b - 1) * easeOut((p - 0.75) / 0.10);
        return b + (1 - b) * easeInOutCubic((p - 0.85) / 0.15);
    };
    return {lift, sy: track(1 + sq * 0.3, 1 - sq), sx: track(1 - sq * 0.2, 1 + sq * 0.7)};
}

// The cube's small "pop" when the entrance ring hits the card.
function popScale(t) {
    const hold = H.entranceDuration, up = H.entranceCubePopDuration * 0.3, down = H.entranceCubePopDuration * 0.7;
    if (t < hold || t > hold + up + down + 0.3)
        return 1;
    if (t < hold + up)
        return 1 + H.entranceCubePop * easeOut((t - hold) / up);
    const p = Math.min(1, (t - hold - up) / down);
    return 1 + H.entranceCubePop * (1 - easeInOutCubic(p)) * (1 + 0.15 * Math.sin(p * Math.PI) * 0);
}

// A card below bouncing down and back, with a small rebound.
function cardJumpDepth(t) {
    const d = Back.jumpDuration;
    if (t < 0 || t > d + 0.3)
        return 0;
    if (t < d * 0.3)
        return easeOut(t / (d * 0.3));
    const p = (t - d * 0.3) / (d * 0.7);
    return Math.exp(-4.5 * p) * Math.cos(p * Math.PI * 1.6);
}

function dotScale(t) {
    const d = Back.jumpDuration;
    if (t < 0 || t > d)
        return 1;
    if (t < d * 0.3)
        return 1 + (Back.jumpDotScale - 1) * easeOut(t / (d * 0.3));
    return Back.jumpDotScale + (1 - Back.jumpDotScale) * easeInOutCubic((t - d * 0.3) / (d * 0.7));
}

// Small vector icons drawn in a size × size box: the bell (on / crossed out) and the
// "reply from Telegram" arrow (filled / outline), like the SF Symbols of the original.
function drawBell(cr, x, y, size, on) {
    const s = size;
    cr.save();
    cr.translate(x, y);
    cr.newPath();
    cr.moveTo(s * 0.5, s * 0.08);
    cr.curveTo(s * 0.27, s * 0.08, s * 0.2, s * 0.3, s * 0.2, s * 0.5);
    cr.lineTo(s * 0.2, s * 0.66);
    cr.lineTo(s * 0.1, s * 0.78);
    cr.lineTo(s * 0.9, s * 0.78);
    cr.lineTo(s * 0.8, s * 0.66);
    cr.lineTo(s * 0.8, s * 0.5);
    cr.curveTo(s * 0.8, s * 0.3, s * 0.73, s * 0.08, s * 0.5, s * 0.08);
    cr.closePath();
    if (on) {
        cr.fill();
    } else {
        cr.setLineWidth(Math.max(1, s * 0.09));
        cr.stroke();
    }
    cr.arc(s * 0.5, s * 0.87, s * 0.1, 0, Math.PI);
    cr.fill();
    if (!on) {
        cr.setLineWidth(Math.max(1, s * 0.09));
        cr.moveTo(s * 0.1, s * 0.05);
        cr.lineTo(s * 0.92, s * 0.95);
        cr.stroke();
    }
    cr.restore();
}

function drawReply(cr, x, y, size, on) {
    const s = size;
    cr.save();
    cr.translate(x, y);
    cr.newPath();
    cr.moveTo(s * 0.42, s * 0.18);
    cr.lineTo(s * 0.06, s * 0.48);
    cr.lineTo(s * 0.42, s * 0.78);
    cr.lineTo(s * 0.42, s * 0.6);
    cr.curveTo(s * 0.7, s * 0.6, s * 0.86, s * 0.7, s * 0.95, s * 0.88);
    cr.curveTo(s * 0.92, s * 0.55, s * 0.72, s * 0.37, s * 0.42, s * 0.36);
    cr.closePath();
    if (on) {
        cr.fill();
    } else {
        cr.setLineWidth(Math.max(1, s * 0.08));
        cr.stroke();
    }
    cr.restore();
}

export class Widget {
    // frames: {get(size, tint, folder, number) → Cairo.ImageSurface|null, eyeless(tint), eye(), aspect}
    constructor(frames, animator) {
        this.frames = frames;
        this.cube = animator;
        this.scale = 1;
        this.collapsed = false;
        this.sessions = [];
        this.celebration = null;
        this.telegram = {enabled: false, remoteEnabled: false, projects: {}, onForNew: false, remoteProjects: []};
        this.hover = null;          // {x, y} of the mouse over the widget, or null
        this._cards = new Map();    // id → {rect: [Spring×4], opacity: Spring, front: Fade, back: Fade, role}
        this._jumps = new Map();    // id → {count, start}
        this._collapse = new Spring(0);
        this._halo = {none: new Fade(true), working: new Fade(false), waiting: new Fade(false), completed: new Fade(false)};
        this._haloMode = 'none';
        this._hits = [];
        this._completedTask = null;
    }

    // State from the app

    setState(state) {
        const t = now();
        const oldIds = new Set(this.sessions.map(s => s.id));
        this.sessions = state.sessions;
        this.celebration = state.celebration;
        for (const [id, count] of Object.entries(state.cardJumps ?? {})) {
            const j = this._jumps.get(id);
            if (!j)
                this._jumps.set(id, {count, start: -10});
            else if (j.count !== count)
                this._jumps.set(id, {count, start: t});
        }
        const items = this._items();
        items.forEach((item, index) => {
            const role = index === 0 ? 'front' : index - 1;
            let card = this._cards.get(item.id);
            const [x, y, w, h] = cardRect(role, this.collapsed);
            if (!card) {
                card = {
                    rect: [new Spring(x), new Spring(y), new Spring(w), new Spring(h)],
                    opacity: new Spring(role !== 'front' && this.collapsed ? 0 : 1),
                    front: new Fade(role === 'front' && !this.collapsed),
                    back: new Fade(role !== 'front'),
                    role,
                    appear: new Fade(!oldIds.size || oldIds.has(item.id)),
                };
                card.appear.setVisible(true, Back.swapAnimationDuration, {t});
                this._cards.set(item.id, card);
            }
            card.role = role;
        });
        for (const id of [...this._cards.keys()]) {
            if (!items.some(i => i.id === id))
                this._cards.delete(id);
        }
        this._layout(Back.swapAnimationDuration, 0);
    }

    setCollapsed(collapsed, animated = true) {
        if (collapsed === this.collapsed)
            return;
        this.collapsed = collapsed;
        if (animated) {
            this._collapse.animate(collapsed ? 1 : 0, Front.collapseAnimationDuration, 0.08);
            this._layout(Front.collapseAnimationDuration, 0.08);
        } else {
            this._collapse.set(collapsed ? 1 : 0);
            this._layout(0, 0);
        }
    }

    _items() {
        if (!this.sessions.length)
            return [{id: 'no-session', session: null}];
        return this.sessions.slice(0, 1 + Back.maxCount).map(s => ({id: s.id, session: s}));
    }

    _layout(duration, bounce) {
        const t = now();
        for (const card of this._cards.values()) {
            const target = cardRect(card.role, this.collapsed);
            card.rect.forEach((sp, i) => duration ? sp.animate(target[i], duration, bounce, t) : sp.set(target[i]));
            const opacity = card.role !== 'front' && this.collapsed ? 0 : 1;
            if (duration)
                card.opacity.animate(opacity, duration, bounce, t);
            else
                card.opacity.set(opacity);
            const frontVisible = card.role === 'front' && !this.collapsed;
            card.front.setVisible(frontVisible, frontVisible ? Back.contentFadeInDuration : Back.contentFadeOutDuration,
                {delay: frontVisible ? Back.contentFadeInDelay : 0, curve: frontVisible ? easeOut : easeIn, t});
            const backVisible = card.role !== 'front';
            card.back.setVisible(backVisible, backVisible ? Back.contentFadeInDuration : Back.contentFadeOutDuration,
                {delay: backVisible ? Back.contentFadeInDelay : 0, curve: backVisible ? easeOut : easeIn, t});
        }
    }

    get backCount() {
        return Math.min(Back.maxCount, Math.max(0, this.sessions.length - 1));
    }

    // The cards' area, in widget px (the rest of the canvas lets clicks through).
    cardsArea() {
        const s = this.scale, m = W.haloMargin * s;
        const [w, h] = stackSize(this.backCount, this.collapsed);
        return [m, m, w * s, h * s];
    }

    // Center of the cube in widget px (for the eyes following the mouse).
    cubeCenter() {
        const s = this.scale;
        const c = this._collapse.value();
        const leading = Front.cubeLeadingPadding + ((Front.collapsedSide - Front.cubeHeight) / 2 - Front.cubeLeadingPadding) * c;
        return [(W.haloMargin + leading + Front.cubeHeight * this.frames.aspect / 2) * s,
            (W.haloMargin + Front.height / 2) * s];
    }

    // Whether something still moves (the area must be redrawn at the next frame).
    isAnimating() {
        const t = now();
        if (this._collapse.isMoving(t))
            return true;
        for (const card of this._cards.values()) {
            if (card.rect.some(r => r.isMoving(t)) || card.opacity.isMoving(t) || card.front.isMoving(t) ||
                card.back.isMoving(t) || card.appear.isMoving(t))
                return true;
        }
        for (const j of this._jumps.values()) {
            if (t - j.start < Back.jumpDuration + 0.3)
                return true;
        }
        for (const f of Object.values(this._halo)) {
            if (f.isMoving(t))
                return true;
        }
        const c = this.cube;
        if (c.shownMood === 'working' || c.breath.kind !== 'none' || c.isTintFading)
            return true;
        if (t - c.jump.start < Cube.jumpDuration || (c.workStartedAt && t - c.workStartedAt < 1.6))
            return true;
        return false;
    }

    // Hit test, in widget px: {kind: 'bell'|'reply', folder} | {kind: 'back', session} |
    // {kind: 'front', session} | null (outside the cards).
    hitTest(x, y) {
        for (const hit of this._hits) {
            const [hx, hy, hw, hh] = hit.rect;
            if (x >= hx && x < hx + hw && y >= hy && y < hy + hh)
                return hit;
        }
        const [ax, ay, aw, ah] = this.cardsArea();
        if (x < ax || x >= ax + aw || y < ay || y >= ay + ah)
            return null;
        const back = this.backCardAt(x, y);
        if (back)
            return {kind: 'back', session: back};
        return {kind: 'front', session: this.sessions[0] ?? null};
    }

    // The card below under a point (null for the front card, or when folded).
    backCardAt(x, y) {
        if (this.collapsed)
            return null;
        const yy = (y - W.haloMargin * this.scale) / this.scale;
        if (yy < Front.height)
            return null;
        const index = Math.floor((yy - Front.height) / Back.visibleHeight);
        const others = this.sessions.slice(1, 1 + Back.maxCount);
        return others[index] ?? null;
    }

    isTelegramOn(folder) {
        return this.telegram.projects?.[folder] ?? this.telegram.onForNew;
    }

    isRemoteAllowed(folder) {
        return (this.telegram.remoteProjects ?? []).includes(folder);
    }

    // Painting

    paint(cr) {
        const t = now();
        const s = this.scale;
        this._hits = [];
        cr.setOperator(Cairo.Operator.CLEAR);
        cr.paint();
        cr.setOperator(Cairo.Operator.OVER);
        cr.save();
        cr.translate(W.haloMargin * s, W.haloMargin * s);

        const mode = {sleeping: 'none', working: 'working', waiting: 'waiting', celebrating: 'completed', done: 'completed'}[this.cube.shownMood];
        if (mode !== this._haloMode) {
            for (const [m, f] of Object.entries(this._halo))
                f.setVisible(m === mode, H.fadeDuration, {t});
            this._haloMode = mode;
        }

        const items = this._items();
        const front = this._cards.get(items[0].id);
        const fr = front ? front.rect.map(r => r.value(t) * s) : [0, 0, Front.width * s, Front.height * s];

        // 1. Glow, behind all the cards.
        this._paintHalo(cr, fr, 'glow', t);

        // 2. The cards below, bottom one first, then (3) the entrance ring, then the front card.
        const ordered = items.map((item, i) => ({item, card: this._cards.get(item.id), index: i}))
            .filter(e => e.card);
        for (const e of ordered.slice(1).reverse())
            this._paintCard(cr, e.item, e.card, t);
        this._paintHalo(cr, fr, 'ring', t);
        if (ordered[0])
            this._paintCard(cr, ordered[0].item, ordered[0].card, t);

        // 4. The bright line on the front card's outline, then the cube on top.
        this._paintHalo(cr, fr, 'line', t);
        this._paintCube(cr, t);
        cr.restore();
    }

    _paintCard(cr, item, card, t) {
        const s = this.scale;
        let [x, y, w, h] = card.rect.map(r => r.value(t) * s);
        const opacity = card.opacity.value(t) * card.appear.value(t);
        if (opacity <= 0.001)
            return;
        const jump = this._jumps.get(item.id);
        const depth = jump ? cardJumpDepth(t - jump.start) * Back.jumpDepth * s : 0;
        y += depth;
        const radius = Front.cornerRadius * s;
        cr.save();
        cr.pushGroup();
        roundedRect(cr, x, y, w, h, radius);
        rgba(cr, Colors.cardBackground);
        cr.fillPreserve();
        cr.save();
        cr.clip();
        // Front content: always full size, clipped by the card while it morphs.
        const fa = card.front.value(t);
        if (fa > 0.001)
            this._paintFrontContent(cr, item.session, x, y, fa, card.role === 'front' && !this.collapsed);
        const ba = card.back.value(t);
        if (ba > 0.001 && item.session)
            this._paintBackContent(cr, item.session, x, y + h - Back.visibleHeight * s, ba, jump ? t - jump.start : -1,
                card.role !== 'front' && !this.collapsed);
        cr.restore();
        // Outline: 1 px whatever the scale, inside the shape (strokeBorder).
        roundedRect(cr, x + 0.5, y + 0.5, w - 1, h - 1, radius - 0.5);
        rgba(cr, Colors.cardBorder);
        cr.setLineWidth(Front.borderWidth);
        cr.stroke();
        cr.popGroupToSource();
        cr.paintWithAlpha(opacity);
        cr.restore();
    }

    _layoutText(cr, text, size, weight, maxWidth) {
        const layout = PangoCairo.create_layout(cr);
        const desc = Pango.FontDescription.from_string(FONT);
        desc.set_absolute_size(size * this.scale * Pango.SCALE);
        desc.set_weight(weight);
        layout.set_font_description(desc);
        layout.set_text(text, -1);
        if (maxWidth !== undefined) {
            layout.set_width(Math.max(1, Math.floor(maxWidth * Pango.SCALE)));
            layout.set_ellipsize(Pango.EllipsizeMode.END);
        }
        layout.set_single_paragraph_mode(true);
        return layout;
    }

    _text(cr, layout, x, y, color, alpha) {
        rgba(cr, color, alpha);
        cr.moveTo(x, y);
        PangoCairo.show_layout(cr, layout);
    }

    _paintFrontContent(cr, session, x, y, alpha, interactive) {
        const s = this.scale;
        const cubeSpace = (Front.cubeLeadingPadding + Front.cubeHeight * this.frames.aspect + Front.cubeToTextSpacing) * s;
        const tx = x + cubeSpace;
        const textWidth = Front.width * s - cubeSpace - Front.trailingPadding * s;
        const cardH = Front.height * s;
        if (!session) {
            const l = this._layoutText(cr, 'Aucune session', Front.projectNameFontSize, Pango.Weight.SEMIBOLD, textWidth);
            const [, logical] = l.get_pixel_extents();
            this._text(cr, l, tx, y + (cardH - logical.height) / 2, Colors.secondaryText, alpha);
            return;
        }
        const bellRoom = session.folder && this.telegram.enabled ? T.bellSize * T.bellHitScale * s : 0;
        const lines = [];
        lines.push([this._layoutText(cr, session.projectName, Front.projectNameFontSize, Pango.Weight.BOLD, textWidth - bellRoom), Colors.primaryText]);
        const completed = this.celebration && this.sessions[0]?.id === session.id ? this.celebration.taskTitle : null;
        if (completed !== null && completed !== undefined) {
            lines.push([this._layoutText(cr, `✓ ${completed || 'Terminé'}`, Front.taskFontSize, Pango.Weight.NORMAL, textWidth), Colors.completed]);
        } else if (session.currentTask) {
            lines.push([this._layoutText(cr, session.currentTask, Front.taskFontSize, Pango.Weight.NORMAL, textWidth), Colors.primaryText]);
        }
        // "bosse  ·  34 min  ·  210k tokens", the status in its color.
        const status = this._layoutText(cr, '', Front.statusFontSize, Pango.Weight.NORMAL, textWidth);
        const label = LONG_LABEL[session.status];
        const details = `  ·  ${formatDuration(session.startedAt)}  ·  ${formatTokens(session.contextTokens)}`;
        const c = STATUS_COLOR[session.status], g = Colors.secondaryText;
        status.set_markup(`<span foreground="${hex(c)}">${esc(label)}</span><span foreground="${hex(g)}">${esc(details)}</span>`, -1);
        lines.push([status, null]);
        const heights = lines.map(([l]) => l.get_pixel_extents()[1].height);
        const total = heights.reduce((a, b) => a + b, 0) + Front.lineSpacing * s * (lines.length - 1);
        let ly = y + (cardH - total) / 2;
        lines.forEach(([l, color], i) => {
            if (color)
                this._text(cr, l, tx, ly, color, alpha);
            else {
                cr.save();
                cr.pushGroup();
                cr.moveTo(tx, ly);
                PangoCairo.show_layout(cr, l);
                cr.popGroupToSource();
                cr.paintWithAlpha(alpha);
                cr.restore();
            }
            ly += heights[i] + Front.lineSpacing * s;
        });
        if (session.folder && this.telegram.enabled)
            this._paintIcons(cr, session.folder, x + Front.width * s - T.frontBellTrailingInset * s,
                y + T.frontBellTopInset * s, T.bellSize * s, alpha, interactive, true);
    }

    // The reply arrow (while "Commandes depuis Telegram" is on) and the bell, right-aligned
    // so their group ends at `right`. Returns the group's left edge.
    _paintIcons(cr, folder, right, top, size, alpha, interactive, front) {
        const s = this.scale;
        const box = size * T.bellHitScale;
        const icons = [];
        if (this.telegram.remoteEnabled)
            icons.push('reply');
        icons.push('bell');
        let x = right - box * icons.length - T.remoteIconSpacing * s * (icons.length - 1);
        const left = x;
        for (const kind of icons) {
            const on = kind === 'bell' ? this.isTelegramOn(folder) : this.isRemoteAllowed(folder);
            const rect = [x, top, box, box];
            const hovered = this.hover && this.hover.x >= x && this.hover.x < x + box && this.hover.y >= top && this.hover.y < top + box;
            const color = on ? T.bellOnColor : hovered ? T.bellHoverColor : T.bellColor;
            rgba(cr, color, alpha);
            const inner = kind === 'reply' ? size * 0.9 : size;
            const ix = x + (box - inner) / 2, iy = top + (box - inner) / 2;
            if (kind === 'bell')
                drawBell(cr, ix, iy, inner, on);
            else
                drawReply(cr, ix, iy, inner, on);
            if (interactive)
                this._hits.push({kind, folder, rect});
            x += box + T.remoteIconSpacing * s;
        }
        void front;
        return left;
    }

    _paintBackContent(cr, session, x, y, alpha, jumpT, interactive) {
        const s = this.scale;
        const h = Back.visibleHeight * s;
        const pad = Back.horizontalPadding * s;
        const color = STATUS_COLOR[session.status];
        cr.save();
        cr.pushGroup();
        // Status on the right, then the icons before it.
        const status = this._layoutText(cr, SHORT_LABEL[session.status], Back.fontSize, Pango.Weight.NORMAL);
        const [, sl] = status.get_pixel_extents();
        const right = x + Front.width * s - pad;
        this._text(cr, status, right - sl.width, y + (h - sl.height) / 2, color, 1);
        let nameRight = right - sl.width;
        if (session.folder && this.telegram.enabled) {
            const box = T.backBellSize * T.bellHitScale * s;
            nameRight = this._paintIcons(cr, session.folder, right - sl.width - T.backBellToStatusSpacing * s,
                y + (h - box) / 2, T.backBellSize * s, 1, interactive, false);
        }
        // Dot (it swells when its project starts waiting), then the name.
        const dot = Back.dotSize * s * (jumpT >= 0 ? dotScale(jumpT) : 1);
        rgba(cr, color);
        cr.arc(x + pad + Back.dotSize * s / 2, y + h / 2, dot / 2, 0, 2 * Math.PI);
        cr.fill();
        const nx = x + pad + Back.dotSize * s + Back.dotToNameSpacing * s;
        const name = this._layoutText(cr, session.projectName, Back.fontSize, Pango.Weight.SEMIBOLD, Math.max(1, nameRight - 8 * s - nx));
        const [, nl] = name.get_pixel_extents();
        this._text(cr, name, nx, y + (h - nl.height) / 2, Colors.backCardName, 1);
        cr.popGroupToSource();
        cr.paintWithAlpha(alpha);
        cr.restore();
    }

    // Halo

    _paintHalo(cr, [x, y, w, h], layer, t) {
        const s = this.scale;
        const r = Front.cornerRadius * s;
        const c = this.cube;
        const entranceT = c.workStartedAt ? t - c.workStartedAt : -1;
        const entrancePlaying = entranceT >= 0 && entranceT < H.entranceDuration + H.entranceGatherDuration;

        if (layer === 'ring') {
            if (entrancePlaying && entranceT < H.entranceDuration)
                this._paintEntranceRing(cr, x, y, w, h, r, entranceT);
            return;
        }
        const working = this._halo.working.value(t);
        if (working > 0.001)
            this._paintRunningLight(cr, x, y, w, h, r, layer, t, entrancePlaying ? entranceT : null, working);
        for (const [m, color, opacity] of [['waiting', Colors.waiting, H.waitingOpacity], ['completed', Colors.completed, H.completedOpacity]]) {
            const a = this._halo[m].value(t);
            if (a <= 0.001)
                continue;
            const ol = outline(x + H.waitingLineWidth / 2, y + H.waitingLineWidth / 2, w - H.waitingLineWidth, h - H.waitingLineWidth, r - H.waitingLineWidth / 2);
            cr.setLineCap(Cairo.LineCap.BUTT);
            if (layer === 'glow') {
                glow(cr, H.waitingGlowWidth * s, H.waitingGlowBlur * s, opacity * a, alpha => {
                    rgba(cr, color, alpha);
                    strokeWhole(cr, ol);
                });
            } else {
                rgba(cr, color, opacity * a);
                cr.setLineWidth(H.waitingLineWidth);
                strokeWhole(cr, ol);
            }
        }
    }

    _paintRunningLight(cr, x, y, w, h, r, layer, t, entranceT, fade) {
        const s = this.scale;
        const lw = H.workingLineWidth;
        const ol = outline(x + lw / 2, y + lw / 2, w - lw, h - lw, r - lw / 2);
        const wall = GLib.get_real_time() / 1e6;
        const head = (wall / H.lapDuration) % 1;
        let trail = H.trailFraction, curve = 1.6, intensity = H.workingMaxOpacity;
        if (entranceT !== null) {
            const impact = H.entranceDuration;
            if (entranceT < impact) {
                const rise = Math.max(0, (entranceT - impact * 0.8) / (impact * 0.2));
                if (rise === 0)
                    return;
                [trail, curve, intensity] = [1, 0, H.entranceMaxOpacity * rise];
            } else {
                const g = easeInOutCubic(Math.min(1, (entranceT - impact) / H.entranceGatherDuration));
                trail = 1 + (H.trailFraction - 1) * g;
                curve = 1.6 * g;
                intensity = H.entranceMaxOpacity + (H.workingMaxOpacity - H.entranceMaxOpacity) * g;
            }
        }
        const pieces = H.trailPieces;
        cr.setLineCap(Cairo.LineCap.BUTT);
        // Each pass in its own group with SOURCE: the pieces overlap a little (no seams) but
        // never add up (no dotted look); drawn from the tail so the brighter piece wins.
        const drawTrail = (alphaScale, width) => {
            cr.pushGroup();
            cr.setOperator(Cairo.Operator.SOURCE);
            cr.setLineWidth(width);
            for (let k = pieces - 1; k >= 0; k--) {
                const end = head - trail * k / pieces;
                const start = head - trail * (k + 1) / pieces;
                const opacity = intensity * Math.pow(1 - k / pieces, curve) * fade * alphaScale;
                if (opacity < 0.003)
                    continue;
                rgba(cr, Colors.working, opacity);
                strokePart(cr, ol, start, end + 0.0015);
            }
            cr.popGroupToSource();
            cr.setOperator(Cairo.Operator.OVER);
            cr.paint();
        };
        if (layer === 'glow') {
            const blur = H.workingGlowBlur * s, width = H.workingGlowWidth * s;
            for (let i = 5; i >= 1; i--)
                drawTrail(0.32 * (1 - (i - 1) / 5), width + 2 * blur * i / 5);
        } else {
            drawTrail(1, lw);
        }
    }

    _paintEntranceRing(cr, x, y, w, h, r, t) {
        const s = this.scale;
        const progress = t / H.entranceDuration;
        const acc = Math.pow(progress, 2.2);
        const inset = -H.entranceInflate * s * (1 - acc);
        const ol = outline(x + inset, y + inset, w - 2 * inset, h - 2 * inset, r - inset);
        const opacity = H.entranceMaxOpacity * Math.min(1, progress / 0.2) * (0.6 + 0.4 * acc);
        const width = H.entranceLineWidth * s * (1.8 - 0.8 * acc);
        glow(cr, width * 2.5, H.entranceGlowBlur * s, opacity, alpha => {
            rgba(cr, Colors.working, alpha);
            strokeWhole(cr, ol);
        });
        rgba(cr, Colors.working, opacity);
        cr.setLineWidth(width);
        strokeWhole(cr, ol);
    }

    // The cube

    _paintCube(cr, t) {
        const s = this.scale;
        const c = this.cube;
        const collapse = this._collapse.value(t);
        const leading = Front.cubeLeadingPadding + ((Front.collapsedSide - Front.cubeHeight) / 2 - Front.cubeLeadingPadding) * collapse;
        const ch = Front.cubeHeight * s;
        const cw = ch * this.frames.aspect;
        const cx = leading * s, cy = (Front.height - Front.cubeHeight) / 2 * s;
        const pose = jumpPose(t - c.jump.start);
        const pop = c.workStartedAt ? popScale(t - c.workStartedAt) : 1;
        const breath = c.breathScale(t);

        cr.save();
        // Pop and breath around the center; jump squash anchored at the bottom.
        cr.translate(cx + cw / 2, cy + ch / 2);
        cr.scale(pop * breath, pop * breath);
        cr.translate(-cw / 2, -ch / 2);
        cr.translate(0, -pose.lift * c.jump.height * s);
        cr.translate(cw / 2, ch);
        cr.scale(pose.sx, pose.sy);
        cr.translate(-cw / 2, -ch);

        for (const tint of ['blue', 'orange', 'green']) {
            const a = tint === 'blue' ? 1 : c.tintOpacity(tint, t);
            if (a <= 0.001)
                continue;
            const img = c.eyesOffset ? this.frames.eyeless(tint) : this.frames.get(tint, c.frame.folder, c.frame.number);
            if (img)
                this._image(cr, img, 0, 0, cw, ch, a);
        }
        if (c.eyesOffset) {
            const eye = this.frames.eye();
            const k = ch / Cube.sourceCrop[3];
            for (const rest of [Cube.leftEyeRest, Cube.rightEyeRest]) {
                const ex = (rest[0] - Cube.sourceCrop[0] + c.eyesOffset[0]) * k;
                const ey = (rest[1] - Cube.sourceCrop[1] + c.eyesOffset[1]) * k;
                if (eye)
                    this._image(cr, eye, ex, ey, Cube.eyeSize[0] * k, Cube.eyeSize[1] * k, 1);
            }
        }
        cr.restore();
    }

    _image(cr, surface, x, y, w, h, alpha) {
        cr.save();
        cr.translate(x, y);
        cr.scale(w / surface.getWidth(), h / surface.getHeight());
        cr.setSourceSurface(surface, 0, 0);
        cr.getSource().setFilter(Cairo.Filter.GOOD);
        cr.paintWithAlpha(alpha);
        cr.restore();
    }
}

// Formatting (same as cubehub/sessions.py)

export function formatDuration(since) {
    const minutes = Math.max(0, Math.floor((Date.now() / 1000 - since) / 60));
    if (minutes < 60)
        return `${minutes} min`;
    return `${Math.floor(minutes / 60)} h ${String(minutes % 60).padStart(2, '0')}`;
}

export function formatTokens(count) {
    if (count < 1000)
        return `${count} tokens`;
    if (count < 1_000_000)
        return `${Math.floor(count / 1000)}k tokens`;
    return `${(count / 1_000_000).toFixed(1).replace('.', ',')}M tokens`;
}

function hex([r, g, b]) {
    return `#${[r, g, b].map(v => Math.round(v).toString(16).padStart(2, '0')).join('')}`;
}

function esc(text) {
    return GLib.markup_escape_text(text, -1);
}
