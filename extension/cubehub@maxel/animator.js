// Plays the cube animations and moves from one to the other without ever cutting an
// animation in the middle (port of CubeAnimator.swift).
//
// Set `mood` from outside; a single loop (the "director") plays the sequences and only looks
// at `mood` at clean points: centered frame with eyes open, end of a jump, end of a breath,
// end of the falling-asleep or waking-up sequence. Pure GLib: also runs in the test harness.

import GLib from 'gi://GLib';

import {Cube as C, Sound} from './constants.js';

const now = () => GLib.get_monotonic_time() / 1e6;

export class CubeAnimator {
    // mood: sleeping | working | waiting | celebrating | done
    constructor(mood, {onChange = () => {}, playSound = () => {}, mouseOffset = () => null} = {}) {
        this._mood = mood;
        this.onChange = onChange;
        this.playSound = playSound;
        // Distance from the cube's center to the mouse, in screen px ({dx, dy}, y going down).
        this.mouseOffset = mouseOffset;
        this.shownMood = mood;
        this.frame = {folder: mood === 'sleeping' ? 'Sommeil' : 'Travail', number: 1};
        this.workStartedAt = null;     // start of the halo's entrance / cube pop
        this.tint = 'blue';
        this.tintFade = {from: {blue: 1, orange: 0, green: 0}, at: 0};
        this.eyesOffset = null;        // [x, y] in original pixels, or null
        this.breath = {kind: 'none'};
        this.jump = {start: -10, height: 0};
        this._cued = null;
        this._waiter = null;
        this._alive = true;
        this._timeouts = new Set();
        this._direct();
    }

    destroy() {
        this._alive = false;
        for (const id of this._timeouts)
            GLib.source_remove(id);
        this._timeouts.clear();
        this._resume();
    }

    get mood() {
        return this._mood;
    }

    set mood(value) {
        if (value === this._mood)
            return;
        this._mood = value;
        this._resume();
    }

    // Opacity of each tint now (the colors fade into each other in `colorFadeDuration`).
    tintOpacity(tint, t = now()) {
        const p = Math.min(1, (t - this.tintFade.at) / C.colorFadeDuration);
        const e = p < 0.5 ? 2 * p * p : 1 - (-2 * p + 2) ** 2 / 2;
        const from = this.tintFade.from[tint];
        const to = this.tint === tint ? 1 : 0;
        return from + (to - from) * e;
    }

    get isTintFading() {
        return now() - this.tintFade.at < C.colorFadeDuration;
    }

    _setTint(tint) {
        if (tint === this.tint)
            return;
        const t = now();
        this.tintFade = {
            from: {blue: this.tintOpacity('blue', t), orange: this.tintOpacity('orange', t), green: this.tintOpacity('green', t)},
            at: t,
        };
        this.tint = tint;
        this.onChange();
    }

    // Director

    async _direct() {
        let asleep = false;
        while (this._alive) {
            if (asleep) {
                if (this._mood === 'sleeping') {
                    await this._breatheUntilMoodChanges();
                } else {
                    await this._stopBreathing();
                    await this._wakeUp();
                    asleep = false;
                }
                continue;
            }
            switch (this._mood) {
            case 'sleeping':
                await this._fallAsleep();
                asleep = true;
                break;
            case 'working': await this._workUntilMoodChanges(); break;
            case 'waiting': await this._jumpUntilMoodChanges(); break;
            case 'celebrating': await this._followMouseUntilMoodChanges(); break;
            case 'done': await this._stayGreenUntilMoodChanges(); break;
            }
        }
    }

    // Sequences

    async _workUntilMoodChanges() {
        this._setShown('working');
        if (this._playCued('bosse')) {
            this.workStartedAt = now();
            this.onChange();
        }
        let n = 1;
        while (this._alive) {
            this._show('Travail', n);
            const d = this._workingDuration(n);
            if (C.workingExitFrames.has(n)) {
                if (this._mood !== 'working')
                    return;
                await this._waitForMoodChange(d);
                if (this._mood !== 'working')
                    return;
            } else if (this._mood === 'working' && d > C.workingFrameMs / 1000) {
                // Long look to the side: cut short if the mood changes, then the eyes come back.
                await this._waitForMoodChange(d);
            } else {
                await this._sleep(this._mood === 'working' ? d : Math.min(d, C.workingFrameMs / 1000));
            }
            n = n % 21 + 1;
        }
    }

    async _jumpUntilMoodChanges() {
        this._show('Travail', 1);
        this._setTint('orange');
        this._setShown('waiting');
        this._playCued('attente');
        try {
            for (let i = 0; i < C.initialJumpCount; i++)
                await this._jump(C.jumpHeight);
            while (this._mood === 'waiting' && this._alive) {
                await this._waitForMoodChange(C.reminderJumpInterval);
                if (this._mood !== 'waiting')
                    return;
                await this._jump(C.smallJumpHeight);
            }
        } finally {
            this._setTint('blue');
        }
    }

