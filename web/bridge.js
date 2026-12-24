// Messages between a page and the app (see cubehub/web.py).
const handlers = new Map();
let bridge = null;

export const cube = {
    on(name, fn) {
        handlers.set(name, fn);
    },
    send(name, ...args) {
        bridge?.send(name, JSON.stringify(args));
    },
    // Call once every handler is set.
    ready() {
        new QWebChannel(qt.webChannelTransport, channel => {
            bridge = channel.objects.bridge;
            bridge.message.connect((name, value) => handlers.get(name)?.(JSON.parse(value)));
            this.send('ready');
        });
    },
};

for (const name of ['dragover', 'drop'])
    addEventListener(name, e => e.preventDefault());

export function el(tag, props = {}, ...children) {
    const e = document.createElement(tag);
    for (const [k, v] of Object.entries(props)) {
        if (k === 'style')
            Object.assign(e.style, v);
        else if (k.startsWith('on'))
            e.addEventListener(k.slice(2), v);
        else if (v !== null && v !== undefined)
            k in e ? e[k] = v : e.setAttribute(k, v);
    }
    e.append(...children.filter(c => c !== null && c !== undefined));
    return e;
}
