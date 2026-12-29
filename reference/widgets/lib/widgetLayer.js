// Desktop icon managers may map a desktop-sized window after Shell startup.
import Clutter from 'gi://Clutter';
import GLib from 'gi://GLib';
import Meta from 'gi://Meta';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';

const ICON_MANAGERS = new Set(['com.rastersoft.ding', 'com.desktop.ding']);

function isDesktopWindow(window) {
    if (!window)
        return false;
    if (window.get_window_type() === Meta.WindowType.DESKTOP)
        return true;
    const id = window.get_gtk_application_id() || window.get_wm_class() || '';
    return ICON_MANAGERS.has(id.toLowerCase()) && /^@!-?\d+,-?\d+;/.test(window.get_title() ?? '');
}

export class WidgetLayer {
    constructor() {
        this.actor = new Clutter.Actor({reactive: false, layout_manager: new Clutter.FixedLayout()});
        this._background = Main.layoutManager._backgroundGroup;
        this._background.add_child(this.actor);
        this._pending = 0;
        global.display.connectObject('restacked', () => this._queue(), this);
        global.window_manager.connectObject('map', () => this._queue(), 'destroy', () => this._queue(), this);
        Main.overview.connectObject('showing', () => this.actor.hide(),
            'hidden', () => this.actor.show(), this);
        this.actor.visible = !Main.overview.visible;
        this._queue();
    }

    _queue() {
        if (this._pending)
            return;
        this._pending = GLib.idle_add(GLib.PRIORITY_DEFAULT_IDLE, () => {
            this._pending = 0;
            this._restack();
            return GLib.SOURCE_REMOVE;
        });
    }

    _restack() {
        const group = global.window_group;
        const children = group.get_children();
        const desktop = children.filter(a => isDesktopWindow(a.meta_window)).at(-1);
        const parent = desktop ? group : this._background;
        if (this.actor.get_parent() !== parent) {
            this.actor.get_parent().remove_child(this.actor);
            parent.add_child(this.actor);
        }
        if (desktop && desktop.get_next_sibling() !== this.actor)
            group.set_child_above_sibling(this.actor, desktop);
    }

    destroy() {
        global.display.disconnectObject(this);
        global.window_manager.disconnectObject(this);
        Main.overview.disconnectObject(this);
        if (this._pending)
            GLib.source_remove(this._pending);
        this.actor.destroy();
    }
}
