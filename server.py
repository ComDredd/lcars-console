#!/usr/bin/env python3
"""LCARS Console - helper service.

Serves the LCARS live wallpaper page plus small JSON feeds about this PC
(CPU, GPU, memory, drives, network, weather, running game, updates and an
electricity-cost estimate) on http://127.0.0.1:<port>.

It only listens on this computer; nothing is reachable from the network.
Settings live in config.json next to this file (copy config.example.json).

MIT License - Copyright (c) 2026 Com.Dredd
"""
import glob, json, os, re, shutil, subprocess, threading, time, urllib.error, urllib.request
from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler
from urllib.parse import unquote, urlencode

HERE = os.path.dirname(os.path.abspath(__file__))
ENERGY_FILE = os.path.expanduser("~/.local/state/lcars-console/energy.json")


# ---------------------------------------------------------------- settings
DEFAULTS = {
    "port": 8047,
    "units": "imperial",                       # "imperial" (°F, mph) or "metric" (°C, km/h)
    "location": {"name": "", "latitude": None, "longitude": None},
    "weather_alerts": True,                    # US National Weather Service alerts (US only)
    "drives": "auto",                          # "auto" or [{"label": "GAMES", "path": "/mnt/games"}]
    "viewscreen_folder": "",                   # folder of pictures for the viewscreen ("" = starfield)
    "viewscreen_seconds": 40,
    "electricity": {"rate_per_kwh": 0.15, "currency": "$", "monitors_w": 0, "base_w": 55,
                    "cpu_idle_w": 20, "cpu_max_w": 105, "gpu_max_w": 220,
                    "gpu_board_factor": 1.15, "psu_efficiency": 0.88},
    "shuttlebay": {"enabled": True, "no_go_below": 32, "caution_below": 40,
                   "max_wind": 25, "max_gust": 35, "max_precip": 40},
    "night": {"enabled": True, "start": 23, "end": 7, "dim": 0.7},
    "red_alert": {"cpu_temp": 85, "gpu_temp": 88, "gpu_hotspot": 100},
}


def merge(base, extra):
    out = dict(base)
    for k, v in (extra or {}).items():
        out[k] = merge(base[k], v) if isinstance(base.get(k), dict) and isinstance(v, dict) else v
    return out


def load_config():
    for name in ("config.json", "config.example.json"):
        path = os.path.join(HERE, name)
        if os.path.exists(path):
            try:
                with open(path) as f:
                    return merge(DEFAULTS, json.load(f)), name
            except (OSError, ValueError) as e:
                print("LCARS Console: could not read %s: %s" % (name, e))
    return DEFAULTS, None


CFG, CFG_FILE = load_config()
PORT = int(os.environ.get("LCARS_PORT", CFG["port"]))
SHIPS_DIR = os.path.expanduser(os.environ.get("LCARS_SHIPS", CFG["viewscreen_folder"] or ""))
METRIC = CFG["units"] == "metric"


# ---------------------------------------------------------------- helpers
def read(path, default=None):
    try:
        with open(path) as f:
            return f.read().strip()
    except OSError:
        return default


def hwmon(*names):
    for d in sorted(glob.glob("/sys/class/hwmon/hwmon*")):
        if read(d + "/name") in names:
            return d
    return None


def run(cmd, timeout=60):
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout).stdout
    except Exception:
        return None


# ---------------------------------------------------------------- drives
REAL_FS = {"ext2", "ext3", "ext4", "btrfs", "xfs", "f2fs", "zfs", "bcachefs", "jfs", "reiserfs",
           "ntfs", "ntfs3", "fuseblk", "vfat", "exfat", "hfsplus"}
SKIP_PREFIX = ("/boot", "/efi", "/snap", "/var/lib", "/var/log", "/var/cache", "/var/tmp", "/tmp",
               "/proc", "/sys", "/dev", "/run/user", "/usr", "/opt", "/srv", "/root",
               "/sysroot", "/var/home", "/home/", "/.snapshots")


