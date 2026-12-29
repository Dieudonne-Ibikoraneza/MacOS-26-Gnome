# Colored window buttons and glass widgets for GNOME 51

This upgrade works by itself or on top of the existing MacOS 26 appearance. Keep your original install. Extract the upgrade, open a terminal inside its directory and run as your desktop user.

```sh
./upgrade.sh
./upgrade.sh --apply
```

The first command checks what is installed. The second repairs missing files, updates managed widget code and GTK styles, and applies the default [application compatibility settings](COMPATIBILITY.md). You can run both commands again without undoing earlier upgrades. The script checks the actual files and settings and retains the original rollback records. It leaves modified or unknown files alone and reports conflicts. Keep the files in `~/.local/state/macos26-gnome51` for rollback.

Reopen affected apps completely, including browser background processes. **Sign out and back in once** when widget code changes. Do not run the installer with sudo. On Kali, the installer needs GNOME 51, system Python 3.11+, python3-gi and libglib2.0-bin.

## Options

- `./upgrade.sh --buttons-only --apply` updates desktop GTK controls without changing widgets or per-app settings.
- `./upgrade.sh --widgets-only --apply` updates just the widget layer and its wallpaper. Add `--keep-wallpaper` to keep your background.
- `./upgrade.sh --flatpak APP_ID --apply` adds GTK styles for another installed Flatpak with an existing config folder. Brave, Chromium, Chrome, Edge, Vivaldi and VS Code Flatpak config folders are detected automatically.
- `./upgrade.sh --firefox --apply` includes the closed default Firefox profile. Codex uses a separate, build-specific opt-in documented in the compatibility guide.
- `./compat.sh --undo --apply` removes the compatibility layer. `./upgrade.sh --undo --apply` removes the widget and desktop control layer. Run both in this order to reverse a full upgrade. Earlier base theme settings are preserved.

## Using the widgets

Click a clock to open Clocks or date settings. Click the weather card to refresh it and open GNOME Weather where available. Click a date or event to open it in GNOME Calendar. Other cards expose their menu or dedicated controls. A short click does not move a card. Drag at least eight pixels to reposition it. Lock Position still allows clicks. Right-click a card to see actions and preferences.

Run `./upgrade.sh --check-calendar` for source counts, failed reads and the number of events within the selected date range. The command does not print event names. If the reader is missing on Kali, install the calendar packages with `sudo apt install gnome-calendar evolution-data-server gir1.2-ecal-2.0`. Select **Wide** in the calendar widget settings for the list. In GNOME Calendar, enable the calendars you want and confirm your accounts have synced. The widget reads selected Evolution Data Server calendars, refreshes every two minutes and also offers **Refresh Events** on right-click. If no events exist in the selected date range, the list is empty.

## Window controls

Hover over the close and minimize buttons to see × and −. The green button shows a square to maximize and overlapping squares to restore a maximized window. Minimized windows have no visible title bar. Apps that draw custom frames can ignore GTK styles. In Brave, try **Settings → Appearance → Use system title bar and borders** if the browser frame still uses its own controls.

The 13 glass cards use the layout of 01-desktop-widgets. They scale to the primary monitor's work area. Drag a card to move it, or right-click it for preferences. In **Extensions → Mac26 Desktop Widgets**, choose which cards to show and set the weather location. Weather starts in Paris to match the reference. Cities and coordinates for weather queries go to Open-Meteo. The calendar uses GNOME calendars, and music follows compatible players. The lyrics view can request track information from LRCLIB. The reference's sample events and music are not installed. Your changes to widget preferences are kept for reuse.

Widgets follow desktop-window stacking when an icon manager starts after login. If clicks still stop, run `gnome-extensions info mac26-widgets@local` and `gnome-extensions list --active` after the problem starts. The installer leaves unrelated extensions alone. If graphics performance drops, turn off redundant clocks or choose Solid in the widget preferences. The widgets run in the user session only.

## Credits

- [Liquid Glass Widgets 0.2.1 by Niwmua](https://github.com/Niwmua/liquidglass-gnome-widgets/tree/aac56eed167f5292b739d57a710efd4fcc51ae7d), GPL-3.0. This edition adds a responsive default layout, separate settings, a separate UUID and user-session-only operation. Full extension source and license are in reference/widgets.
- [Montclair by Máirín Duffy](https://pagure.io/fedora-design/fedora-workstation-backgrounds), Fedora Workstation Backgrounds, [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). The dark artwork is included unchanged.
- Based on xnoviiq's MacOS-26-Gnome project. See LICENSE.
