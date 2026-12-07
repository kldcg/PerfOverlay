# -*- coding: utf-8 -*-
"""
性能叠加层 —— 右上角常驻小卡片
显示：CPU 占用 / CPU 温度 / GPU 占用 / GPU 温度 / 内存占用

CPU 温度来自 ACPI 热区（需要管理员权限），拿不到就显示 --
GPU 数据直连 nvml.dll，不走 nvidia-smi 子进程
"""
import collections
import ctypes
import ctypes.wintypes as wt
import json
import math
import os
import subprocess
import sys
import threading
import time
import traceback

import tkinter as tk
import tkinter.font as tkfont

if getattr(sys, "frozen", False):
    APP_DIR = os.path.dirname(os.path.abspath(sys.executable))
else:
    APP_DIR = os.path.dirname(os.path.abspath(__file__))
CONFIG_PATH = os.path.join(APP_DIR, "config.json")
LOG_PATH = os.path.join(APP_DIR, "overlay.log")


def single_instance():
    """已有实例在跑就直接退出，避免叠出多张卡片"""
    if os.environ.get("PERF_NO_ELEVATE"):
        return True
    try:
        k32 = ctypes.windll.kernel32
        k32.CreateMutexW(None, False, "Local\\PerfOverlayByAyan")
        ERROR_ALREADY_EXISTS = 183
        return k32.GetLastError() != ERROR_ALREADY_EXISTS
    except Exception:
        return True


TASK_NAME = "PerfOverlay"
CREATE_NO_WINDOW = 0x08000000


def ensure_elevated():
    """非管理员时，借已注册的计划任务以最高权限重启自己（不弹 UAC）"""
    if os.environ.get("PERF_NO_ELEVATE"):
        return False
    marker = os.path.join(APP_DIR, ".elevate_try")
    try:
        # 5 秒内已经试过就别再试，防止计划任务权限没配好时无限重启
        if os.path.exists(marker) and time.time() - os.path.getmtime(marker) < 5:
            return False
        q = subprocess.run(["schtasks", "/query", "/tn", TASK_NAME],
                           capture_output=True, creationflags=CREATE_NO_WINDOW)
        if q.returncode != 0:
            return False
        with open(marker, "w") as f:
            f.write(str(time.time()))
        subprocess.run(["schtasks", "/run", "/tn", TASK_NAME],
                       capture_output=True, creationflags=CREATE_NO_WINDOW)
        return True
    except Exception:
        return False

# ---------- 日志 ----------
def log(msg):
    try:
        line = time.strftime("%m-%d %H:%M:%S ") + str(msg) + "\n"
        with open(LOG_PATH, "a", encoding="utf-8") as f:
            f.write(line)
        if os.path.getsize(LOG_PATH) > 200_000:
            with open(LOG_PATH, "r", encoding="utf-8", errors="ignore") as f:
                keep = f.readlines()[-500:]
            with open(LOG_PATH, "w", encoding="utf-8") as f:
                f.writelines(keep)
    except Exception:
        pass


# ---------- DPI ----------
def enable_dpi():
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)   # per-monitor v1
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass


enable_dpi()
try:
    DPI = ctypes.windll.user32.GetDpiForSystem() or 96
except Exception:
    DPI = 96
S = DPI / 96.0


def px(v):
    return int(round(v * S))


# ---------- 配色 ----------
BG          = "#010203"      # 色键：这个颜色会被整片抠成透明
TRACK       = "#232A33"
TEXT        = "#000000"
TEXT_DIM    = "#1C1C1C"
ACCENT      = "#3AD6C6"
WARN        = "#C2410C"
BAD         = "#B91C1C"
BORDER      = "#2C343E"
SHADOW      = "#000000"

# CPU 核心温度在这台机器上读不到（HVCI 拦驱动），先关掉采样
CPU_TEMP_ENABLED = False

METRICS = [
    # key,  标签,  右边单位类型
    ("cpu", "CPU"),
    ("gpu", "GPU"),
    ("ram", "RAM"),
]