def auto_drives(text=None):
    seen, out = set(), []
    try:
        lines = (text if text is not None else open("/proc/mounts").read()).splitlines()
    except OSError:
        return [("SYSTEM", "/")]
    mounts = []
    for line in lines:
        parts = line.split()
        if len(parts) < 3:
            continue
        src, mnt, fs = parts[0], parts[1].replace("\\040", " "), parts[2]
        if fs not in REAL_FS or not src.startswith("/dev/"):
            continue
        mounts.append((src, mnt))
    # the system drive first: "/" normally, "/var" on image-based systems (Bazzite, Silverblue...)
    for src, mnt in mounts:
        if mnt in ("/", "/var") and src not in seen:
            seen.add(src)
            out.append(("SYSTEM", mnt))
    for src, mnt in mounts:
        if src in seen or mnt in ("/", "/var") or mnt.startswith(SKIP_PREFIX) or mnt == "/home":
            if mnt == "/home" and src not in seen:      # separate /home partition
                seen.add(src)
                out.append(("HOME", mnt))
            continue
        seen.add(src)
        out.append((os.path.basename(mnt.rstrip("/")).upper() or mnt, mnt))
    if not out:
        out.append(("SYSTEM", "/"))
    return out[:8]


def drive_list():
    d = CFG["drives"]
    if isinstance(d, list):
        return [(x.get("label", x["path"]).upper(), os.path.expanduser(x["path"])) for x in d]
    return auto_drives()


# ---------------------------------------------------------------- electricity
class Energy:
    def __init__(self):
        self.s = {"day": "", "day_wh": 0.0, "month": "", "month_wh": 0.0, "total_wh": 0.0}
        try:
            with open(ENERGY_FILE) as f:
                self.s.update(json.load(f))
        except (OSError, ValueError):
            pass
        self._last_save = 0

    def add(self, watts, dt):
        day, month = time.strftime("%Y-%m-%d"), time.strftime("%Y-%m")
        if self.s["day"] != day:
            self.s["day"], self.s["day_wh"] = day, 0.0
        if self.s["month"] != month:
            self.s["month"], self.s["month_wh"] = month, 0.0
        wh = watts * dt / 3600
        self.s["day_wh"] += wh
        self.s["month_wh"] += wh
        self.s["total_wh"] += wh
        if time.time() - self._last_save > 60:
            self.save()

    def save(self):
        try:
            os.makedirs(os.path.dirname(ENERGY_FILE), exist_ok=True)
            tmp = ENERGY_FILE + ".tmp"
            with open(tmp, "w") as f:
                json.dump(self.s, f)
            os.replace(tmp, ENERGY_FILE)
            self._last_save = time.time()
        except OSError:
            pass


energy = Energy()
EL = CFG["electricity"]


def estimate_watts(cpu, gpu):
    cpu_w = EL["cpu_idle_w"] + (cpu.get("load", 0) / 100) * (EL["cpu_max_w"] - EL["cpu_idle_w"])
    if gpu and gpu.get("watts") is not None:
        gpu_w = gpu["watts"] * EL["gpu_board_factor"]
    elif gpu:
        gpu_w = 15 + gpu.get("load", 0) / 100 * (EL["gpu_max_w"] - 15)
    else:
        gpu_w = 0
    return (EL["base_w"] + cpu_w + gpu_w) / EL["psu_efficiency"] + EL["monitors_w"]


