// Renders the widget offscreen to PNG, to check the drawing without GNOME Shell.
// gjs -m tools/widget-render.js <mood> <out.png> [waitMs] [scale] [collapsed]
import Cairo from 'cairo';
import GLib from 'gi://GLib';
import System from 'system';

const root = GLib.path_get_dirname(GLib.path_get_dirname(System.programPath));
const ext = `${root}/extension/cubehub@maxel`;
const {Frames} = await import(`file://${ext}/frames.js`);
const {CubeAnimator} = await import(`file://${ext}/animator.js`);
const {Widget, canvasSize} = await import(`file://${ext}/widget.js`);

const [mood = 'working', out = '/tmp/widget.png', wait = '1500', scale = '1', collapsed = ''] = ARGV;
const now = Date.now() / 1000;
const sessions = [
    {id: 'a', projectName: 'portfolio', status: {sleeping: 'done', celebrating: 'done'}[mood] ?? mood, startedAt: now - 34 * 60,
        contextTokens: 210000, currentTask: "Ajouter la page projets avec les captures d'écran", folder: '/tmp/portfolio'},
    {id: 'b', projectName: 'recipe-app', status: 'waiting', startedAt: now - 720, contextTokens: 48000, folder: '/tmp/recipe'},
    {id: 'c', projectName: 'api-server', status: 'working', startedAt: now - 5700, contextTokens: 132000, folder: '/tmp/api'},
];
const animator = new CubeAnimator(mood, {mouseOffset: () => ({dx: 200, dy: -80})});
if (mood === 'working')
    animator.cue('bosse');
const widget = new Widget(new Frames(`${root}/resources/frames/card`), animator);
widget.scale = parseFloat(scale);
widget.setCollapsed(!!collapsed, false);
widget.telegram = {enabled: ARGV[5] !== 'notg', remoteEnabled: true, projects: {'/tmp/portfolio': true}, onForNew: false, remoteProjects: []};
widget.setState({sessions: mood === 'sleeping' ? [] : sessions, celebration: mood === 'celebrating' ? {id: 1, taskTitle: 'Corriger le bug du panier'} : null, cardJumps: {}});

const loop = new GLib.MainLoop(null, false);
const scratch = new Cairo.Context(new Cairo.ImageSurface(Cairo.Format.ARGB32, 10, 10));
GLib.timeout_add(GLib.PRIORITY_DEFAULT, 16, () => {   // paint every frame, like the Shell does
    widget.paint(scratch);
    return GLib.SOURCE_CONTINUE;
});
GLib.timeout_add(GLib.PRIORITY_DEFAULT, parseInt(wait), () => {
    const [w, h] = canvasSize(widget.scale);
    const surface = new Cairo.ImageSurface(Cairo.Format.ARGB32, w, h);
    const cr = new Cairo.Context(surface);
    cr.setSourceRGB(0.16, 0.16, 0.18);   // desktop-like background to see the halo
    cr.paint();
    cr.pushGroup();
    widget.paint(cr);
    cr.popGroupToSource();
    cr.paint();
    surface.writeToPNG(out);
    print(`wrote ${out} ${w}x${h}`);
    loop.quit();
    return GLib.SOURCE_REMOVE;
});
loop.run();
animator.destroy();
