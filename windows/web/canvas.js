// A canvas with the few cairo methods the widget's drawing uses, so that code stays the same as
// in the Fedora version.
const FONT = '"Segoe UI Variable Text", "Segoe UI", sans-serif';
const css = ([r, g, b], a) => `rgba(${r},${g},${b},${a})`;

export class Context {
    constructor(canvas) {
        this.canvas = canvas;
        this.g = canvas.getContext('2d');
        this._groups = [];
        this._free = [];
        this._group = null;
    }

    clear() {
        const {g, canvas} = this;
        g.setTransform(1, 0, 0, 1, 0, 0);
        g.clearRect(0, 0, canvas.width, canvas.height);
        g.scale(devicePixelRatio, devicePixelRatio);
        g.imageSmoothingQuality = 'high';
        g.beginPath();
    }

    save() {
        this.g.save();
    }

    restore() {
        this.g.restore();
    }

    translate(x, y) {
        this.g.translate(x, y);
    }

    scale(x, y) {
        this.g.scale(x, y);
    }

    setSourceRGBA(r, g, b, a) {
        this.g.fillStyle = this.g.strokeStyle = `rgba(${r * 255},${g * 255},${b * 255},${a})`;
    }

    // Color whose opacity changes with the angle around a point: stops = [[part of the turn, opacity]].
    setSourceTurning(start, x, y, color, stops, alpha) {
        const gradient = this.g.createConicGradient(start, x, y);
        gradient.addColorStop(0, css(color, stops[0][0] > 0.001 ? 0 : stops[0][1] * alpha));
        if (stops[0][0] > 0.001)
            gradient.addColorStop(Math.max(0, stops[0][0] - 0.0001), css(color, 0));
        for (const [at, opacity] of stops)
            gradient.addColorStop(Math.min(1, Math.max(0, at)), css(color, opacity * alpha));
        this.g.strokeStyle = gradient;
    }

    setLineWidth(w) {
        this.g.lineWidth = w;
    }

    newPath() {
        this.g.beginPath();
    }

    newSubPath() {
        this.g.beginPath();
    }

    moveTo(x, y) {
        this.g.moveTo(x, y);
    }

    lineTo(x, y) {
        this.g.lineTo(x, y);
    }

    curveTo(...p) {
        this.g.bezierCurveTo(...p);
    }

    arc(x, y, r, a, b) {
        this.g.arc(x, y, Math.max(0, r), a, b);
    }

    closePath() {
        this.g.closePath();
    }

    fill() {
        this.g.fill();
        this.g.beginPath();
    }

    fillPreserve() {
        this.g.fill();
    }

    stroke() {
        this.g.stroke();
        this.g.beginPath();
    }

    clip() {
        this.g.clip();
        this.g.beginPath();
    }

    // What is drawn between the two goes to another canvas, then here with one opacity.
    pushGroup() {
        const {width, height} = this.canvas;
        const canvas = this._free.pop() ?? document.createElement('canvas');
        if (canvas.width !== width || canvas.height !== height)
            Object.assign(canvas, {width, height});
        const g = canvas.getContext('2d');
        g.setTransform(1, 0, 0, 1, 0, 0);
        g.clearRect(0, 0, width, height);
        g.setTransform(this.g.getTransform());
        g.imageSmoothingQuality = 'high';
        g.beginPath();
        this._groups.push(this.g);
        this.g = g;
    }

    popGroupToSource() {
        this._group = this.g.canvas;
        this.g = this._groups.pop();
    }

    paintWithAlpha(alpha) {
        const g = this.g;
        g.save();
        g.setTransform(1, 0, 0, 1, 0, 0);
        g.globalAlpha = Math.min(1, alpha);
        g.drawImage(this._group, 0, 0);
        g.restore();
        this._free.push(this._group);
    }

    image(img, x, y, w, h, alpha) {
        const g = this.g;
        g.save();
        g.globalAlpha = Math.min(1, alpha);
        g.drawImage(img, x, y, w, h);
        g.restore();
    }

    // Text

    line(parts, size, weight, maxWidth = Infinity) {
        const g = this.g;
        const font = `${weight} ${size}px ${FONT}`;
        g.font = font;
        const width = text => g.measureText(text).width;
        const out = [];
        let used = 0;
        for (const [text, color] of parts) {
            let shown = text, w = width(shown);
            if (used + w > maxWidth) {      // cut in half until it fits
                let low = 0, high = text.length;
                while (low < high) {
                    const middle = Math.ceil((low + high) / 2);
                    if (used + width(`${text.slice(0, middle).trimEnd()}…`) <= maxWidth)
                        low = middle;
                    else
                        high = middle - 1;
                }
                shown = `${text.slice(0, low).trimEnd()}…`;
                w = width(shown);
            }
            out.push({text: shown, color, x: used});
            used += w;
            if (shown !== text)
                break;
        }
        return {parts: out, font, size, width: used, height: size * 1.22};
    }

    showLine(line, x, y, alpha) {
        const g = this.g;
        g.save();
        g.font = line.font;
        g.globalAlpha *= Math.min(1, alpha);
        g.textBaseline = 'alphabetic';
        for (const p of line.parts) {
            g.fillStyle = css(p.color, 1);
            g.fillText(p.text, x + p.x, y + line.size * 0.97);
        }
        g.restore();
    }
}
