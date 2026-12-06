# Inkscape Toolbox

A small collection of Inkscape 1.2+ tools: three extensions for cutting / sticker / vinyl workflows, plus an optional Linux service that keeps the Inkscape dark/light theme in sync with the operating system.

| Extension | Menu | What it does |
|---|---|---|
| **Group Touching Objects** | Extensions > Arrange | Groups selected objects whose bounding boxes touch or are within a maximum gap of each other. |
| **Fill Holes + White Outline** | Extensions > Modify Path | Rasterizes the selection, detects enclosed holes, and generates a smooth white base path covering the shape, its holes and an optional outer outline. |
| **Smart Nesting** | Extensions > Arrange | Packs the selected objects inside the page using their real contours, with margin, spacing and rotation search. Shows a progress window with a Cancel button. |

## Install

Download or clone the repository, then run the installer for your system.

```
git clone https://github.com/heltonricardo/inkscape-toolbox.git
cd inkscape-toolbox
```

### Linux (native, Flatpak, Snap)

```
./install.sh
```

Opens a menu: everything, any combination of the three extensions, the auto theme, or uninstall. Native, Flatpak and Snap installations are detected automatically and all receive the files.

Optional flags for scripting: `--native`, `--flatpak`, `--snap`, `--theme`, `--link`, `--uninstall`.

| Installation | Directory |
|---|---|
| Native / AppImage | `~/.config/inkscape/extensions` |
| Flatpak | `~/.var/app/org.inkscape.Inkscape/config/inkscape/extensions` |
| Snap | `~/snap/inkscape/current/.config/inkscape/extensions` |

Native installs need `python3-numpy` (Smart Nesting) and optionally `python3-gi` (progress window). The Flatpak and Windows builds of Inkscape already bundle what is needed.

### Windows

Double-click `install.bat` and pick from the menu, or from PowerShell:

```
powershell -ExecutionPolicy Bypass -File .\install.ps1
```

Installs to `%APPDATA%\inkscape\extensions`. Flags: `-Uninstall`, `-Target "C:\path\to\extensions"` (for example the Microsoft Store build).

### Manual

Copy everything in `extensions/` to the folder listed in Inkscape under **Edit > Preferences > System > User extensions**, then restart Inkscape.

## Usage notes

- **Smart Nesting**: select the objects, set page margin, spacing and rotation step, run. Identical shapes are detected and reused to keep it fast. Text is converted to outlines internally for measurement only. Objects that do not fit are moved to the right of the page.
- **Fill Holes + White Outline**: convert text to paths first (**Path > Object to Path**). The result is a new group named `White base` placed under the selection.
- **Group Touching Objects**: operates on siblings within the same parent; the selection is cleared afterwards.

## Auto theme (Linux)

Inkscape does not follow the system dark/light preference on its own. `autotheme/` installs a small user service that writes `preferDarkTheme` into Inkscape's `preferences.xml` whenever the system color scheme changes.

How it works:

- Listens for the `color-scheme` change signal from `xdg-desktop-portal` (no polling loop).
- Detects the current scheme from the portal, falling back to `kreadconfig6` / `kreadconfig5` (KDE) and then `gsettings` (GNOME and GTK-based desktops).
- Updates both Flatpak and native preferences files.
- Inkscape rewrites its preferences on exit, so if it is open the change is deferred and applied as soon as it closes. The new theme is used on the next launch.
- The service is bound to `graphical-session.target`, so it starts only after the graphical session is ready.

Requirements: systemd (user session) with `graphical-session.target` activated by the desktop (GNOME, KDE Plasma 6, Sway and Hyprland with systemd integration), and `gdbus` (`libglib2.0-bin` / `glib2`). Color-scheme detection works with portal support (GNOME 42+, KDE Plasma 5.24+) or with `gsettings` / `kreadconfig`.

Not supported by the installer: systems without systemd (Alpine, Void) and window managers that do not activate `graphical-session.target` (plain i3 or Openbox). On those, run `autotheme/inkscape-autotheme` from the window manager's autostart instead.

```
./install.sh --theme
```

Or standalone:

```
./autotheme/install.sh
./autotheme/install.sh --uninstall
```

Check the service:

```
systemctl --user status inkscape-autotheme.service
journalctl --user -u inkscape-autotheme.service
```

## Repository layout

```
extensions/   .inx + .py files for the three extensions
autotheme/    theme sync daemon, systemd unit and installer
install.sh    Linux installer (native, Flatpak, Snap)
install.ps1   Windows installer
install.bat   Windows double-click wrapper
```

## License

MIT
