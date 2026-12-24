// The small vector icons, drawn like the original's SF Symbols (box of 100 × 100).
const P = {
    bell: 'M50 8C27 8 20 30 20 50V66L10 78H90L80 66V50C80 30 73 8 50 8Z',
    reply: 'M42 18L6 48L42 78V60C70 60 86 70 95 88C92 55 72 37 42 36Z',
    speaker: 'M6 36H26L50 14V86L26 64H6Z',
};

function svg(size, body, stroke = 9) {
    const t = document.createElement('template');
    t.innerHTML = `<svg width="${size}" height="${size}" viewBox="0 0 100 100" fill="none" stroke="currentColor" stroke-width="${stroke}" stroke-linejoin="round" stroke-linecap="round">${body}</svg>`;
    return t.content.firstChild;
}

export const icons = {
    bell: (size, on) => svg(size, on
        ? `<path d="${P.bell}" fill="currentColor" stroke="none"/><path d="M40 87a10 10 0 0 0 20 0Z" fill="currentColor" stroke="none"/>`
        : `<path d="${P.bell}"/><path d="M40 87a10 10 0 0 0 20 0Z" fill="currentColor" stroke="none"/><path d="M10 5L92 95"/>`),
    reply: (size, on) => svg(size, `<path d="${P.reply}" ${on ? 'fill="currentColor"' : ''}/>`, 8),
    plus: size => svg(size, '<path d="M50 15V85M15 50H85"/>', 10),
    chevron: size => svg(size, '<path d="M20 38L50 66L80 38"/>', 14),
    terminal: size => svg(size, '<rect x="6" y="14" width="88" height="72" rx="12"/><path d="M24 36L40 50L24 64M48 66H72"/>', 7),
    stack: (size, on) => svg(size, `<path d="M28 12H72M16 24H84"/><rect x="8" y="38" width="84" height="54" rx="12" ${on ? 'fill="currentColor"' : ''}/>`, 8),
    gear: size => {
        const points = Array.from({length: 32}, (_, i) => {
            const a = (i - 0.5) * Math.PI / 16, r = i % 4 < 2 ? 46 : 35;
            return `${(50 + r * Math.cos(a)).toFixed(1)} ${(50 + r * Math.sin(a)).toFixed(1)}`;
        });
        return svg(size, `<path d="M${points.join('L')}Z"/><circle cx="50" cy="50" r="14"/>`, 8);
    },
    speaker: (size, waves) => svg(size, `<path d="${P.speaker}" fill="currentColor" stroke="none"/>` + (waves === 0
        ? '<path d="M62 32L94 68M94 32L62 68"/>'
        : Array.from({length: waves}, (_, i) => {
            const d = (17 + 13 * i) * Math.SQRT1_2, r = 17 + 13 * i;
            return `<path d="M${50 + d} ${50 - d}A${r} ${r} 0 0 1 ${50 + d} ${50 + d}"/>`;
        }).join('')), 7),
};
