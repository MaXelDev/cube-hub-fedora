// Same texts as cubehub/sessions.py.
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