ADMIN = False
try:
    ADMIN = bool(ctypes.windll.shell32.IsUserAnAdmin())
except Exception:
    pass


# ---------- 硬件采集 ----------
class NvUtil(ctypes.Structure):
    _fields_ = [("gpu", ctypes.c_uint), ("memory", ctypes.c_uint)]


class NvMem(ctypes.Structure):
    _fields_ = [("total", ctypes.c_ulonglong),
                ("free", ctypes.c_ulonglong),
                ("used", ctypes.c_ulonglong)]


def lib_dir():
    if getattr(sys, "frozen", False):
        base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(sys.executable)))
        return os.path.join(base, "lib")
    return os.path.join(APP_DIR, "lib")


class Hardware:
    def __init__(self):
        self.nv = None
        self.handle = ctypes.c_void_p()
        self.gpu_name = ""
        self.wmi_searcher = None
        self.wmi_mode = None
        self.wmi_err = ""
        self.zones = []          # 最近一次读到的所有热区 [(name, c)]
        self.lhm = None
        self.lhm_err = ""
        self._init_nvml()
        if CPU_TEMP_ENABLED:
            self._init_lhm()
            self._init_wmi()

    # ---- GPU ----
    def _init_nvml(self):
        try:
            nv = ctypes.WinDLL("nvml.dll")
            if nv.nvmlInit_v2() != 0:
                raise RuntimeError("nvmlInit_v2 返回非 0")
            nv.nvmlDeviceGetHandleByIndex_v2.argtypes = [ctypes.c_uint, ctypes.POINTER(ctypes.c_void_p)]
            nv.nvmlDeviceGetName.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_uint]
            nv.nvmlDeviceGetUtilizationRates.argtypes = [ctypes.c_void_p, ctypes.POINTER(NvUtil)]
            nv.nvmlDeviceGetTemperature.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.POINTER(ctypes.c_uint)]
            nv.nvmlDeviceGetMemoryInfo.argtypes = [ctypes.c_void_p, ctypes.POINTER(NvMem)]
            if nv.nvmlDeviceGetHandleByIndex_v2(0, ctypes.byref(self.handle)) != 0:
                raise RuntimeError("拿不到 GPU 句柄")
            buf = ctypes.create_string_buffer(96)
            nv.nvmlDeviceGetName(self.handle, buf, 96)
            self.gpu_name = buf.value.decode("utf-8", "ignore")
            self.nv = nv
            log("NVML OK: " + self.gpu_name)
        except Exception as e:
            self.nv = None
            log("NVML 失败: " + repr(e))

    def gpu(self):
        """返回 (占用%, 温度, 显存已用GB, 显存总量GB)"""
        if not self.nv:
            return None
        try:
            u = NvUtil()
            if self.nv.nvmlDeviceGetUtilizationRates(self.handle, ctypes.byref(u)) != 0:
                return None
            t = ctypes.c_uint()
            temp = None
            if self.nv.nvmlDeviceGetTemperature(self.handle, 0, ctypes.byref(t)) == 0:
                temp = int(t.value)
            m = NvMem()
            mu = mt_ = None
            if self.nv.nvmlDeviceGetMemoryInfo(self.handle, ctypes.byref(m)) == 0:
                mu = m.used / 1073741824.0
                mt_ = m.total / 1073741824.0
            return (int(u.gpu), temp, mu, mt_)
        except Exception:
            return None

    # ---- CPU 温度：LHM 优先 ----
    def _init_lhm(self):
        if not ADMIN:
            self.lhm_err = "非管理员"
            return
        try:
            lib = lib_dir()
            if lib not in sys.path:
                sys.path.insert(0, lib)
            try:
                os.add_dll_directory(lib)
            except Exception:
                pass
            import clr
            clr.AddReference(os.path.join(lib, "LibreHardwareMonitorLib.dll"))
            from LibreHardwareMonitor.Hardware import Computer
            c = Computer()
            c.IsCpuEnabled = True
            c.Open()
            self.lhm = c
            log("LHM 已打开")
        except Exception as e:
            self.lhm_err = repr(e)[:200]
            log("LHM 失败: " + self.lhm_err)

    def _lhm_temp(self):
        try:
            vals = []
            for hw in self.lhm.Hardware:
                hw.Update()
                for s in hw.Sensors:
                    nm = str(s.Name)
                    if str(s.SensorType) != "Temperature":
                        continue
                    if s.Value is None or "Distance" in nm:
                        continue
                    vals.append((nm, float(s.Value)))
            if not vals:
                return None
            for nm, v in vals:
                if "Package" in nm:
                    return round(v, 1)
            return round(max(v for _, v in vals), 1)
        except Exception as e:
            self.lhm_err = repr(e)[:160]
            return None

    # ---- CPU 温度：ACPI 兜底 ----
    def _init_wmi(self):
        self.wmi_mode = None
        if not ADMIN:
            # 非管理员也要确认打包里带没带 pythonnet，便于诊断
            try:
                import clr
                clr.AddReference("System.Management")
                log("WMI 温度: 非管理员（pythonnet 可用，但无权限读 ACPI）")
            except Exception as e:
                log("WMI 温度: 非管理员，且 pythonnet 不可用: " + repr(e)[:140])
            self.wmi_err = "非管理员"
            return
        try:
            import clr
            clr.AddReference("System.Management")
            from System.Management import ManagementObjectSearcher
            self.wmi_searcher = ManagementObjectSearcher(
                "root\\wmi", "SELECT * FROM MSAcpi_ThermalZoneTemperature")
            self.wmi_mode = "net"
            log("WMI 温度: pythonnet 就绪")
            return
        except Exception as e:
            log("pythonnet 不可用，改用 PowerShell 后端: " + repr(e)[:160])
        self.wmi_mode = "ps"
        self.wmi_err = ""

    def _temp_via_ps(self):
        cmd = ("Get-CimInstance -Namespace root/wmi -ClassName MSAcpi_ThermalZoneTemperature "
               "-ErrorAction Stop | ForEach-Object { $_.CurrentTemperature }")
        r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", cmd],
                           capture_output=True, timeout=20, creationflags=CREATE_NO_WINDOW)
        out = r.stdout.decode("utf-8", "ignore")
        vals = []
        for tok in out.split():
            try:
                c = float(tok) / 10.0 - 273.15
            except ValueError:
                continue
            if -20 <= c <= 125:
                vals.append(round(c, 1))
        self.zones = [("ps", v) for v in vals]
        return max(vals) if vals else None

    def cpu_temp(self):
        if self.lhm:
            v = self._lhm_temp()
            if v is not None:
                return v
        if not self.wmi_mode:
            return None
        if self.wmi_mode == "ps":
            try:
                return self._temp_via_ps()
            except Exception as e:
                self.wmi_err = repr(e)[:160]
                return None
        try:
            zones = []
            for o in self.wmi_searcher.Get():
                try:
                    raw = float(o["CurrentTemperature"])
                    name = str(o["InstanceName"])
                except Exception:
                    continue
                c = raw / 10.0 - 273.15
                if -20 <= c <= 125:
                    zones.append((name, round(c, 1)))
            self.zones = zones
            if not zones:
                return None
            return max(c for _, c in zones)
        except Exception as e:
            self.wmi_err = repr(e)[:200]
            if self.wmi_mode == "net":
                log("pythonnet 查询失败，降级到 PowerShell: " + self.wmi_err[:120])
                self.wmi_mode = "ps"
            return None


