#!/usr/bin/env python3
"""Generate Japanese FNT5 (.fntp, .tfh, .tfd) font files for Star Conflict using Windows GDI."""

import argparse
import ctypes
import ctypes.wintypes as wt
import struct
from pathlib import Path

gdi32 = ctypes.windll.gdi32

GGO_GRAY8_BITMAP = 6
ANTIALIASED_QUALITY = 4
SHIFTJIS_CHARSET = 128
GLYPHS_PER_PAGE = 512


class GLYPHMETRICS(ctypes.Structure):
    _fields_ = [
        ("gmBlackBoxX", wt.UINT),
        ("gmBlackBoxY", wt.UINT),
        ("gmptGlyphOrigin", wt.POINT),
        ("gmCellIncX", ctypes.c_short),
        ("gmCellIncY", ctypes.c_short),
    ]


class MAT2(ctypes.Structure):
    _fields_ = [
        ("eM11", wt.DWORD),
        ("eM12", wt.DWORD),
        ("eM21", wt.DWORD),
        ("eM22", wt.DWORD),
    ]


class TEXTMETRICW(ctypes.Structure):
    _fields_ = [
        ("tmHeight", wt.LONG),
        ("tmAscent", wt.LONG),
        ("tmDescent", wt.LONG),
        ("tmInternalLeading", wt.LONG),
        ("tmExternalLeading", wt.LONG),
        ("tmAveCharWidth", wt.LONG),
        ("tmMaxCharWidth", wt.LONG),
        ("tmWeight", wt.LONG),
        ("tmOverhang", wt.LONG),
        ("tmDigitizedAspectX", wt.LONG),
        ("tmDigitizedAspectY", wt.LONG),
        ("tmFirstChar", wt.WCHAR),
        ("tmLastChar", wt.WCHAR),
        ("tmDefaultChar", wt.WCHAR),
        ("tmBreakChar", wt.WCHAR),
        ("tmItalic", ctypes.c_ubyte),
        ("tmUnderlined", ctypes.c_ubyte),
        ("tmStruckOut", ctypes.c_ubyte),
        ("tmPitchAndFamily", ctypes.c_ubyte),
        ("tmCharSet", ctypes.c_ubyte),
    ]


IDENTITY_MAT = MAT2(0x00010000, 0, 0, 0x00010000)


def collect_japanese_charset(extra_text_files: list[Path] | None = None) -> str:
    head = ["?", "\n", "\r", "\t", "\u00a0"]
    seen = set(head)
    chars = list(head)

    def add_char(ch: str):
        if ch not in seen:
            seen.add(ch)
            chars.append(ch)

    for cp in range(0x20, 0x7F):
        add_char(chr(cp))

    for ch in "«»“”‘’•–—…°±×÷€£¥©®™§№":
        add_char(ch)

    for cp in range(0x3000, 0x3040):
        add_char(chr(cp))

    for cp in range(0x3041, 0x3097):
        add_char(chr(cp))
    for cp in range(0x3099, 0x30A0):
        add_char(chr(cp))

    for cp in range(0x30A1, 0x3100):
        add_char(chr(cp))

    for cp in range(0xFF01, 0xFF5F):
        add_char(chr(cp))
    for cp in range(0xFF61, 0xFFA0):
        add_char(chr(cp))

    # JIS X 0208 Level 1 Kanji (Shift-JIS 0x889F .. 0x9872)
    for b1 in range(0x88, 0x99):
        for b2 in range(0x40, 0xFD):
            if b2 == 0x7F:
                continue
            if b1 == 0x88 and b2 < 0x9F:
                continue
            if b1 == 0x98 and b2 > 0x72:
                continue
            try:
                ch = bytes([b1, b2]).decode("cp932")
                if len(ch) == 1 and "\u4e00" <= ch <= "\u9fff":
                    add_char(ch)
            except UnicodeDecodeError:
                pass

    if extra_text_files:
        for tf in extra_text_files:
            if tf.exists():
                for ch in tf.read_text(encoding="utf-8", errors="ignore"):
                    if ord(ch) >= 0x20:
                        add_char(ch)

    return "".join(chars)


