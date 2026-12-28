# Colored window buttons and glass widgets for GNOME 51

This upgrade works by itself or on top of the existing MacOS 26 appearance. Keep your original install. Extract the upgrade, open a terminal inside its directory and run as your desktop user.

```sh
./upgrade.sh
./upgrade.sh --apply
```

The first command previews. The second adds the controls, the Montclair wallpaper and a GNOME Shell extension. **Sign out and back in once** to load the widgets on Wayland. Use the regular GNOME session with user extensions enabled. The installer uses the system Python 3.11+, PyGObject and glib-compile-schemas (Kali packages python3-gi and libglib2.0-bin). It runs offline.

- For just the controls, run `./upgrade.sh --buttons-only --apply` and reopen your apps.
- To leave the existing background in place, use `./upgrade.sh --keep-wallpaper --apply`.
- For widgets and wallpaper without changing the window buttons, use `./upgrade.sh --widgets-only --apply`.
- To undo only this upgrade, run `./upgrade.sh --undo --apply` from this directory. Sign out and back in. Undo before changing options or before removing the earlier base theme.

## What to expect

GTK 3 and GTK 4 window buttons show red, yellow and green circles. Hovering reveals × for close, − for minimize and □ for maximize. Their normal hit targets and actions remain. Apps that use custom title bars or sandboxed settings may draw their own buttons. The upgrade appends a marked block to each gtk.css and removes that exact block on rollback. Linked files are left alone and the installer stops before writing.

The 13 glass cards use the layout of 01-desktop-widgets. They scale to the primary monitor's work area. Drag a card to move it, or right-click it for preferences. In **Extensions → Mac26 Desktop Widgets**, choose which cards to show and set the weather location. Weather starts in Paris to match the reference. Cities and coordinates for weather queries go to Open-Meteo. The calendar uses GNOME calendars, and music follows compatible players. The lyrics view can request track information from LRCLIB. The reference's sample events and music are not installed. Your changes to widget preferences are kept for reuse.

If widgets appear but do not respond to clicks, Desktop Icons NG can be covering them. Temporarily toggle it off in Extensions to check. The installer leaves unrelated extensions alone. If graphics performance drops, turn off redundant clocks or choose Solid in the widget preferences. The widgets run in the user session only.

## Credits

- [Liquid Glass Widgets 0.2.1 by Niwmua](https://github.com/Niwmua/liquidglass-gnome-widgets/tree/aac56eed167f5292b739d57a710efd4fcc51ae7d), GPL-3.0. This edition adds a responsive default layout, separate settings, a separate UUID and user-session-only operation. Full extension source and license are in reference/widgets.
- [Montclair by Máirín Duffy](https://pagure.io/fedora-design/fedora-workstation-backgrounds), Fedora Workstation Backgrounds, [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). The dark artwork is included unchanged.
- Based on xnoviiq's MacOS-26-Gnome project. See LICENSE.