class Sampler(threading.Thread):
    """后台采样：占用每 0.5s，温度每 2s"""
    daemon = True

    def __init__(self, hw):
        super().__init__()
        self.hw = hw
        self.data = {"cpu": None, "cpu_t": None, "gpu": None, "gpu_t": None,
                     "gpu_mem": None, "ram": None, "ram_used": None, "ram_total": None}
        self._stop = threading.Event()

    def run(self):
        import psutil
        psutil.cpu_percent(None)
        last_temp = 0.0
        while not self._stop.is_set():
            try:
                d = self.data
                d["cpu"] = psutil.cpu_percent(None)
                vm = psutil.virtual_memory()
                d["ram"] = vm.percent
                d["ram_used"] = vm.used / 1073741824.0
                d["ram_total"] = vm.total / 1073741824.0

                g = self.hw.gpu()
                if g:
                    d["gpu"], d["gpu_t"], d["gpu_mem"], _ = g

                if CPU_TEMP_ENABLED:
                    now = time.time()
                    temp_interval = 2.0 if self.hw.lhm else (5.0 if self.hw.wmi_mode == "ps" else 2.0)
                    if now - last_temp >= temp_interval:
                        last_temp = now
                        d["cpu_t"] = self.hw.cpu_temp()
            except Exception:
                log("采样异常: " + traceback.format_exc(limit=2))
            self._stop.wait(0.5)