# ---------------------------------------------------------------- sensors
class Sampler:
    def __init__(self):
        self.data = {}
        self._cpu = None
        self._net = None
        self.cpu_hw = hwmon("k10temp", "zenpower", "coretemp", "cpu_thermal", "acpitz")
        self.gpu = None
        for d in sorted(glob.glob("/sys/class/drm/card*/device")):
            if os.path.exists(d + "/gpu_busy_percent"):          # AMD
                self.gpu = d
                break
        self.gpu_hw = None
        if self.gpu:
            hw = glob.glob(self.gpu + "/hwmon/hwmon*")
            self.gpu_hw = hw[0] if hw else None
        self.nvidia = (not self.gpu) and shutil.which("nvidia-smi")
        self._nv, self._nv_t = None, 0

    def cpu(self):
        vals = list(map(int, read("/proc/stat", "").splitlines()[0].split()[1:]))
        idle, total = vals[3] + vals[4], sum(vals)
        load = 0.0
        if self._cpu:
            di, dt = idle - self._cpu[0], total - self._cpu[1]
            load = 100.0 * (1 - di / dt) if dt else 0.0
        self._cpu = (idle, total)
        temp = None
        if self.cpu_hw:
            t = read(self.cpu_hw + "/temp1_input")
            temp = int(t) / 1000 if t else None
        freqs = [int(read(f, "0")) for f in glob.glob(
            "/sys/devices/system/cpu/cpu[0-9]*/cpufreq/scaling_cur_freq")]
        mhz = sum(freqs) / len(freqs) / 1000 if freqs else None
        return {"load": round(load, 1), "temp": temp, "mhz": mhz, "cores": os.cpu_count()}

    def gpu_stats(self):
        if self.gpu:
            g = {"load": int(read(self.gpu + "/gpu_busy_percent", "0"))}
            used, total = read(self.gpu + "/mem_info_vram_used"), read(self.gpu + "/mem_info_vram_total")
            if used and total:
                g["vram_used"], g["vram_total"] = int(used), int(total)
            if self.gpu_hw:
                for key, fname in (("temp", "temp1_input"), ("hotspot", "temp2_input")):
                    v = read(self.gpu_hw + "/" + fname)
                    if v:
                        g[key] = int(v) / 1000
                p = read(self.gpu_hw + "/power1_average") or read(self.gpu_hw + "/power1_input")
                if p:
                    g["watts"] = int(p) / 1e6
            return g
        if self.nvidia:
            if time.time() - self._nv_t > 2:                      # nvidia-smi is slow-ish; every 2 s
                out = run(["nvidia-smi", "--query-gpu=utilization.gpu,temperature.gpu,memory.used,"
                           "memory.total,power.draw", "--format=csv,noheader,nounits"], 5)
                self._nv_t = time.time()
                if out:
                    try:
                        f = [x.strip() for x in out.splitlines()[0].split(",")]
                        num = lambda x: float(x) if x and x[0].isdigit() else None
                        self._nv = {"load": num(f[0]) or 0, "temp": num(f[1]),
                                    "vram_used": (num(f[2]) or 0) * 1048576,
                                    "vram_total": (num(f[3]) or 0) * 1048576, "watts": num(f[4])}
                    except (IndexError, ValueError):
                        pass
            return self._nv
        return None

    def mem(self):
        info = {}
        for line in read("/proc/meminfo", "").splitlines():
            k, v = line.split(":", 1)
            info[k] = int(v.split()[0]) * 1024
        return {"total": info.get("MemTotal", 0),
                "used": info.get("MemTotal", 0) - info.get("MemAvailable", 0)}

    def drives(self):
        out = []
        for label, path in drive_list():
            try:
                s = os.statvfs(path)
                total, free = s.f_blocks * s.f_frsize, s.f_bavail * s.f_frsize
                if total:
                    out.append({"label": label, "total": total, "used": total - free})
            except OSError:
                pass
        return out

    def net(self):
        rx = tx = 0
        for line in read("/proc/net/dev", "").splitlines()[2:]:
            name, rest = line.split(":", 1)
            if name.strip() == "lo":
                continue
            f = rest.split()
            rx += int(f[0]); tx += int(f[8])
        now = time.time()
        rate = {"rx": 0, "tx": 0}
        if self._net:
            dt = now - self._net[2]
            rate = {"rx": (rx - self._net[0]) / dt, "tx": (tx - self._net[1]) / dt}
        self._net = (rx, tx, now)
        return rate

    def loop(self):
        last = time.time()
        while True:
            try:
                cpu, gpu = self.cpu(), self.gpu_stats()
                watts = estimate_watts(cpu, gpu)
                now = time.time()
                energy.add(watts, min(now - last, 5))
                last = now
                rate = EL["rate_per_kwh"]
                self.data = {
                    "time": now, "cpu": cpu, "gpu": gpu, "mem": self.mem(),
                    "drives": self.drives(), "net": self.net(),
                    "uptime": float(read("/proc/uptime", "0 0").split()[0]),
                    "power": {"watts": round(watts), "rate": rate, "currency": EL["currency"],
                              "hour": watts / 1000 * rate,
                              "today": energy.s["day_wh"] / 1000 * rate,
                              "month": energy.s["month_wh"] / 1000 * rate,
                              "monitors": EL["monitors_w"]},
                }
            except Exception as e:                        # keep serving even if one reading fails
                self.data["error"] = str(e)
            time.sleep(1)


sampler = Sampler()


# ---------------------------------------------------------------- weather (Open-Meteo, free)
LOC = CFG["location"]
weather = {"place": (LOC.get("name") or "").upper(), "data": None, "updated": 0, "error": None}


def weather_loop():
    if LOC.get("latitude") is None or LOC.get("longitude") is None:
        weather["error"] = "Set your location in config.json"
        return
    q = {"latitude": LOC["latitude"], "longitude": LOC["longitude"], "timezone": "auto", "forecast_days": 4,
         "current": "temperature_2m,apparent_temperature,relative_humidity_2m,weather_code,"
                    "wind_speed_10m,wind_direction_10m,wind_gusts_10m,is_day",
         "daily": "weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max",
         "temperature_unit": "celsius" if METRIC else "fahrenheit",
         "wind_speed_unit": "kmh" if METRIC else "mph"}
    url = "https://api.open-meteo.com/v1/forecast?" + urlencode(q)
    while True:
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "LCARS-Console"})
            with urllib.request.urlopen(req, timeout=20) as r:
                weather["data"] = json.load(r)
            weather["updated"], weather["error"] = time.time(), None
            time.sleep(600)
        except Exception as e:
            weather["error"] = str(e)
            time.sleep(60)


