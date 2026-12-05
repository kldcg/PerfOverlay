# Third-party binaries in this folder

These DLLs are bundled only for the CPU temperature path (LibreHardwareMonitor).
They are **not** required for CPU/GPU/RAM usage readings.

| File | Package | Version | License |
| --- | --- | --- | --- |
| `LibreHardwareMonitorLib.dll` | [LibreHardwareMonitorLib](https://www.nuget.org/packages/LibreHardwareMonitorLib) | 0.9.6 | MPL-2.0 |
| `HidSharp.dll` | [HidSharp](https://www.nuget.org/packages/HidSharp) | 2.6.4 | Apache-2.0 |
| `System.Memory.dll` | [System.Memory](https://www.nuget.org/packages/System.Memory) | 4.6.3 | MIT |
| `System.Buffers.dll` | [System.Buffers](https://www.nuget.org/packages/System.Buffers) | 4.5.1 | MIT |
| `System.Numerics.Vectors.dll` | [System.Numerics.Vectors](https://www.nuget.org/packages/System.Numerics.Vectors) | 4.5.0 | MIT |
| `System.Runtime.CompilerServices.Unsafe.dll` | [System.Runtime.CompilerServices.Unsafe](https://www.nuget.org/packages/System.Runtime.CompilerServices.Unsafe) | 6.0.0 | MIT |
| `System.Threading.AccessControl.dll` | [System.Threading.AccessControl](https://www.nuget.org/packages/System.Threading.AccessControl) | 10.0.3 | MIT |

Extracted from their NuGet packages (`lib/net472` where available, otherwise `lib/netstandard2.0`).

To refresh them:

```bash
nuget install LibreHardwareMonitorLib -Version 0.9.6 -OutputDirectory pkgs
```

or download the `.nupkg` files from nuget.org and unzip — a `.nupkg` is just a zip.