# ---------- 圆角窗口 ----------
def round_window(hwnd, w, h, radius):
    try:
        rgn = ctypes.windll.gdi32.CreateRoundRectRgn(0, 0, w + 1, h + 1, radius * 2, radius * 2)
        ctypes.windll.user32.SetWindowRgn(hwnd, rgn, True)
    except Exception:
        pass


def get_root_hwnd(root):
    try:
        GA_ROOT = 2
        return ctypes.windll.user32.GetAncestor(root.winfo_id(), GA_ROOT)
    except Exception:
        return 0


class _BIH(ctypes.Structure):
    _fields_ = [("biSize", wt.DWORD), ("biWidth", wt.LONG), ("biHeight", wt.LONG),
                ("biPlanes", wt.WORD), ("biBitCount", wt.WORD), ("biCompression", wt.DWORD),
                ("biSizeImage", wt.DWORD), ("biXPelsPerMeter", wt.LONG),
                ("biYPelsPerMeter", wt.LONG), ("biClrUsed", wt.DWORD),
                ("biClrImportant", wt.DWORD)]


def screen_brightness(x, y, w, h):
    """截取窗口所在区域，返回背景亮度中位数（0-255）。文字占比小，不影响中位数。"""
    try:
        user32 = ctypes.windll.user32
        gdi32 = ctypes.windll.gdi32
        sw, sh = user32.GetSystemMetrics(0), user32.GetSystemMetrics(1)
        x = max(0, min(x, sw - 8))
        y = max(0, min(y, sh - 8))
        w = max(8, min(w, sw - x))
        h = max(8, min(h, sh - y))

        hdc = user32.GetDC(0)
        mdc = gdi32.CreateCompatibleDC(hdc)
        bmp = gdi32.CreateCompatibleBitmap(hdc, w, h)
        old = gdi32.SelectObject(mdc, bmp)
        gdi32.BitBlt(mdc, 0, 0, w, h, hdc, x, y, 0x00CC0020)

        bi = _BIH()
        bi.biSize = ctypes.sizeof(_BIH)
        bi.biWidth = w
        bi.biHeight = -h
        bi.biPlanes = 1
        bi.biBitCount = 32
        bi.biCompression = 0
        buf = ctypes.create_string_buffer(w * h * 4)
        gdi32.GetDIBits(mdc, bmp, 0, h, buf, ctypes.byref(bi), 0)

        gdi32.SelectObject(mdc, old)
        gdi32.DeleteObject(bmp)
        gdi32.DeleteDC(mdc)
        user32.ReleaseDC(0, hdc)

        data = buf.raw
        total = w * h
        step = max(1, total // 900) * 4
        lum = []
        for i in range(0, total * 4 - 4, step):
            b = data[i]
            g = data[i + 1]
            r = data[i + 2]
            lum.append((r * 299 + g * 587 + b * 114) // 1000)
        if not lum:
            return -1
        lum.sort()
        return lum[len(lum) // 2]
    except Exception:
        return -1


def foreground_pid():
    try:
        u = ctypes.windll.user32
        h = u.GetForegroundWindow()
        if not h:
            return 0
        pid = wt.DWORD()
        u.GetWindowThreadProcessId(h, ctypes.byref(pid))
        return pid.value
    except Exception:
        return 0


def presentmon_path():
    if getattr(sys, "frozen", False):
        return os.path.join(getattr(sys, "_MEIPASS", APP_DIR), "PresentMon.exe")
    return os.path.join(APP_DIR, "PresentMon.exe")


class FpsSampler:
    """用 PresentMon 的 ETW 会话读 Present 间隔，换算成前台进程的帧率"""

    def __init__(self):
        self.err = ""
        self.samples = {}
        self._stop = threading.Event()
        self._proc = None
        self._lock = threading.Lock()

    def start(self):
        p = presentmon_path()
        if not os.path.exists(p):
            self.err = "缺少 PresentMon.exe"
            log("FPS: " + self.err)
            return
        threading.Thread(target=self._loop, daemon=True).start()
        log("FPS 采集已启动")

    def stop(self):
        self._stop.set()
        try:
            if self._proc:
                self._proc.terminate()
        except Exception:
            pass

    def _loop(self):
        while not self._stop.is_set():
            try:
                self._run_once()
            except Exception as e:
                self.err = repr(e)[:140]
                log("FPS 采集异常: " + self.err)
                time.sleep(5)

    def _run_once(self):
        cmd = [presentmon_path(), "-output_stdout", "-no_top",
               "-session_name", "PerfOverlay", "-stop_existing_session"]
        self._proc = subprocess.Popen(
            cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            creationflags=CREATE_NO_WINDOW, text=True,
            encoding="utf-8", errors="ignore", bufsize=1)
        ip = im = None
        for line in self._proc.stdout:
            if self._stop.is_set():
                break
            line = line.strip()
            if not line:
                continue
            parts = line.split(",")
            if ip is None:
                try:
                    ip = parts.index("ProcessID")
                    im = parts.index("msBetweenPresents")
                except ValueError:
                    ip = None
                continue
            if len(parts) <= im:
                continue
            try:
                pid = int(parts[ip])
                ms = float(parts[im])
            except (ValueError, IndexError):
                continue
            if ms <= 0.05 or ms > 2000:
                continue
            with self._lock:
                d = self.samples.get(pid)
                if d is None:
                    d = collections.deque(maxlen=32)
                    self.samples[pid] = d
                d.append(ms)
                if len(self.samples) > 60:
                    self.samples.clear()
                    self.samples[pid] = d

    def current(self):
        pid = foreground_pid()
        if not pid:
            return None
        with self._lock:
            d = self.samples.get(pid)
            if not d or len(d) < 4:
                return None
            avg = sum(d) / len(d)
        return 1000.0 / avg if avg > 0 else None


# ---------- 界面 ----------
class Overlay:
    SIZES = (16, 18, 21)          # 小 / 中 / 大

    def __init__(self):
        self.cfg = self._load_cfg()
        self.size_level = max(0, min(2, int(self.cfg.get("size_level", 1))))
        self.weight = self.cfg.get("weight", "normal")
        self.theme = self.cfg.get("theme", "auto")      # auto / black / white
        self.corner = self.cfg.get("corner", "tr")      # tr / tl / br / bl
        self.visible = bool(self.cfg.get("visible", True))

        self.root = tk.Tk()
        self.root.withdraw()
        self.root.title("性能叠加层")
        self.root.overrideredirect(True)
        self.root.configure(bg=BG)
        try:
            self.root.attributes("-topmost", True)
            self.root.attributes("-transparentcolor", BG)
        except Exception:
            pass

        self.cv = tk.Canvas(self.root, bg=BG, highlightthickness=0, bd=0)
        self.cv.pack(fill="both", expand=True)
        self.cv.bind("<Button-1>", self._drag_start)
        self.cv.bind("<B1-Motion>", self._drag_move)
        self.cv.bind("<ButtonRelease-1>", self._drag_end)
        self.cv.bind("<Button-3>", self._menu)

        self._dark = None
        self._drag = None
        self._tick_n = 0
        self._tray = None

        self._make_fonts()
        self._layout()
        self._build_items()
        self._place_window()
        if self.visible:
            self.root.deiconify()

        self.hw = Hardware()
        self.sampler = Sampler(self.hw)
        self.sampler.start()

        self.fps = FpsSampler()
        self.fps.start()

        self._ctx = self._build_menu()
        self._start_tray()

        self.root.after(400, self._check_bg)
        self.root.after(120, self._tick)

    # ---------- 字体 / 尺寸 ----------
    def _make_fonts(self):
        base = self.SIZES[self.size_level]
        w = self.weight
        self.f_label = tkfont.Font(family="Segoe UI", size=-px(int(round(base * 0.78))), weight=w)
        self.f_value = tkfont.Font(family="Segoe UI", size=-px(base), weight=w)
        self.f_unit = tkfont.Font(family="Segoe UI", size=-px(base), weight=w)

    def _layout(self):
        pad = px(10)
        lw = self.f_label.measure("RAM")
        vw = self.f_value.measure("100%")
        tw = self.f_unit.measure("88°")
        self.vx_off = lw + px(12)
        cpu_w = self.vx_off + vw
        self.gpu_off = cpu_w + px(14)
        line = self.f_value.metrics("linespace")
        self.row_h = int(line * 1.32)
        self.w = int(pad + self.gpu_off + self.vx_off + vw + px(8) + tw + pad)
        self.h = int(pad * 2 + self.row_h * 2)
        self.pad = pad

    # ---------- 图元 ----------
    def _make_cell(self, x, base, label, key):
        lbl = self.cv.create_text(x, base, text=label, anchor="sw",
                                  fill=TEXT_DIM, font=self.f_label)
        vx = x + self.vx_off
        val = self.cv.create_text(vx, base, text="--", anchor="sw",
                                  fill=TEXT, font=self.f_value)
        unit = self.cv.create_text(vx + px(48), base, text="", anchor="sw",
                                   fill=TEXT_DIM, font=self.f_unit)
        self.labels.append(lbl)
        self.rows[key] = {"val": val, "unit": unit, "vx": vx, "uy": base}

    def _build_items(self):
        self.cv.delete("all")
        self.rows = {}
        self.labels = []
        pad = self.pad
        base1 = int(self.row_h * 0.78)
        self._make_cell(pad, base1, "CPU", "cpu")
        self._make_cell(pad + self.gpu_off, base1, "GPU", "gpu")
        self._make_cell(pad, base1 + self.row_h, "FPS", "fps")
        self._make_cell(pad + self.gpu_off, base1 + self.row_h, "RAM", "ram")

    def _rebuild(self):
        self.cv.configure(width=self.w, height=self.h)
        self._build_items()
        self._place_window()
        self._dark = None
        self._apply_colors()
        self._check_bg()

    # ---------- 位置 ----------
    def _corner_xy(self):
        sw = self.root.winfo_screenwidth()
        sh = self.root.winfo_screenheight()
        m = px(2)
        if self.corner == "tl":
            return m, px(4)
        if self.corner == "br":
            return sw - self.w - m, sh - self.h - px(56)
        if self.corner == "bl":
            return m, sh - self.h - px(56)
        return sw - self.w + px(8), 0

    def _place_window(self):
        x, y = self._corner_xy()
        self.root.geometry(f"{self.w}x{self.h}+{x}+{y}")
        self.root.update_idletasks()
        self._x, self._y = x, y

    # ---------- 拖动 ----------
    def _drag_start(self, e):
        self._drag = (e.x_root, e.y_root, self.root.winfo_x(), self.root.winfo_y())

    def _drag_move(self, e):
        if not self._drag:
            return
        sx, sy, wx, wy = self._drag
        nx = wx + (e.x_root - sx)
        ny = wy + (e.y_root - sy)
        self.root.geometry(f"+{nx}+{ny}")
        self._x, self._y = nx, ny

    def _drag_end(self, _e=None):
        self._drag = None

    # ---------- 卡片右键 ----------
    def _build_menu(self):
        m = tk.Menu(self.root, tearoff=0)
        m.add_command(label="隐藏（从托盘恢复）", command=self._hide)
        m.add_separator()
        m.add_command(label="退出", command=self._quit)
        return m

    def _menu(self, e):
        try:
            self._ctx.tk_popup(e.x_root, e.y_root)
        finally:
            self._ctx.grab_release()

    def _hide(self):
        self.visible = False
        self.cfg["visible"] = False
        self._save_cfg()
        self.root.withdraw()

    def _show(self):
        self.visible = True
        self.cfg["visible"] = True
        self._save_cfg()
        self.root.deiconify()
        self.root.attributes("-topmost", True)
        self._dark = None
        self._check_bg()

    def _quit(self):
        try:
            if self._tray:
                self._tray.stop()
        except Exception:
            pass
        try:
            self.sampler._stop.set()
        except Exception:
            pass
        try:
            self.fps.stop()
        except Exception:
            pass
        self.root.destroy()

    # ---------- 托盘 ----------
    def _tray_image(self):
        try:
            from PIL import Image
            p = os.path.join(APP_DIR, "icon.ico")
            if getattr(sys, "frozen", False):
                p = os.path.join(getattr(sys, "_MEIPASS", APP_DIR), "icon.ico")
            return Image.open(p).convert("RGBA")
        except Exception:
            from PIL import Image, ImageDraw
            img = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
            d = ImageDraw.Draw(img)
            d.rounded_rectangle((4, 4, 60, 60), 12, fill=(18, 23, 29, 255))
            for i, yy in enumerate((22, 32, 42)):
                d.rounded_rectangle((16, yy, 48 - i * 6, yy + 5), 2, fill=(58, 214, 198, 255))
            return img

    def _start_tray(self):
        try:
            import pystray
            from pystray import Menu, MenuItem

            def radio(label, key, val):
                return MenuItem(label, lambda i, it: self._set_async(key, val),
                                checked=(lambda it: getattr(self, key) == val), radio=True)

            menu = Menu(
                MenuItem("显示叠加层", lambda i, it: self._set_async(
                    "visible", not self.visible), checked=lambda it: self.visible),
                Menu.SEPARATOR,
                MenuItem("字号", Menu(
                    radio("小", "size_level", 0),
                    radio("中", "size_level", 1),
                    radio("大", "size_level", 2),
                )),
                MenuItem("字重", Menu(
                    radio("常规", "weight", "normal"),
                    radio("加粗", "weight", "bold"),
                )),
                MenuItem("文字颜色", Menu(
                    radio("跟随背景", "theme", "auto"),
                    radio("固定黑色", "theme", "black"),
                    radio("固定白色", "theme", "white"),
                )),
                MenuItem("位置", Menu(
                    radio("右上", "corner", "tr"),
                    radio("左上", "corner", "tl"),
                    radio("右下", "corner", "br"),
                    radio("左下", "corner", "bl"),
                )),
                Menu.SEPARATOR,
                MenuItem("退出", lambda i, it: self.root.after(0, self._quit)),
            )
            self._tray = pystray.Icon("PerfOverlay", self._tray_image(), "性能叠加层", menu)
            self._tray.run_detached()
            log("托盘已启动")
        except Exception as e:
            self._tray = None
            log("托盘启动失败: " + repr(e)[:200])

    def _set_async(self, key, val):
        self.root.after(0, lambda: self._apply_setting(key, val))

    def _apply_setting(self, key, val):
        setattr(self, key, val)
        self.cfg[key] = val
        self._save_cfg()
        if key in ("size_level", "weight"):
            self._make_fonts()
            self._layout()
            self._rebuild()
            self._refresh_tray()
        elif key == "corner":
            self._place_window()
        elif key == "theme":
            self._apply_colors()
        elif key == "visible":
            self._show() if val else self._hide()

    def _refresh_tray(self):
        try:
            if self._tray:
                self._tray.update_menu()
        except Exception:
            pass

    # ---------- 配置 ----------
    def _load_cfg(self):
        try:
            with open(CONFIG_PATH, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            return {}

    def _save_cfg(self):
        try:
            with open(CONFIG_PATH, "w", encoding="utf-8") as f:
                json.dump(self.cfg, f, ensure_ascii=False, indent=2)
        except Exception:
            pass

    # ---------- 刷新 ----------
    def _set_row(self, key, pct, right_text="", suffix="%"):
        row = self.rows[key]
        txt = f"{pct:.0f}{suffix}" if pct is not None else "--"
        self.cv.itemconfigure(row["val"], text=txt)
        if right_text:
            w = self.f_value.measure(txt)
            self.cv.coords(row["unit"], row["vx"] + w + px(9), row["uy"])
        self.cv.itemconfigure(row["unit"], text=right_text)

    def _apply_colors(self):
        if self.theme == "black":
            self._dark = False
        elif self.theme == "white":
            self._dark = True
        dark = bool(self._dark)
        fg = "#FFFFFF" if dark else "#000000"
        dim = "#D8E0E8" if dark else "#2E2E2E"
        for r in self.rows.values():
            self.cv.itemconfigure(r["val"], fill=fg)
            self.cv.itemconfigure(r["unit"], fill=dim)
        for lb in self.labels:
            self.cv.itemconfigure(lb, fill=dim)

    def _check_bg(self):
        if self.theme != "auto":
            return
        if not self.visible:
            return
        lum = screen_brightness(self._x, self._y, self.w, self.h)
        if lum < 0:
            return
        old = self._dark
        if self._dark is None:
            self._dark = lum < 128
        elif self._dark and lum > 150:
            self._dark = False
        elif (not self._dark) and lum < 105:
            self._dark = True
        if self._dark != old:
            self._apply_colors()

    def _tick(self):
        d = self.sampler.data
        self._set_row("cpu", d["cpu"])
        self._set_row("gpu", d["gpu"],
                      f'{d["gpu_t"]}°' if d["gpu_t"] is not None else "")
        f = self.fps.current()
        self._set_row("fps", f, "", suffix="")
        self._set_row("ram", d["ram"])
        self._tick_n += 1
        if self._tick_n % 4 == 0:
            self._check_bg()
        self.root.after(500, self._tick)

    def run(self):
        self.root.mainloop()


def kill_stale_instances():
    """管理员启动时清掉旧的 PerfOverlay 进程，升级后不会两张卡片并存"""
    try:
        import psutil
        me = os.getpid()
        parent = psutil.Process(me).ppid()
        killed = []
        for p in psutil.process_iter(["pid", "name"]):
            try:
                pid = p.info["pid"]
                if pid == me or pid == parent:
                    continue
                nm = (p.info["name"] or "").lower()
                if nm == "perfoverlay.exe":
                    p.kill()
                    killed.append(pid)
            except Exception:
                continue
        if killed:
            log("清理旧实例: " + str(killed))
    except Exception:
        pass


def main():
    if not ADMIN and ensure_elevated():
        return              # 已交给计划任务里的管理员实例，自己退出
    if ADMIN:
        kill_stale_instances()
        time.sleep(0.4)
    if not single_instance():
        return
    try:
        Overlay().run()
    except Exception:
        log("启动失败: " + traceback.format_exc())
        try:
            import tkinter.messagebox as mb
            r = tk.Tk(); r.withdraw()
            mb.showerror("性能叠加层", "启动失败，详情见 overlay.log")
            r.destroy()
        except Exception:
            pass


if __name__ == "__main__":
    try:
        main()
    except Exception:
        log("顶层异常: " + traceback.format_exc())
