# MacOS 26 for GNOME 51

A local adaptation of [xnoviiq/MacOS-26-Gnome](https://github.com/xnoviiq/MacOS-26-Gnome/tree/c3eb105e79d9ea832ffacf188196065ad5c68a8d) for Kali and GNOME Shell 51. It uses the original MacTahoe GTK 3 artwork, icons, cursors and wallpapers. The base preset keeps your Shell extensions, GTK 4 / libadwaita styling, application launchers, browser profiles, fonts, menus and keyboard shortcuts.

## Codex and other apps

The full `./upgrade.sh --apply` includes default compatibility fixes and repairs missing files on repeat runs. Use `./compat.sh --apply` to apply only the compatibility layer. This sets up in-window controls and removes older duplicate panel buttons. See the [compatibility guide](COMPATIBILITY.md) for app support, the optional local Codex build, Firefox styling and rollback.

## Add the 01-desktop-widgets layout and colored hover buttons

For an existing installation, preview with `./upgrade.sh` and apply with `./upgrade.sh --apply`. Sign out and back in once. On a new installation, apply the base theme first if you also want its icons and GTK 3 theme. The upgrade also works standalone. [See the upgrade guide](UPGRADE.md) for options, privacy, credits and separate rollback.

## Start with a preview

Run in a GNOME 51 terminal as your desktop user. The scripts use system Python 3.11+ with PyGObject (python3-gi on Kali), GSettings and gnome-shell. No network access or package installation is required by the scripts.

```sh
./install.sh
./install.sh --help
```

The default is dark mode, the MacTahoe theme for GTK 3, dark icons and matching cursor, left-side window controls and red wallpaper. Some apps draw their own controls. Modern libadwaita apps can look different. A preview prints the planned settings and checks for existing files. It does not change your profile.

To apply the defaults after reviewing the preview, run `./install.sh --apply`. Reopen running apps to refresh their appearance. Sign out and back in if cursors or icons are still cached.

## Floating dock and Liquid Glass

Open **Extensions** and check that [Dash to Dock](https://extensions.gnome.org/extension/307/dash-to-dock/) and [Blur my Shell](https://extensions.gnome.org/extension/3193/blur-my-shell/) are active and support GNOME 51. Use the distribution package or the GNOME Extensions listing if you choose to install either. Do not enable two dock extensions at once. The installer never installs or enables extensions and never bypasses version checks.

```sh
./install.sh --dock --glass
./install.sh --dock --glass --apply
```

The first command previews. Run the second only if you want those changes. The dock moves to the bottom, shrinks to fit, uses 48 px icons and hides intelligently. Glass uses Blur my Shell's existing Liquid Glass preset on the panel and, with `--dock`, the dock. No application or lock-screen blur settings are changed. Omit either unavailable option. The full preset can take more graphics resources.

| Option | Effect |
| --- | --- |
| `--icons dark` or `--icons clear` | Dark or translucent artwork, roughly 140 or 450 MiB installed |
| `--icons keep` | Keep both icons and cursor |
| `--wallpaper red`, `bridge`, `abstract`, `wwdc` or `keep` | Choose a background or leave it unchanged |
| `--keep-cursor` | Leave the current cursor in place |
| `--keep-gtk` | Leave the current GTK theme in place |
| `--keep-buttons` | Keep the current window controls |

## Undo or switch presets

```sh
./uninstall.sh
./uninstall.sh --apply
```

The first command previews rollback. The second restores only settings this installer changed, preserving later edits and removing only unchanged copies of its assets. If a copied directory has been edited, it is retained in full. Inspect it and move it aside before reinstalling. A second install is blocked while a rollback record exists. Restore before switching presets or removing an optional extension. If a schema is missing, restore that extension and retry rollback.

The private record is `$XDG_STATE_HOME/macos26-gnome51/active.json` (normally `~/.local/state/macos26-gnome51/active.json`). Keep it until rollback finishes. Assets go into dedicated Mac26-Local directories under `$XDG_DATA_HOME` (normally `~/.local/share`). An installation error triggers rollback. After a forced shutdown, preview rollback and run it again with `--apply`. This version cannot undo installations made by the upstream scripts.

## Scope and checks

The local checkout keeps the original files for reference. The root installer ignores the original extensions, desktop shortcuts, Firefox overrides, dconf dumps, fonts and third-party tools. The alternate root scripts redirect to the same preview-first installer. Avoid running nested upstream scripts or importing the original settings. The separate upgrade includes a GNOME 51 widget extension and the matching wallpaper.

In the full checkout, run `/usr/bin/python3 -I tests/test_appearance.py` as a normal user. The tests use temporary homes, a separate settings backend, simulated GNOME Shell commands, the installed Dash to Dock schema and compiled Blur my Shell XML. They do not render a live desktop.

Original work by xnoviq and contributors. See LICENSE, icon AUTHORS and COPYING files and the [MacTahoe GTK project](https://github.com/vinceliuice/MacTahoe-gtk-theme) for component credits and terms.
