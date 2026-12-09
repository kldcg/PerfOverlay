# -*- coding: utf-8 -*-
"""Perf Overlay 安装程序：点击安装，自动注册开机自启"""
import ctypes
import os
import shutil
import subprocess
import sys
import threading
import time
import traceback
import winreg

import tkinter as tk
from tkinter import ttk

APP_NAME = "Perf Overlay"
TASK = "PerfOverlay"
VERSION = "1.0.0"
CREATE_NO_WINDOW = 0x08000000
PS = ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command"]


def base_dir():
    if getattr(sys, "frozen", False):
        return getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(sys.executable)))
    return os.path.dirname(os.path.abspath(__file__))


def install_dir():
    root = r"D:\Apps"
    if os.path.isdir(root):
        return os.path.join(root, "PerfOverlay")
    return os.path.join(os.environ["LOCALAPPDATA"], "Programs", "PerfOverlay")


def is_admin():
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def elevate():
    args = " ".join('"%s"' % a for a in sys.argv)
    ctypes.windll.shell32.ShellExecuteW(None, "runas", sys.executable, args, None, 1)


def log(msg, path):
    try:
        with open(path, "a", encoding="utf-8") as f:
            f.write(time.strftime("%H:%M:%S ") + str(msg) + "\n")
    except Exception:
        pass


def do_install(progress, done, target):
    log_path = os.path.join(os.environ.get("TEMP", "."), "perfoverlay_setup.log")
    log("=== install start -> " + target, log_path)
    try:
        os.makedirs(target, exist_ok=True)

        progress(8, "停止正在运行的实例…")
        subprocess.run(["schtasks", "/end", "/tn", TASK],
                       capture_output=True, creationflags=CREATE_NO_WINDOW)
        time.sleep(0.7)
        subprocess.run(["taskkill", "/F", "/IM", "PerfOverlay.exe"],
                       capture_output=True, creationflags=CREATE_NO_WINDOW)
        time.sleep(1.2)

        progress(28, "复制程序文件…")
        src = os.path.join(base_dir(), "PerfOverlay.exe")
        dst = os.path.join(target, "PerfOverlay.exe")
        shutil.copy2(src, dst)
        # onedir 打包：依赖全在 _internal 里，必须整个目录一起搬
        src_int = os.path.join(base_dir(), "_internal")
        if os.path.isdir(src_int):
            shutil.copytree(src_int, os.path.join(target, "_internal"),
                            dirs_exist_ok=True)
        ico = os.path.join(base_dir(), "icon.ico")
        if os.path.exists(ico):
            shutil.copy2(ico, os.path.join(target, "icon.ico"))
        log("copied " + dst, log_path)

        progress(52, "注册开机自启…")
        ps = (
            "$exe='%s'; $dir='%s'; $u=\"$env:USERDOMAIN\\$env:USERNAME\"; "
            "$a=New-ScheduledTaskAction -Execute $exe -WorkingDirectory $dir; "
            "$t=New-ScheduledTaskTrigger -AtLogOn; "
            "$p=New-ScheduledTaskPrincipal -UserId $u -LogonType Interactive -RunLevel Highest; "
            "$s=New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries "
            "-MultipleInstances IgnoreNew -ExecutionTimeLimit ([TimeSpan]::Zero); "
            "Register-ScheduledTask -TaskName '%s' -Action $a -Trigger $t -Principal $p -Settings $s -Force | Out-Null"
        ) % (dst, target, TASK)
        r = subprocess.run(PS + [ps], capture_output=True, creationflags=CREATE_NO_WINDOW)
        if r.returncode != 0:
            raise RuntimeError("计划任务注册失败: " + r.stderr.decode("gbk", "ignore")[:180])
        log("task registered", log_path)

        progress(74, "创建快捷方式和卸载项…")
        lnk = os.path.join(os.environ["APPDATA"],
                           r"Microsoft\Windows\Start Menu\Programs\Perf Overlay.lnk")
        ps2 = (
            "$ws=New-Object -ComObject WScript.Shell; $s=$ws.CreateShortcut('%s'); "
            "$s.TargetPath='%s'; $s.WorkingDirectory='%s'; $s.IconLocation='%s,0'; "
            "$s.Description='CPU / GPU / RAM overlay'; $s.Save()"
        ) % (lnk, dst, target, dst)
        subprocess.run(PS + [ps2], capture_output=True, creationflags=CREATE_NO_WINDOW)

        uninst = os.path.join(target, "uninstall.bat")
        with open(uninst, "w", encoding="gbk", errors="ignore") as f:
            f.write("@echo off\r\n")
            f.write('schtasks /end /tn "%s" >nul 2>&1\r\n' % TASK)
            f.write('schtasks /delete /tn "%s" /f >nul 2>&1\r\n' % TASK)
            f.write("taskkill /f /im PerfOverlay.exe >nul 2>&1\r\n")
            f.write('del "%s" >nul 2>&1\r\n' % lnk)
            f.write('reg delete "HKCU\\Software\\Microsoft\\Windows\\CurrentVersion'
                    '\\Uninstall\\%s" /f >nul 2>&1\r\n' % TASK)
            f.write('start "" cmd /c "timeout /t 1 >nul & rmdir /s /q %s"\r\n' % target)

        key = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\%s" % TASK
        k = winreg.CreateKey(winreg.HKEY_CURRENT_USER, key)
        vals = [("DisplayName", APP_NAME), ("DisplayVersion", VERSION),
                ("Publisher", "zyc"), ("InstallLocation", target),
                ("DisplayIcon", dst), ("UninstallString", '"%s"' % uninst)]
        for name, val in vals:
            winreg.SetValueEx(k, name, 0, winreg.REG_SZ, val)
        winreg.SetValueEx(k, "NoModify", 0, winreg.REG_DWORD, 1)
        winreg.SetValueEx(k, "NoRepair", 0, winreg.REG_DWORD, 1)
        winreg.CloseKey(k)
        log("registry ok", log_path)

        progress(94, "启动程序…")
        time.sleep(0.4)
        subprocess.Popen([dst], cwd=target)
        progress(100, "安装完成")
        log("done", log_path)
        done(True, target)
    except Exception as e:
        log("FAILED: " + traceback.format_exc(), log_path)
        done(False, str(e))


