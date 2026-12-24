// The cube's images (already in blue, orange and green), loaded when first needed.
export class Frames {
    constructor(size, names, onLoad = () => {}) {
        this.size = size;
        this.onLoad = onLoad;
        this.names = new Map();
        for (const n of names) {
            const [s, tint, folder, file] = n.split('/');
            if (s === size)
                this.names.set(`${tint}/${folder}/${parseInt(file, 10) || file}`, n);
        }
        this.cache = new Map();
        this.aspect = 186 / 180;
    }

    _image(key) {
        const name = this.names.get(key);
        if (!name)
            return null;
        let img = this.cache.get(key);
        if (!img) {
            img = new Image();
            img.onload = () => this.onLoad();
            img.src = `frames/${name}`;
            this.cache.set(key, img);
        }
        return img.complete && img.naturalWidth ? img : null;
    }

    get(tint, folder, number) {
        return this._image(`${tint}/${folder}/${number}`);
    }

    eyeless(tint) {
        return this._image(`${tint}/Regard/cube_sans_yeux.png`);
    }

    eye() {
        return this._image('blue/Regard/oeil.png');
    }

    // Everything at once, so an animation never misses an image.
    preload() {
        for (const key of this.names.keys())
            this._image(key);
    }

    static async load(size, onLoad) {
        const frames = new Frames(size, await (await fetch('frames.json')).json(), onLoad);
        frames.preload();
        return frames;
    }
}
