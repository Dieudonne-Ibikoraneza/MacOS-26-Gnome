# In-window controls on GNOME 51

Run `./compat.sh` to preview, then `./compat.sh --apply` as your desktop user. It sets the GNOME button layout to `close,minimize,maximize:`, adds any missing GTK 3/4 styles and selects the native title bar in existing VS Code settings unless you explicitly selected a custom style. Restart affected apps. Older installations automatically retire the Mac26 controls extension while preserving widgets, unrelated extensions and app preferences.

Hover over a colored control to reveal its symbol. A window can omit actions it does not support. Fullscreen can hide the entire title bar.

| Application | Expected behavior |
| --- | --- |
| GTK 3/4 and libadwaita | Left-hand colored controls when the app honors GTK window decorations and can read the user styles. |
| VS Code | The native title bar uses the desktop appearance after restarting. |
| Chrome / Chromium | Use the system title bar and borders if the browser theme overrides the desktop controls. |
| Firefox | Optional styling for the browser’s own controls. Quit Firefox completely, then run `./compat.sh --firefox --apply`. This edits two preferences and adds a marked section to userChrome.css in the default profile. Locked or ambiguous profiles are skipped with an error. |
| Qt and other custom frames | The toolkit or app controls the appearance. Select system window decorations where offered. No duplicate panel controls are added. |

## Brave and sandboxed apps

The full upgrade also runs the compatibility checks. Existing Flatpak config directories for Brave, Chrome, Chromium, Edge, Vivaldi and VS Code receive their own GTK rules and local button images. This keeps the sandbox permissions and browser profile intact. Quit and reopen the browser to pick up the changes. For a browser-specific frame, switch on **Use system title bar and borders** in Appearance when available. For another GTK app use `./compat.sh --flatpak APP_ID --apply`. Apps with custom controls can still ignore GTK rules.

## Optional local Codex build

Only the Fedora ChatGPT/Codex 26.1201.41126 x86_64 package with the tested app archive is supported. The local copy is unofficial and uses your normal profile, credentials and app permissions. The installer leaves the original package intact. It needs Node, npm, desktop-file-utils and about 1.5 GB of space. It may download locked build dependencies with npm lifecycle scripts disabled.

After the standard compatibility installation, preview the desired mode by omitting `--apply`. Choose one mode.

- `./compat.sh --codex --apply` uses native Wayland. This build shows a bright red title-bar background when maximized.
- `./compat.sh --codex --xwayland --apply` uses GNOME window decorations with a normal maximized title bar. Only this launcher selects XWayland. Other X11 clients sharing its display can observe window contents or input.

Quit ChatGPT/Codex completely and reopen it from the application menu. A native title bar replaces the app’s right-hand window controls. The existing app toolbar stays below it. The local launcher checks the installed package on every start and falls back to `/usr/bin/chatgpt` if the tracked package files change. Future builds need fresh testing. Do not share the generated application copy.

Check the selected command with `~/.local/share/mac26-codex/launch.py --mac26-check` on a standard installation. Start the official app directly with `/usr/bin/chatgpt` after closing all running instances.

## Undo

Quit affected apps before removing the local build or restoring a Firefox profile. Preview by leaving off `--apply`.

- `./compat.sh --codex --undo --apply` restores the normal system launcher and removes the unchanged local copy.
- `./compat.sh --undo --apply` also undoes the app settings and GTK changes made by this layer. Earlier theme and widget layers remain.
- `./uninstall.sh --apply` removes all managed layers in reverse order.