# ---------------------------------------------------------------- weather alerts (US NWS, free)
alerts = {"items": [], "updated": 0, "error": None}


def stale_alerts():
    """If the weather service can't be reached for 30 minutes, drop old alerts so they don't stick."""
    if alerts["items"] and time.time() - alerts["updated"] > 1800:
        alerts["items"] = []


def alerts_loop():
    if not CFG["weather_alerts"] or LOC.get("latitude") is None:
        return
    url = "https://api.weather.gov/alerts/active?point={:.4f},{:.4f}".format(LOC["latitude"], LOC["longitude"])
    while True:
        try:
            req = urllib.request.Request(url, headers={
                "User-Agent": "LCARS-Console (personal desktop display)", "Accept": "application/geo+json"})
            with urllib.request.urlopen(req, timeout=20) as r:
                data = json.load(r)
            now = time.strftime("%Y-%m-%dT%H:%M:%S+00:00", time.gmtime())
            items = []
            for p in (f.get("properties", {}) for f in data.get("features", [])):
                if p.get("status", "Actual") != "Actual" or p.get("messageType") == "Cancel":
                    continue                              # skip tests, exercises and cancellations
                end = p.get("ends") or p.get("expires")   # "ends" = when the hazard stops
                items.append({"event": p.get("event", ""), "severity": p.get("severity", ""),
                              "headline": p.get("headline", ""), "expires": end})
            alerts["items"] = items
            alerts["updated"], alerts["error"] = time.time(), None
            time.sleep(300)
        except urllib.error.HTTPError as e:
            alerts["error"] = "Weather alerts unavailable here (US only): %s" % e.code
            stale_alerts()
            if e.code in (400, 404):
                return                                    # outside the US - stop asking
            time.sleep(300)
        except Exception as e:
            alerts["error"] = str(e)
            stale_alerts()
            time.sleep(120)


# ---------------------------------------------------------------- away mission (running game)
STEAM_ROOTS = [os.path.expanduser(p) for p in (
    "~/.local/share/Steam", "~/.steam/steam", "~/.var/app/com.valvesoftware.Steam/.local/share/Steam")]
NOT_GAMES = ("proton", "steam linux runtime", "steamworks", "steamvr")
IGNORE_EXE = {"steam.exe", "explorer.exe", "services.exe", "winedevice.exe", "plugplay.exe", "rpcss.exe",
              "svchost.exe", "conhost.exe", "start.exe", "tabtip.exe", "steamwebhelper.exe", "wineboot.exe",
              "winemenubuilder.exe", "rundll32.exe", "cmd.exe", "iexplore.exe", "crashpad_handler.exe",
              "easyanticheat.exe", "unitycrashhandler64.exe", "unitycrashhandler32.exe"}
_names = {}


def steam_libraries():
    libs = set()
    for root in STEAM_ROOTS:
        for m in re.finditer(r'"path"\s+"([^"]+)"', read(os.path.join(root, "steamapps", "libraryfolders.vdf"), "")):
            libs.add(m.group(1))
        if os.path.isdir(os.path.join(root, "steamapps")):
            libs.add(root)
    return libs


def steam_name(appid):
    if appid not in _names:
        name = None
        for lib in steam_libraries():
            m = re.search(r'"name"\s+"([^"]+)"', read(os.path.join(lib, "steamapps", "appmanifest_%s.acf" % appid), ""))
            if m:
                name = m.group(1)
                break
        _names[appid] = name
    return _names[appid]


