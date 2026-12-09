# Perf Overlay

**A minimal always-on-top performance overlay for Windows** — CPU / GPU / RAM usage at a glance, sitting quietly in the corner of your screen. No window frame, no background, no distractions.

[中文说明](README.zh-CN.md)

---

## What it looks like

```
CPU  6%      GPU  8%   44°
FPS  144     RAM  55%
```

That's it. A handful of numbers floating on your desktop. The window is fully transparent — only the text is rendered. Text colour switches between black and white automatically depending on what's behind it.

## Features

- **Truly transparent** — the window is colour-keyed away, nothing but glyphs remains
- **Auto-contrast text** — samples the screen behind itself every 2 seconds and flips between black and white (with hysteresis, so it won't flicker at the threshold)
- **GPU via NVML** — reads `nvml.dll` directly, no `nvidia-smi` subprocess spawning
- **Zero runtime dependencies** — ships as a single self-contained `.exe`
- **Silent autostart** — registers a scheduled task so it launches at logon with admin rights and *no UAC prompt*
- **FPS counter** — reads DXGI Present events through an embedded PresentMon (ETW), following whichever window has focus
- **Tray configurable** — font size, weight, colour mode, screen corner, show/hide
- ~1% CPU with FPS capture running

## Install

1. Download `PerfOverlaySetup.exe` from [Releases](../../releases)
2. Run it, approve the UAC prompt
3. Click **Install**

It will copy the program to `D:\Apps\PerfOverlay` (or `%LOCALAPPDATA%\Programs\PerfOverlay` if no `D:` drive exists), register the autostart task, add a Start Menu shortcut, and launch itself.

**Uninstall**: Settings → Apps → Installed apps → *Perf Overlay*, or run `uninstall.bat` in the install folder.

## Usage

| Action | Result |
| --- | --- |
| Hold and drag on the text | Move the overlay |
| Right-click the text | Hide / Quit |
| Right-click the tray icon | Font size, weight, colour mode, corner, show/hide, quit |

All settings persist to `config.json` next to the executable.

## How it works

A few things worth noting if you're reading the source:

- **Colour-keyed transparency.** `overrideredirect(True)` + `-transparentcolor "#010203"`. Note this is *not* `-alpha` — Tk calls `SetWindowLayeredAttributes` twice and the second call overwrites the first one's flags, so you can't have both.
- **Auto-contrast.** `BitBlt` grabs the screen rectangle the overlay occupies, samples ~900 pixels, takes the **median** luminance (text is only ~20% of the area, so the median is the background), then picks black or white.
- **Scheduled task instead of a manifest.** A `requireAdministrator` manifest would trigger UAC at every logon. A scheduled task with `RunLevel Highest` + `AtLogOn` starts silently. The program also reuses that path: when launched without admin, it fires `schtasks /run` and exits, letting the elevated instance take over.
- **Baseline alignment.** All text items use `anchor="sw"` at a shared baseline — mixing font sizes with `anchor="nw"` makes the smaller one hang lower.

## Known limitations

- **CPU temperature rarely works out of the box.** It relies on LibreHardwareMonitor's Ring0 driver. If Windows **Memory Integrity** (HVCI) is enabled — which it is by default on Windows 11 — the driver is blocked from loading and every sensor reads `None`. The code falls back to the ACPI thermal zone, but on most laptops that reports chassis temperature, not CPU core temperature (it doesn't move under load). Turn off *Windows Security → Device security → Core isolation → Memory integrity* and reboot to get real readings. The fallback chain is LHM → ACPI → PowerShell/WMI.
- **FPS only works for apps that present through DXGI** — games, most video players, browsers. Electron apps and other composited UIs never emit Present events and will show `-- fps`.
- **NVIDIA only** for GPU readings. AMD/Intel GPUs aren't implemented (would need ADL / IGCL).
- Developed and tested on Windows 11 24H2, 2560×1600 @150% scaling, Core Ultra 7 251HX + RTX 5060 Laptop. Other DPI settings should work but haven't been verified.

## Build from source

```bash
pip install pyinstaller psutil pythonnet pystray pillow

python -m PyInstaller --noconfirm PerfOverlay.spec
```

The output goes to `dist/PerfOverlay/`. Deploy the **whole folder** — `PerfOverlay.exe` and `_internal/` must sit side by side.

The build is **onedir on purpose.** A onefile build unpacks ~36 MB into `%TEMP%\_MEIxxxx` on every launch, and at shutdown the bootloader's hidden window has to delete that folder while `PresentMon` still holds files open — so Windows sits on "closing 1 app… PyInstaller Onefile Hidden Window" for a few seconds every single time. onedir has nothing to unpack, so shutdown is clean.

The `lib/` folder holds LibreHardwareMonitorLib plus its .NET Framework dependencies — needed for the CPU temperature path.

To rebuild the installer, build `setup.pyw` (onefile is fine here — it's a one-shot process) with `--name PerfOverlaySetup --add-data "PerfOverlay.exe;." --add-data "_internal;_internal"`.

## License

MIT