class App:
    def __init__(self):
        self.root = tk.Tk()
        self.root.title(APP_NAME + " 安装程序")
        self.root.geometry("470x250")
        self.root.resizable(False, False)
        self.root.configure(bg="#ffffff")
        try:
            self.root.iconbitmap(os.path.join(base_dir(), "icon.ico"))
        except Exception:
            pass

        tk.Label(self.root, text=APP_NAME, font=("Segoe UI", 22, "bold"),
                 bg="#ffffff", fg="#111111").pack(pady=(28, 2))
        tk.Label(self.root, text="右上角实时显示 CPU / GPU / 内存占用",
                 font=("Segoe UI", 10), bg="#ffffff", fg="#777777").pack()

        self.path_lbl = tk.Label(self.root, text="安装位置：" + install_dir(),
                                 font=("Segoe UI", 9), bg="#ffffff", fg="#999999")
        self.path_lbl.pack(pady=(14, 10))

        self.btn = ttk.Button(self.root, text="安 装", command=self.start)
        self.btn.pack(ipadx=30, ipady=5)

        self.pb = ttk.Progressbar(self.root, length=380, mode="determinate")
        self.status = tk.Label(self.root, text="", font=("Segoe UI", 9),
                               bg="#ffffff", fg="#666666")

    def start(self):
        self.btn.pack_forget()
        self.pb.pack(pady=(6, 4))
        self.status.pack()
        self.root.update_idletasks()
        t = threading.Thread(target=do_install,
                             args=(self.progress, self.finish, install_dir()))
        t.daemon = True
        t.start()

    def progress(self, pct, text):
        self.root.after(0, lambda: (self.pb.configure(value=pct),
                                    self.status.configure(text=text)))

    def finish(self, ok, info):
        def apply():
            if ok:
                self.pb.configure(value=100)
                self.status.configure(text="安装完成，程序已启动")
                self.path_lbl.configure(text="已安装到：" + info)
                self.btn.configure(text="关 闭", command=self.root.destroy)
            else:
                self.status.configure(text="安装失败：" + str(info)[:70])
                self.btn.configure(text="重 试", command=self.start)
            self.btn.pack(pady=(8, 0))
        self.root.after(0, apply)

    def run(self):
        self.root.mainloop()


def main():
    if not is_admin():
        elevate()
        return
    App().run()


if __name__ == "__main__":
    main()