def detect_game():
    found = {}
    for pid in os.listdir("/proc"):
        if not pid.isdigit():
            continue
        try:
            with open("/proc/%s/environ" % pid, "rb") as f:
                env = f.read().split(b"\0")
        except OSError:
            continue
        ids = {}
        for kv in env:
            if kv.startswith(b"SteamAppId=") or kv.startswith(b"SteamGameId="):
                k, v = kv.decode(errors="ignore").split("=", 1)
                ids[k] = v
        appid = ids.get("SteamAppId") or ids.get("SteamGameId")
        if appid and appid not in ("0", "769"):
            name = steam_name(appid)
            if name and not name.lower().startswith(NOT_GAMES):
                found[name] = found.get(name, 0) + 1
                continue
        try:                                              # non-Steam Windows games (Lutris, Heroic, Bottles...)
            with open("/proc/%s/cmdline" % pid, "rb") as f:
                arg0 = f.read().split(b"\0")[0].decode(errors="ignore")
        except OSError:
            continue
        exe = re.split(r"[\\/]", arg0)[-1]
        if exe.lower().endswith(".exe") and exe.lower() not in IGNORE_EXE:
            found[exe[:-4]] = found.get(exe[:-4], 0) + 1
    return max(found, key=found.get) if found else None


game = {"name": None, "since": None, "last": None, "cost": None}
_mission_wh = 0.0


def game_loop():
    global _mission_wh
    while True:
        try:
            name = detect_game()
            if name != game["name"]:
                if game["name"] and game["since"]:
                    game["last"] = {"name": game["name"], "seconds": time.time() - game["since"],
                                    "ended": time.time(), "cost": game["cost"]}
                game["name"], game["since"] = name, (time.time() if name else None)
                _mission_wh = energy.s["total_wh"]
            game["cost"] = ((energy.s["total_wh"] - _mission_wh) / 1000 * EL["rate_per_kwh"]) if game["name"] else None
        except Exception:
            pass
        time.sleep(5)


# ---------------------------------------------------------------- starbase maintenance (updates)
maint = {"os": None, "os_version": None, "apps": None, "checked": 0}


def maint_loop():
    while True:
        if shutil.which("rpm-ostree"):                    # Fedora Atomic: Bazzite, Silverblue, Kinoite...
            out = run(["rpm-ostree", "status", "--json"], 60)
            try:
                deps = json.loads(out).get("deployments", []) if out else []
                booted = [d for d in deps if d.get("booted")]
                maint["os"] = "staged" if any(d.get("staged") for d in deps) else "current"
                maint["os_version"] = booted[0].get("version") if booted else None
            except ValueError:
                maint["os"] = None
        else:
            maint["os"] = "untracked"
        if shutil.which("flatpak"):
            out = run(["flatpak", "remote-ls", "--updates", "--columns=application"], 240)
            if out is not None:
                maint["apps"] = len([l for l in out.splitlines()
                                     if l.strip() and not l.lower().startswith("application")])
        maint["checked"] = time.time()
        time.sleep(1800)


# ---------------------------------------------------------------- web server
def page_config():
    return {k: CFG[k] for k in ("units", "shuttlebay", "night", "red_alert", "viewscreen_seconds")} | {
        "currency": EL["currency"], "place": weather["place"], "config_file": CFG_FILE}


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *a, **kw):
        super().__init__(*a, directory=os.path.join(HERE, "web"), **kw)

    def log_message(self, *a):
        pass

    def send_json(self, obj):
        body = json.dumps(obj).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        path = unquote(self.path.split("?")[0])
        feeds = {"/stats.json": lambda: sampler.data, "/weather.json": lambda: weather,
                 "/alerts.json": lambda: alerts, "/maint.json": lambda: maint,
                 "/game.json": lambda: {**game, "now": time.time()}, "/config.json": page_config}
        if path in feeds:
            return self.send_json(feeds[path]())
        if path == "/ships.json":
            try:
                files = sorted(f for f in os.listdir(SHIPS_DIR)
                               if f.lower().endswith((".jpg", ".jpeg", ".png", ".webp")))
            except OSError:
                files = []
            return self.send_json(files)
        if path.startswith("/ships/"):
            full = os.path.join(SHIPS_DIR, os.path.basename(path[len("/ships/"):]))
            if SHIPS_DIR and os.path.isfile(full):
                with open(full, "rb") as f:
                    body = f.read()
                ext = full.lower().rsplit(".", 1)[-1]
                self.send_response(200)
                self.send_header("Content-Type", {"png": "image/png", "webp": "image/webp"}.get(ext, "image/jpeg"))
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(body)
                return
            return self.send_error(404)
        return super().do_GET()


if __name__ == "__main__":
    for target in (sampler.loop, weather_loop, alerts_loop, game_loop, maint_loop):
        threading.Thread(target=target, daemon=True).start()
    print("LCARS Console running on http://127.0.0.1:%d (settings: %s)" % (PORT, CFG_FILE or "defaults"))
    ThreadingHTTPServer(("127.0.0.1", PORT), Handler).serve_forever()
