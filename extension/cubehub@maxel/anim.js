// Small animation helpers: springs like SwiftUI's `.smooth`, fades, easing curves.
import GLib from 'gi://GLib';

export const now = () => GLib.get_monotonic_time() / 1e6;

export const easeInOut = x => x < 0.5 ? 2 * x * x : 1 - (-2 * x + 2) ** 2 / 2;
export const easeInOutCubic = x => x < 0.5 ? 4 * x * x * x : 1 - (-2 * x + 2) ** 3 / 2;
export const easeOut = x => 1 - (1 - x) * (1 - x);
export const easeIn = x => x * x;

// A value that follows its target like a spring (SwiftUI `.smooth(duration:extraBounce:)`):
// `response` is the duration, `bounce` 0 = no overshoot.
export class Spring {
    constructor(value) {
        this.target = value;
        this._from = value;
        this._v0 = 0;
        this._start = 0;
        this._response = 0.4;
        this._zeta = 1;
    }

    // Jumps to the value, no animation.
    set(value) {
        this.target = value;
        this._from = value;
        this._v0 = 0;
        this._start = 0;
    }

    animate(target, response, bounce = 0, t = now()) {
        if (target === this.target)
            return;
        const [x, v] = this._at(t);
        this._from = x;
        this._v0 = v;
        this.target = target;
        this._start = t;
        this._response = response;
        this._zeta = 1 - bounce;
    }

    value(t = now()) {
        return this._at(t)[0];
    }

    isMoving(t = now()) {
        const [x, v] = this._at(t);
        return Math.abs(x - this.target) > 0.01 || Math.abs(v) > 0.01;
    }

    _at(t) {
        const dt = t - this._start;
        if (this._from === this.target && this._v0 === 0)
            return [this.target, 0];
        const w = 2 * Math.PI / this._response;
        const A = this._from - this.target;
        const pos = s => {
            if (this._zeta >= 1)
                return this.target + (A + (this._v0 + w * A) * s) * Math.exp(-w * s);
            const wd = w * Math.sqrt(1 - this._zeta * this._zeta);
            const B = (this._v0 + this._zeta * w * A) / wd;
            return this.target + Math.exp(-this._zeta * w * s) * (A * Math.cos(wd * s) + B * Math.sin(wd * s));
        };
        const x = pos(dt), x2 = pos(dt + 0.001);
        if (dt > this._response * 3) {
            this._from = this.target;
            this._v0 = 0;
            return [this.target, 0];
        }
        return [x, (x2 - x) / 0.001];
    }
}

// An opacity that fades in or out with a duration, a curve and an optional delay.
export class Fade {
    constructor(visible) {
        this.visible = visible;
        this._from = visible ? 1 : 0;
        this._start = -100;
        this._duration = 0.2;
        this._delay = 0;
        this._curve = easeInOut;
    }

    setVisible(visible, duration, {delay = 0, curve = easeInOut, t = now()} = {}) {
        if (visible === this.visible)
            return;
        this._from = this.value(t);
        this.visible = visible;
        this._start = t;
        this._duration = duration;
        this._delay = delay;
        this._curve = curve;
    }

    value(t = now()) {
        const to = this.visible ? 1 : 0;
        const p = Math.min(1, Math.max(0, (t - this._start - this._delay) / this._duration));
        return this._from + (to - this._from) * this._curve(p);
    }

    isMoving(t = now()) {
        return t - this._start < this._delay + this._duration;
    }
}
