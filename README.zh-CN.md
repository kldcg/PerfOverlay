# Perf Overlay

**Windows 上的极简性能叠加层** —— 右上角一行小字，实时显示 CPU / GPU / 内存占用。没有窗口边框，没有背景，只有数字浮在桌面上。

[English](README.md)

---

## 长这样

```
CPU  6%      GPU  8%   44°
FPS  144     RAM  55%
```

背景完全透明，只渲染文字。字色会根据背后的画面自动在黑色和白色之间切换。

## 特性

- **真·透明** —— 窗口用色键抠掉，只剩字形
- **字色自动反色** —— 每 2 秒采样一次背后的屏幕亮度，浅色背景用黑字、深色用白字，带滞后避免临界值抖动
- **GPU 走 NVML** —— 直接读 `nvml.dll`，不起 `nvidia-smi` 子进程
- **零运行时依赖** —— 自带 Python 运行时，不需要装 Python
- **静默开机自启** —— 注册计划任务，登录时以管理员权限启动，**不弹 UAC**
- **帧率显示** —— 内嵌 PresentMon，通过 ETW 抓 DXGI Present 事件，自动跟随当前前台窗口
- **托盘可配置** —— 字号、字重、颜色模式、屏幕四角、显示/隐藏
- 开帧率采集时约 1% CPU 占用

## 安装

1. 从 [Releases](../../releases) 下载 `PerfOverlaySetup.exe`
2. 双击，UAC 点「是」
3. 点「安装」

安装到 `D:\Apps\PerfOverlay`（没有 D 盘则用 `%LOCALAPPDATA%\Programs\PerfOverlay`），自动注册开机自启、建开始菜单快捷方式、启动程序。

**卸载**：设置 → 应用 → 已安装的应用 → Perf Overlay，或者运行安装目录里的 `uninstall.bat`。

## 用法

| 操作 | 效果 |
| --- | --- |
| 按住文字拖动 | 移动位置 |
| 右键文字 | 隐藏 / 退出 |
| 右键托盘图标 | 字号、字重、颜色模式、屏幕四角、显示隐藏、退出 |

设置存在 exe 同目录的 `config.json` 里。

## 实现细节

看源码时值得注意的几点：

- **色键透明**：`overrideredirect(True)` + `-transparentcolor "#010203"`。注意这不是 `-alpha` —— Tk 会调用两次 `SetWindowLayeredAttributes`，第二次会覆盖第一次的 flags，两者不能共存。
- **自动反色**：用 `BitBlt` 抓窗口所在那块屏幕，稀疏采样约 900 个像素，取**亮度中位数**（文字只占约 20% 面积，中位数即背景），再决定黑字还是白字。
- **用计划任务而不是 manifest**：exe 带 `requireAdministrator` 清单的话每次登录都会弹 UAC。带 `RunLevel Highest` + `AtLogOn` 的计划任务才能静默启动。程序自己也复用这条路：非管理员启动时它会 `schtasks /run` 然后退出，让管理员实例接管。
- **基线对齐**：所有文字用 `anchor="sw"` 挂在同一条基线上。字号不同的文字如果用 `anchor="nw"`，小的那一截会往下坠。

## 已知限制

- **CPU 温度默认基本读不到。** 它依赖 LibreHardwareMonitor 的 Ring0 驱动。Windows 11 默认开启「内存完整性」（HVCI），该驱动会被拦下，所有传感器读数都是 `None`。程序会退回到 ACPI 热区，但绝大多数笔记本的 ACPI 给的是机身温度而不是核心温度（压负载时纹丝不动）。关掉 *Windows 安全中心 → 设备安全性 → 内核隔离 → 内存完整性* 并重启，就能读到真实核心温度。优先级是 LHM → ACPI → PowerShell/WMI。
- **帧率只对走 DXGI Present 的程序有效** —— 游戏、大多数播放器、浏览器。Electron 应用和其他合成型界面不产生 Present 事件，会显示 `-- fps`。
- **GPU 只支持 NVIDIA。** AMD / Intel 没做（需要 ADL / IGCL）。
- 开发和验证环境：Windows 11 24H2、2560×1600 @150% 缩放、Core Ultra 7 251HX + RTX 5060 Laptop。其他 DPI 应该也能用但没实测。

## 从源码构建

```bash
pip install pyinstaller psutil pythonnet pystray pillow

python -m PyInstaller --noconfirm PerfOverlay.spec
```

产物在 `dist/PerfOverlay/`。部署要**整个目录一起搬** —— `PerfOverlay.exe` 和 `_internal/` 必须放在同一层。

**故意用 onedir 而不是 onefile。** onefile 每次启动要把 36MB 解压到 `%TEMP%\_MEIxxxx`，关机时 bootloader 那个隐藏窗口得删掉这个目录，而 `PresentMon` 还占着里面的文件 —— 于是每次关机 Windows 都要卡在「正在关闭 1 个应用… PyInstaller Onefile Hidden Window」上几秒。onedir 没有解压这回事，关机干净利落。

`lib/` 目录里是 LibreHardwareMonitorLib 及其 .NET Framework 依赖，CPU 温度那条路要用。

重新打包安装器的话，用 `setup.pyw`（这里用 onefile 没问题，它只跑一次）加 `--name PerfOverlaySetup --add-data "PerfOverlay.exe;." --add-data "_internal;_internal"`。

## 许可证

MIT