def render_font_size_paged(
    chars: str,
    font_name: str,
    pixel_size: int,
    tex_width: int = 1024,
    weight: int = 400,
    use_l8a8: bool = False,
) -> tuple[list[tuple[bytes, int, int]], list[tuple[float, ...]], list[float]]:
    """Render glyphs split into 512-glyph pages (required by game.exe: page = glyph_idx >> 9)."""
    hdc = gdi32.CreateCompatibleDC(0)
    hfont = gdi32.CreateFontW(
        -pixel_size,
        0,
        0,
        0,
        weight,
        0,
        0,
        0,
        SHIFTJIS_CHARSET,
        0,
        0,
        ANTIALIASED_QUALITY,
        0,
        font_name,
    )
    old_font = gdi32.SelectObject(hdc, hfont)
    tm = TEXTMETRICW()
    gdi32.GetTextMetricsW(hdc, ctypes.byref(tm))
    ascent = tm.tmAscent

    num_pages = (len(chars) + GLYPHS_PER_PAGE - 1) // GLYPHS_PER_PAGE
    pages_data: list[tuple[bytes, int, int]] = []
    quads: list[tuple[float, ...]] = []
    advances: list[float] = []
    pad = 2

    for page_idx in range(num_pages):
        chunk = chars[page_idx * GLYPHS_PER_PAGE : (page_idx + 1) * GLYPHS_PER_PAGE]
        glyph_bitmaps = []
        cur_x = 1
        cur_y = 1
        row_h = 0

        for ch in chunk:
            if ch in ("\n", "\r", "\t"):
                glyph_bitmaps.append(None)
                advances.append(0.0)
                continue
            if ch == "\u00a0":
                glyph_bitmaps.append(None)
                advances.append(float(max(2, pixel_size // 4)))
                continue

            gm = GLYPHMETRICS()
            sz = gdi32.GetGlyphOutlineW(
                hdc, ord(ch), GGO_GRAY8_BITMAP, ctypes.byref(gm), 0, None, ctypes.byref(IDENTITY_MAT)
            )
            if sz == 0xFFFFFFFF or sz == 0:
                glyph_bitmaps.append(None)
                advances.append(float(gm.gmCellIncX if sz != 0xFFFFFFFF else pixel_size // 2))
                continue

            buf = (ctypes.c_ubyte * sz)()
            gdi32.GetGlyphOutlineW(
                hdc, ord(ch), GGO_GRAY8_BITMAP, ctypes.byref(gm), sz, buf, ctypes.byref(IDENTITY_MAT)
            )
            bw = gm.gmBlackBoxX
            bh = gm.gmBlackBoxY
            stride = (bw + 3) & ~3

            if cur_x + bw + pad > tex_width:
                cur_x = 1
                cur_y += row_h + pad
                row_h = 0

            glyph_bitmaps.append(
                (bw, bh, gm.gmptGlyphOrigin.x, gm.gmptGlyphOrigin.y, bytes(buf), cur_x, cur_y, stride)
            )
            advances.append(float(gm.gmCellIncX))
            cur_x += bw + pad
            if bh > row_h:
                row_h = bh

        tex_height = max(16, ((cur_y + row_h + pad + 3) // 4) * 4)
        alpha_buf = bytearray(tex_width * tex_height)

        for item in glyph_bitmaps:
            if item is None:
                quads.append((0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0))
                continue

            bw, bh, ox, oy, raw, gx, gy, stride = item
            for y in range(bh):
                src_off = y * stride
                dst_off = (gy + y) * tex_width + gx
                for x in range(bw):
                    val = raw[src_off + x]
                    alpha_buf[dst_off + x] = 255 if val >= 64 else (val * 255) // 64

            x_off = float(ox)
            y_off = float(ascent - oy)
            u0 = gx / tex_width
            v0 = gy / tex_height
            u1 = (gx + bw) / tex_width
            v1 = (gy + bh) / tex_height
            quads.append((x_off, y_off, float(bw), float(bh), u0, v0, u1, v1))

        if not use_l8a8:
            pages_data.append((bytes(alpha_buf), tex_width, tex_height))
            continue

        # Convert A8 alpha_buf -> plain L8A8 (0x0004A201) without outline
        # L=0, A=0 on background prevents solid rectangles in blend=color_add;
        # gamma-boosted L/A keeps alpha_blend text bright and crisp.
        lut_l = [0] + [min(255, int(round(255.0 * ((g / 255.0) ** 0.35)))) for g in range(1, 256)]
        lut_a = [0] + [min(255, int(round(255.0 * ((g / 255.0) ** 0.70)))) for g in range(1, 256)]
        l8a8 = bytearray(tex_width * tex_height * 2)
        for idx, g in enumerate(alpha_buf):
            if g:
                idx2 = idx * 2
                l8a8[idx2] = lut_l[g]
                l8a8[idx2 + 1] = lut_a[g]

        pages_data.append((bytes(l8a8), tex_width, tex_height))

    gdi32.SelectObject(hdc, old_font)
    gdi32.DeleteObject(hfont)
    gdi32.DeleteDC(hdc)

    return pages_data, quads, advances


def write_tfh_tfd(out_dir: Path, tex_name: str, atlas: bytes, width: int, height: int, use_l8a8: bool = False):
    if use_l8a8:
        tfh = struct.pack("<2H5I", width * 16, height * 4, 0x0004A201, 0, len(atlas), width * 2, 0)
    else:
        tfh = struct.pack("<2H5I", width * 16, height * 4, 0x0004A001, 0, len(atlas), width, 0)
    (out_dir / f"{tex_name}.tfh").write_bytes(tfh)
    (out_dir / f"{tex_name}.tfd").write_bytes(atlas)


def build_japanese_font_pack(
    out_dir: Path,
    font_name: str = "Yu Gothic UI",
    extra_text_files: list[Path] | None = None,
):
    out_dir.mkdir(parents=True, exist_ok=True)
    chars = collect_japanese_charset(extra_text_files)
    chars_utf8 = chars.encode("utf-8") + b"\x00\x00\x00\x00"
    glyph_count = len(chars)
    num_pages = (glyph_count + GLYPHS_PER_PAGE - 1) // GLYPHS_PER_PAGE

    print(f"Charset: {glyph_count} chars, pages={num_pages}, utf8={len(chars_utf8)} bytes")

    fnt = bytearray()
    fnt.extend(b"FNT5")
    fnt.extend(struct.pack("<I", 8))
    fnt.extend(b"japan\x00\x00\x00")
    font_dir_b = b"fonts\\japanese\x00\x00"
    fnt.extend(struct.pack("<I", len(font_dir_b)))
    fnt.extend(font_dir_b)
    fnt.extend(struct.pack("<3I", 4, 0, len(chars_utf8)))
    fnt.extend(chars_utf8)

    # Use hieroglyphic_1 / hieroglyphic_2 (A8 format, crisp bright white on all UI elements)
    families = [
        ("hieroglyphic_1", [12, 14, 16, 20], 600, (0, 0, 2)),
        ("hieroglyphic_2", [20], 700, (0, 0, 2)),
    ]
    fnt.extend(struct.pack("<I", len(families)))

    render_cache: dict[tuple[int, int], tuple[list[tuple[bytes, int, int]], list[tuple[float, ...]], list[float]]] = {}

    for fam_name, sizes, weight, unk_tuple in families:
        fam_b = fam_name.encode("ascii") + b"\x00"
        while len(fam_b) % 4 != 0:
            fam_b += b"\x00"
        ttf_b = b"fonts\\yugothui.ttf\x00\x00"
        while len(ttf_b) % 4 != 0:
            ttf_b += b"\x00"
        fnt.extend(struct.pack("<I", len(fam_b)))
        fnt.extend(fam_b)
        fnt.extend(struct.pack("<I", len(ttf_b)))
        fnt.extend(ttf_b)
        fnt.extend(struct.pack("<3I", *unk_tuple))
        fnt.extend(struct.pack("<I", len(sizes)))

        use_l8a8 = False
        for sz in sizes:
            render_sz = sz
            cache_key = (render_sz, weight, use_l8a8)
            if cache_key not in render_cache:
                pages_data, quads, advances = render_font_size_paged(
                    chars, font_name, render_sz, tex_width=1024, weight=weight, use_l8a8=use_l8a8
                )
                print(f"  Rendered w{weight}_{render_sz} ({'L8A8' if use_l8a8 else 'A8'}): {len(pages_data)} pages (p0={pages_data[0][1]}x{pages_data[0][2]})")
                render_cache[cache_key] = (pages_data, quads, advances)
            else:
                pages_data, quads, advances = render_cache[cache_key]

            tex_name = f"{fam_name}_japan_{sz}"
            for p_idx, (atlas, w, h) in enumerate(pages_data):
                write_tfh_tfd(out_dir, f"{tex_name}_{p_idx}", atlas, w, h, use_l8a8=use_l8a8)

            ascent_est = max(1, int(render_sz * 0.85))
            u16s = (sz, render_sz // 2, 1024, ascent_est, 1, 1, 2, 2, max(1, render_sz // 8), max(2, render_sz // 6), 0, 0)
            fnt.extend(struct.pack("<12H", *u16s))
            fnt.extend(struct.pack("<2I", len(pages_data), glyph_count))

            for q in quads:
                fnt.extend(struct.pack("<8f", *q))
            for adv in advances:
                fnt.extend(struct.pack("<f", adv))

            tex_b = tex_name.encode("ascii") + b"\x00"
            while len(tex_b) % 4 != 0:
                tex_b += b"\x00"
            fnt.extend(struct.pack("<I", len(tex_b)))
            fnt.extend(tex_b)

    (out_dir / "fonts_japanese.fntp").write_bytes(fnt)
    (out_dir / "fonts_japanese_be.fntp").write_bytes(fnt)
    print(f"Wrote fonts_japanese.fntp ({len(fnt)} bytes)")


def main():
    parser = argparse.ArgumentParser(description="Build Japanese font pack for Star Conflict")
    parser.add_argument("out_dir", type=Path, help="Output directory (will contain fonts/japanese/...)")
    parser.add_argument("--font", default="Yu Gothic UI", help="Windows font name")
    parser.add_argument("--extra-text", type=Path, nargs="*", help="Extra UTF-8 text files to include all chars from")
    args = parser.parse_args()

    build_japanese_font_pack(args.out_dir / "fonts" / "japanese", font_name=args.font, extra_text_files=args.extra_text)


if __name__ == "__main__":
    main()