    async _followMouseUntilMoodChanges() {
        this._show('Travail', 1);
        let ox = 0, oy = 0;
        this.eyesOffset = [0, 0];
        this._setTint('green');
        this._setShown('celebrating');
        this._playCued('fini');
        try {
            if (C.celebrationJumpHeight > 0)
                this.jump = {start: now(), height: C.celebrationJumpHeight};
            let last = now();
            const followUntil = now() + C.doneEyeFollowDuration;
            while (this._alive) {
                const following = this._mood === 'celebrating' || (this._mood === 'done' && now() < followUntil);
                const leaving = !following;
                const [tx, ty] = leaving ? [0, 0] : this._eyesTarget();
                const t = now();
                const follow = 1 - Math.exp(-(t - last) / C.eyeFollowSmoothing);
                last = t;
                ox += (tx - ox) * follow;
                oy += (ty - oy) * follow;
                if (leaving && Math.hypot(ox, oy) < 0.5) {
                    this.eyesOffset = [0, 0];
                    if (this._mood === 'done')
                        return;
                    this._setTint('blue');
                    this._setShown(this._mood);
                    await this._sleep(C.colorFadeDuration);
                    return;
                }
                const e = this.eyesOffset;
                if (!e || Math.abs(e[0] - ox) >= 0.01 || Math.abs(e[1] - oy) >= 0.01) {
                    this.eyesOffset = [ox, oy];
                    this.onChange();
                }
                if (!leaving)
                    this._playCued('fini');
                await this._sleep(1 / C.eyeUpdatesPerSecond);
            }
        } finally {
            this.eyesOffset = null;
            this.onChange();
        }
    }

    async _stayGreenUntilMoodChanges() {
        this._show('Travail', 1);
        this._setTint('green');
        this._setShown('done');
        await this._waitForMoodChange(null);
        if (this._mood !== 'celebrating')
            this._setTint('blue');
    }

    // The farther the mouse, the closer to `eyeMaxOffset`, never beyond it.
    _eyesTarget() {
        const d = this.mouseOffset();
        if (!d)
            return [0, 0];
        return [C.eyeMaxOffset * Math.tanh(d.dx / C.eyeFollowDistance),
            C.eyeMaxOffset * Math.tanh(d.dy / C.eyeFollowDistance)];
    }

    async _fallAsleep() {
        this._setShown('sleeping');
        this.playSound('dodo');
        for (let n = 1; n <= 10; n++) {
            this._show('Sommeil', n);
            await this._sleep((C.fallAsleepLongFramesMs[n] ?? C.fallAsleepFrameMs) / 1000);
        }
    }

    async _wakeUp() {
        for (const n of C.wakeUpSleepFrames) {
            this._show('Sommeil', n);
            await this._sleep(C.wakeUpFrameMs / 1000);
        }
        this._show('Travail', 1);
        await this._sleep(C.wakeUpFrameMs / 1000);
        for (const n of C.wakeUpBlinkFrames) {
            this._show('Travail', n);
            await this._sleep(C.blinkFrameMs / 1000);
        }
    }

    async _breatheUntilMoodChanges() {
        this._show('Sommeil', 10);
        if (this.breath.kind === 'none') {
            this.breath = {kind: 'breathing', since: now()};
            this.onChange();
        }
        await this._waitForMoodChange(null);
    }

    async _stopBreathing() {
        if (this.breath.kind === 'none')
            return;
        this.breath = {kind: 'releasing', from: this.breathScale(), since: now()};
        this.onChange();
        await this._sleep(C.breathReleaseDuration);
        this.breath = {kind: 'none'};
        this.onChange();
    }

    async _jump(height) {
        this.jump = {start: now(), height};
        this.onChange();
        await this._sleep(C.jumpDuration);
    }

    // Scale of the cube at a given moment (1 = normal size).
    breathScale(t = now()) {
        const b = this.breath;
        if (b.kind === 'breathing') {
            const phase = (t - b.since) / C.breathPeriod * 2 * Math.PI;
            return 1 + C.breathAmplitude * (1 - Math.cos(phase)) / 2;
        }
        if (b.kind === 'releasing') {
            const p = Math.min(1, (t - b.since) / C.breathReleaseDuration);
            const eased = 1 - (1 - p) * (1 - p);
            return b.from + (1 - b.from) * eased;
        }
        return 1;
    }

    // Sounds

    // A sound that goes with an animation plays when that animation actually starts.
    cue(name) {
        this._cued = {name, at: now()};
    }

    _playCued(name) {
        const c = this._cued;
        if (!c)
            return false;
        if (now() - c.at > Sound.cueMaxDelay) {
            this._cued = null;
        } else if (c.name === name) {
            this._cued = null;
            this.playSound(name);
            return true;
        }
        return false;
    }

    // Helpers

    _setShown(mood) {
        if (this.shownMood !== mood) {
            this.shownMood = mood;
            this.onChange();
        }
    }

    _show(folder, number) {
        this.frame = {folder, number};
        this.onChange();
    }

    _workingDuration(n) {
        if (C.workingBlinkFrames.has(n))
            return C.blinkFrameMs / 1000;
        return (C.workingLongFramesMs[n] ?? C.workingFrameMs) / 1000;
    }

    _sleep(seconds) {
        return new Promise(resolve => {
            const id = GLib.timeout_add(GLib.PRIORITY_DEFAULT, Math.max(1, Math.round(seconds * 1000)), () => {
                this._timeouts.delete(id);
                resolve();
                return GLib.SOURCE_REMOVE;
            });
            this._timeouts.add(id);
        });
    }

    // Waits until `mood` changes, or until `timeout` seconds have passed (if given).
    _waitForMoodChange(timeout) {
        if (!this._alive)
            return Promise.resolve();
        return new Promise(resolve => {
            const waiter = {resolve, id: 0};
            this._waiter = waiter;
            if (timeout !== null) {
                waiter.id = GLib.timeout_add(GLib.PRIORITY_DEFAULT, Math.max(1, Math.round(timeout * 1000)), () => {
                    this._timeouts.delete(waiter.id);
                    waiter.id = 0;
                    if (this._waiter === waiter)
                        this._resume();
                    return GLib.SOURCE_REMOVE;
                });
                this._timeouts.add(waiter.id);
            }
        });
    }

    _resume() {
        const w = this._waiter;
        this._waiter = null;
        if (!w)
            return;
        if (w.id) {
            GLib.source_remove(w.id);
            this._timeouts.delete(w.id);
        }
        w.resolve();
    }
}
