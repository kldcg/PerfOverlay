# -*- coding: utf-8 -*-
"""一次性探测：CPU 温度可用源 + NVML 字段。结果写 probe_result.json"""
import ctypes, json, os, subprocess, sys, time

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "probe_result.json")
res = {"admin": None, "acpi": [], "acpi_err": "", "nvml": {}, "nvml_err": ""}

try:
    res["admin"] = bool(ctypes.windll.shell32.IsUserAnAdmin())
except Exception as e:
    res["admin"] = "err:" + str(e)


def run_ps(cmd):
    p = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", cmd],
                       capture_output=True, timeout=40)
    return p.stdout.decode("utf-8", "ignore"), p.stderr.decode("utf-8", "ignore")


# --- ACPI 热区 ---
ps = ("Get-CimInstance -Namespace root/wmi -ClassName MSAcpi_ThermalZoneTemperature "
      "-ErrorAction Stop | ForEach-Object { \"$($_.InstanceName)|$($_.CurrentTemperature)\" }")
try:
    out, err = run_ps(ps)
    for line in out.splitlines():
        line = line.strip()
        if "|" in line:
            name, raw = line.rsplit("|", 1)
            try:
                res["acpi"].append({"zone": name, "kelvin10": int(raw),
                                    "celsius": round(int(raw) / 10.0 - 273.15, 1)})
            except ValueError:
                res["acpi"].append({"zone": name, "raw": raw})
    res["acpi_err"] = err.strip()[:400]
except Exception as e:
    res["acpi_err"] = "exc:" + str(e)

# --- NVML ---
try:
    nv = ctypes.WinDLL("nvml.dll")
    if nv.nvmlInit_v2() != 0:
        raise RuntimeError("nvmlInit failed")
    cnt = ctypes.c_uint()
    nv.nvmlDeviceGetCount_v2(ctypes.byref(cnt))
    res["nvml"]["count"] = cnt.value
    gpus = []
    for i in range(cnt.value):
        h = ctypes.c_void_p()
        if nv.nvmlDeviceGetHandleByIndex_v2(i, ctypes.byref(h)) != 0:
            continue
        nm = ctypes.create_string_buffer(96)
        nv.nvmlDeviceGetName(h, nm, 96)
        util = ctypes.c_uint(), ctypes.c_uint()
        u = (ctypes.c_uint * 2)()
        nv.nvmlDeviceGetUtilizationRates(h, ctypes.byref(u))
        tm = ctypes.c_uint()
        nv.nvmlDeviceGetTemperature(h, 0, ctypes.byref(tm))
        mem = (ctypes.c_ulonglong * 3)()
        nv.nvmlDeviceGetMemoryInfo(h, ctypes.byref(mem))
        gpus.append({"idx": i, "name": nm.value.decode("utf-8", "ignore"),
                     "gpu_pct": u[0], "mem_pct": u[1], "temp_c": tm.value,
                     "mem_used_mb": mem[0] // 1048576, "mem_total_mb": mem[1] // 1048576})
    res["nvml"]["gpus"] = gpus
except Exception as e:
    res["nvml_err"] = "exc:" + str(e)

with open(OUT, "w", encoding="utf-8") as f:
    json.dump(res, f, ensure_ascii=False, indent=2)
print(json.dumps(res, ensure_ascii=False, indent=2))
