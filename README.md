# LCARS Console

A live, Star Trek–style **LCARS** status display for your Linux desktop. It runs as a
**KDE Plasma live wallpaper** (or in any browser) and shows what your PC is doing in real time:
warp core = CPU, phaser array = GPU, cargo bays = drives, plus weather, alerts, the game
you're playing and what it's all costing you in electricity.

![LCARS Console on a 16:9 monitor](docs/screenshot-16x9.jpg)

It adapts to the screen: a two-row layout on regular 16:9 monitors and a single long
console on super-ultrawide (32:9) monitors.

![LCARS Console on a 32:9 monitor](docs/screenshot-32x9.jpg)

## Features

| Panel | Shows |
|---|---|
| **Warp Core** | CPU load as a pulsing core (faster when busy), temperature, clock speed, RAM |
| **Power Distribution** | GPU load, temperature, hotspot, VRAM and power draw, plus a 3-minute load graph |
| **Power cost** | Estimated wall power, cost per hour, today and this month (saved across restarts) |
| **Cargo Bays** | Every drive, found automatically, with how full it is |
| **Starbase Maintenance** | Pending system-image update (Fedora Atomic: Bazzite, Silverblue, Kinoite…), Flatpak updates, nearly full drives |
| **Main Viewscreen** | An animated starfield, or a slideshow from your own pictures folder |
| **Away Mission** | The game you're playing (Steam, Proton, Lutris, Heroic…), session time and its electricity cost |
| **Chronometer** | Stardate, clock, uptime ("time since last dock"), network speed |
| **Atmospheric Sensors** | Current weather and a 4-day forecast ([Open-Meteo](https://open-meteo.com/), free, no account) |
| **Shuttlebay** | GO / CAUTION / NO GO for heading outside (riding, cycling…), with your own limits |
| **Alerts** | **Yellow alert** for weather watches and advisories, **red alert** for warnings (US, via the National Weather Service) or when your CPU or GPU runs too hot |
| **Night Watch** | Fades to 30% brightness overnight; red alerts still come through at full brightness |

![Red alert](docs/screenshot-red-alert.jpg)

## Requirements

- Linux with **systemd** and **Python 3.9+** (no extra Python packages)
- **KDE Plasma 6** to use it as a wallpaper (any browser works for just viewing it)
- **Qt WebEngine** for the wallpaper plugin – the installer tells you if it's missing
- Sensors: AMD CPUs and GPUs report everything; Intel CPUs and NVIDIA GPUs (via `nvidia-smi`) are supported too

## Install

```bash
git clone https://github.com/ComDredd/lcars-console.git
cd lcars-console
bash install.sh
```

The installer creates your `config.json`, checks for Qt WebEngine, installs the bundled
HTML Wallpaper plugin and starts the helper as a user service that runs at every login.

Then:

1. Restart Plasma so it sees the plugin: `systemctl --user restart plasma-plasmashell`
2. Right-click the desktop → **Desktop and Wallpaper** → Wallpaper type **HTML Wallpaper** →
   the URL is already set to `http://127.0.0.1:8047` → **Apply**

You can also just open <http://127.0.0.1:8047> in a browser, or set it on only one of your monitors.

## Settings

Edit `config.json`, then run `systemctl --user restart lcars-console`.

| Setting | What it does |
|---|---|
| `units` | `"imperial"` (°F, mph) or `"metric"` (°C, km/h) |
| `location` | `name`, `latitude`, `longitude` for weather (find yours on any map site) |
| `weather_alerts` | US National Weather Service alerts (turns itself off outside the US) |
| `drives` | `"auto"`, or a list like `[{"label": "GAMES", "path": "/mnt/games"}]` |
| `viewscreen_folder` | Folder of pictures for the viewscreen; empty = starfield |
| `electricity.rate_per_kwh` | Your all-in price per kWh (supply + delivery + taxes – check your bill) |
| `electricity.monitors_w` | Add your monitors' watts if you want them counted |
| `electricity.*_w` | Tune the estimate for your hardware (or match it to a plug-in watt meter) |
| `shuttlebay` | `no_go_below`, `caution_below` (temperature), `max_wind`, `max_gust`, `max_precip` (%), or `"enabled": false` |
| `night` | `start` and `end` hour (24 h clock), `dim` (0.7 = 30% brightness), `enabled` |
| `red_alert` | CPU, GPU and GPU-hotspot temperatures (°C) that trigger red alert |

### About the power estimate
The GPU's own power sensor is used when available. The CPU is estimated from its load,
because Linux only lets administrators read actual CPU power. Add the rest of the system
and power-supply losses, and you get a good ballpark, not a meter reading.

## Handy URLs

- `http://127.0.0.1:8047/?sim=1` – simulated readings
- `?redalert=1` – red alert drill · `?alert=yellow` / `?alert=red` – weather alert preview · `?night=1` – night mode preview

## Uninstall

```bash
bash uninstall.sh
```

## Privacy

Everything runs on your computer. The helper only listens on `127.0.0.1`. The only outside
requests are to Open-Meteo for the forecast and to `api.weather.gov` for US alerts, and only
for the location you put in `config.json`.

## Credits & license

Created by **Com.Dredd** – MIT License (see `LICENSE`).
Bundled third-party pieces and their licenses are listed in `THIRD_PARTY.md`.

*Star Trek and related marks are trademarks of CBS Studios Inc. This is a non-commercial fan
project, not affiliated with or endorsed by CBS Studios or Paramount. No artwork from the shows
is included.*
