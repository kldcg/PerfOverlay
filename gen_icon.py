# -*- coding: utf-8 -*-
"""生成 64x64 / 256x256 图标：深色圆角方块 + 三条青色进度条"""
import math
import struct
import zlib

SS = 4  # 超采样倍数


def rounded_rect_cov(x, y, x0, y0, x1, y1, r):
    """点 (x,y) 在圆角矩形内返回 1"""
    if x < x0 or x > x1 or y < y0 or y > y1:
        return 0
    cx = min(max(x, x0 + r), x1 - r)
    cy = min(max(y, y0 + r), y1 - r)
    dx, dy = x - cx, y - cy
    return 1 if dx * dx + dy * dy <= r * r else 0


def capsule_cov(x, y, x0, x1, yc, h):
    """水平胶囊（圆头线段）"""
    r = h / 2.0
    if x < x0 or x > x1:
        return 0
    cx = min(max(x, x0 + r), x1 - r)
    cy = yc
    dx, dy = x - cx, y - cy
    return 1 if dx * dx + dy * dy <= r * r else 0


def render(size):
    bg = (0x12, 0x17, 0x1D)
    line = (0x3A, 0xD6, 0xC6)
    border = (0x2E, 0x8E, 0x86)

    s = size / 64.0
    pad = 4 * s
    rad = 14 * s

    bars = [  # (x0, x1, y_center)
        (16 * s, 48 * s, 22.5 * s),
        (16 * s, 37 * s, 32.0 * s),
        (16 * s, 43 * s, 41.5 * s),
    ]
    bar_h = 5.0 * s

    out = bytearray()
    for py in range(size):
        out.append(0)  # PNG filter: none
        for pxi in range(size):
            acc_bg = acc_line = acc_border = 0
            for sy in range(SS):
                for sx in range(SS):
                    x = pxi + (sx + 0.5) / SS
                    y = py + (sy + 0.5) / SS
                    if rounded_rect_cov(x, y, pad, pad, size - pad, size - pad, rad):
                        acc_bg += 1
                        # 边框：靠近边缘一圈
                        if not rounded_rect_cov(x, y, pad + 1.6 * s, pad + 1.6 * s,
                                                size - pad - 1.6 * s, size - pad - 1.6 * s,
                                                max(0.5, rad - 1.6 * s)):
                            acc_border += 1
                        for (x0, x1, yc) in bars:
                            if capsule_cov(x, y, x0, x1, yc, bar_h):
                                acc_line += 1
                                break
            n = SS * SS
            if acc_line > 0:
                a = int(255 * acc_line / n)
                col = line
            elif acc_border > 0 and acc_border >= acc_bg * 0.5:
                a = int(255 * acc_border / n)
                col = border
            elif acc_bg > 0:
                a = int(255 * acc_bg / n)
                col = bg
            else:
                a = 0
                col = (0, 0, 0)
            out += bytes(col) + bytes([a])
    return bytes(out)


def png_chunk(tag, data):
    c = tag + data
    return struct.pack(">I", len(data)) + c + struct.pack(">I", zlib.crc32(c) & 0xFFFFFFFF)


def make_png(size):
    raw = render(size)
    ihdr = struct.pack(">IIBBBBB", size, size, 8, 6, 0, 0, 0)
    return (b"\x89PNG\r\n\x1a\n"
            + png_chunk(b"IHDR", ihdr)
            + png_chunk(b"IDAT", zlib.compress(raw, 9))
            + png_chunk(b"IEND", b""))


def make_ico(path, sizes=(16, 32, 48, 64, 128, 256)):
    pngs = [(s, make_png(s)) for s in sizes]
    n = len(pngs)
    header = struct.pack("<HHH", 0, 1, n)
    offset = 6 + 16 * n
    entries, blobs = b"", b""
    for s, data in pngs:
        w = 0 if s >= 256 else s
        entries += struct.pack("<BBBBHHII", w, w, 0, 0, 1, 32, len(data), offset)
        blobs += data
        offset += len(data)
    with open(path, "wb") as f:
        f.write(header + entries + blobs)
    print("icon written:", path)


if __name__ == "__main__":
    make_ico(r"D:\Apps\PerfOverlay\icon.ico")
