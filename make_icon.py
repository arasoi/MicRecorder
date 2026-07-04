"""
Generates icon.ico — a multi-size microphone icon used by app.py and
the PyInstaller build.  Run once:  python make_icon.py

No third-party packages required.
"""
import struct
import math


# ---------------------------------------------------------------------------
# Drawing
# ---------------------------------------------------------------------------

def draw_mic(size: int) -> list[tuple[int, int, int, int]]:
    """Return a list of (R,G,B,A) pixels (row-major, top→bottom) for a
    red-circle / white-mic icon at the given square pixel size."""
    cx = cy = (size - 1) / 2
    outer_r = cx - 0.5
    s = size / 32          # scale factor relative to the 32 px master

    mic_w   = 8  * s
    mic_top = cy - 9 * s
    mic_bot = cy + 1 * s
    mic_rad = mic_w / 2    # half-width = capsule corner radius

    arc_cy  = mic_bot + 3 * s
    arc_r   = 6 * s

    post_top = arc_cy + arc_r
    post_bot = post_top + 3 * s
    base_hw  = 4 * s

    RED   = (220, 53, 69)
    WHITE = (255, 255, 255)

    pixels: list[tuple[int, int, int, int]] = []
    for y in range(size):
        for x in range(size):
            dx, dy = x - cx, y - cy
            d = math.hypot(dx, dy)

            if d > outer_r + 0.5:
                pixels.append((0, 0, 0, 0))
                continue

            # Soft anti-alias on the outer circle edge
            a = int(min(1.0, outer_r + 0.5 - d) * 255)

            # --- mic capsule ---
            in_mic = False
            if abs(dx) <= mic_rad:
                if mic_top + mic_rad <= y <= mic_bot - mic_rad:
                    in_mic = True
                elif math.hypot(dx, y - (mic_top + mic_rad)) <= mic_rad:
                    in_mic = True
                elif math.hypot(dx, y - (mic_bot - mic_rad)) <= mic_rad:
                    in_mic = True

            # --- arc (stand) ---
            adist  = math.hypot(dx, y - arc_cy)
            in_arc = (arc_r - s <= adist <= arc_r + s) and y >= arc_cy

            # --- vertical post ---
            in_post = abs(dx) <= s and post_top <= y <= post_bot

            # --- horizontal base ---
            in_base = abs(y - post_bot) <= s and abs(dx) <= base_hw

            r, g, b = WHITE if (in_mic or in_arc or in_post or in_base) else RED
            pixels.append((r, g, b, a))

    return pixels


# ---------------------------------------------------------------------------
# ICO encoder (pure Python, no PIL)
# ---------------------------------------------------------------------------

def _bmp_payload(size: int, pixels: list[tuple[int, int, int, int]]) -> bytes:
    """Pack pixels as a 32-bpp DIB (BITMAPINFOHEADER + XOR + AND mask)."""
    # XOR data: BGRA, bottom-up
    xor = bytearray()
    for y in range(size - 1, -1, -1):
        for x in range(size):
            r, g, b, a = pixels[y * size + x]
            xor += bytes([b, g, r, a])

    # AND mask: 1 bpp, rows padded to 4-byte boundary, bottom-up
    row_bytes = ((size + 31) // 32) * 4
    and_mask  = bytearray()
    for y in range(size - 1, -1, -1):
        row = bytearray(row_bytes)
        for x in range(size):
            if pixels[y * size + x][3] < 128:
                row[x // 8] |= 0x80 >> (x % 8)
        and_mask += row

    # BITMAPINFOHEADER — height doubled (XOR + AND stacked)
    header = struct.pack(
        "<IiiHHIIiiII",
        40,         # biSize
        size,       # biWidth
        size * 2,   # biHeight
        1,          # biPlanes
        32,         # biBitCount
        0,          # biCompression BI_RGB
        0,          # biSizeImage
        0, 0,       # resolution
        0, 0,       # palette
    )
    return bytes(header) + bytes(xor) + bytes(and_mask)


def build_ico(sizes: tuple[int, ...] = (16, 24, 32, 48, 64, 256)) -> bytes:
    payloads = [_bmp_payload(s, draw_mic(s)) for s in sizes]

    # ICO header
    ico = struct.pack("<HHH", 0, 1, len(sizes))

    # Directory entries
    offset = 6 + len(sizes) * 16
    for s, data in zip(sizes, payloads):
        ico += struct.pack(
            "<BBBBHHII",
            s % 256,  # 0 means 256
            s % 256,
            0, 0,     # colorCount, reserved
            1,        # planes
            32,       # bitCount
            len(data),
            offset,
        )
        offset += len(data)

    for data in payloads:
        ico += data

    return ico


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    import os
    out = os.path.join(os.path.dirname(os.path.abspath(__file__)), "icon.ico")
    with open(out, "wb") as f:
        f.write(build_ico())
    print(f"Created {out}")
