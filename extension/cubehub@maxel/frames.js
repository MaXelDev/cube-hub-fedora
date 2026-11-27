// Loads the cube frames (PNG, pre-tinted by tools/make_frames.py) as cairo surfaces, lazily.
import Cairo from 'cairo';
import Gio from 'gi://Gio';

export class Frames {
    // dir: …/frames/<size> (holds blue/, orange/, green/)
    constructor(dir) {
        this.dir = dir;
        this._cache = new Map();
        this._names = new Map();
        const first = this._surface('blue', 'Travail', 1);
        this.aspect = first ? first.getWidth() / first.getHeight() : 186 / 180;
    }

    get(tint, folder, number) {
        return this._surface(tint, folder, number);
    }

    eyeless(tint) {
        return this._file(`${tint}/Regard/cube_sans_yeux.png`);
    }

    eye() {
        return this._file('blue/Regard/oeil.png');
    }

    _surface(tint, folder, number) {
        const key = `${tint}/${folder}`;
        if (!this._names.has(key)) {
            const names = new Map();
            try {
                const e = Gio.File.new_for_path(`${this.dir}/${key}`).enumerate_children('standard::name', 0, null);
                let info;
                while ((info = e.next_file(null)))
                    names.set(parseInt(info.get_name(), 10), info.get_name());
            } catch {}
            this._names.set(key, names);
        }
        const name = this._names.get(key).get(number);
        return name ? this._file(`${key}/${name}`) : null;
    }

    _file(rel) {
        if (!this._cache.has(rel)) {
            let s = null;
            try {
                s = Cairo.ImageSurface.createFromPNG(`${this.dir}/${rel}`);
            } catch {}
            this._cache.set(rel, s);
        }
        return this._cache.get(rel);
    }
}
