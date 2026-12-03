#!/usr/bin/env python3
"""Patch locale.lua (JAPANESE) and fonts/fonts.lst so all UI styles use hieroglyphic_1 / hieroglyphic_2."""

import argparse
import re
import shutil
from pathlib import Path


def patch_locale_lua(lua_path: Path) -> None:
    text = lua_path.read_text(encoding="utf-8")
    pattern = re.compile(r"(locale\.languages\.JAPANESE\s*=\s*\{[^}]*\})", re.DOTALL)
    m = pattern.search(text)
    if m:
        block = m.group(1)
        block = re.sub(r'fontsPack\s*=\s*"[^"]*"', 'fontsPack\t\t\t= "fonts/japanese/fonts_japanese"', block)
        block = re.sub(r'uiResources\s*=\s*"[^"]*"', 'uiResources\t\t\t= "ui/locale/english/uiResources.txt"', block)
        text = text[: m.start()] + block + text[m.end() :]
        lua_path.write_text(text, encoding="utf-8")


def patch_fonts_lst(lst_path: Path) -> None:
    lines = lst_path.read_text(encoding="utf-8").splitlines()
    out: list[str] = []
    i = 0
    while i < len(lines):
        line = lines[i]
        if line.strip().startswith("#if $ui_hieroglyphicMode==1"):
            i += 1
            while i < len(lines) and not lines[i].strip().startswith("#else"):
                out.append(lines[i])
                i += 1
            while i < len(lines) and not lines[i].strip().startswith("#endif"):
                i += 1
            i += 1
        else:
            out.append(line)
            i += 1

    text = "\n".join(out) + "\n"

    def _rewrite_spec_block(match: re.Match[str]) -> str:
        block = match.group(0)
        m_h = re.search(
            r'^\s*"Hieroglyphic"\s+"\$ui_hieroglyphicMode==1\s*"\s+(.+)$',
            block,
            re.MULTILINE,
        )
        if not m_h:
            return block
        h_spec = m_h.group(1)
        return re.sub(
            r'^(\s*"(?:default|)"\s+""\s+)(.+)$',
            lambda m: f"{m.group(1)}{h_spec}",
            block,
            flags=re.MULTILINE,
        )

    text = re.sub(r"\{[^{}]*\}", _rewrite_spec_block, text)
    # Use hieroglyphic_1 (A8, bright white) everywhere except *_outl color_add banners (jp_font_2 L8A8)
    text = text.replace('"hieroglyphic_2"', '"hieroglyphic_1"')
    for style in ("Medium_outl", "Large_outl", "VerySmall_outl", "Tiny_outl"):
        text = re.sub(
            rf'("{style}"\s*\r?\n\s*)"hieroglyphic_1"',
            r'\1"jp_font_2"',
            text,
        )
        text = re.sub(
            rf'"{style}"\s*\r?\n\s*\{{[^{{}}]*\}}',
            lambda m: m.group(0).replace('"hieroglyphic_1"', '"jp_font_2"'),
            text,
            flags=re.DOTALL,
        )
    lst_path.write_text(text, encoding="utf-8")


def patch_sanim_text_blend(graphics_dir: Path, backup_graphics_dir: Path | None = None) -> int:
    """Remove 'blend color_add' from object defaults in .sanim files so A8 fonts don't render as solid blocks."""
    defaults_pat = re.compile(r"defaults\s*\{[^{}]*\}")
    blend_pat = re.compile(r"\r?\n[ \t]*blend\s+color_add\b")

    def _strip_object_color_add(match: re.Match[str]) -> str:
        blk = match.group(0)
        if 'texture "' in blk:
            return blk
        return blend_pat.sub("", blk)

    patched = 0
    for sanim_path in graphics_dir.rglob("*.sanim"):
        rel = sanim_path.relative_to(graphics_dir)
        backup_path = (backup_graphics_dir / rel) if backup_graphics_dir else None
        if backup_path and backup_path.exists():
            raw = backup_path.read_bytes()
        else:
            raw = sanim_path.read_bytes()
        txt = raw.decode("utf-8", errors="surrogateescape")
        new_txt = defaults_pat.sub(_strip_object_color_add, txt)
        if new_txt != txt:
            if backup_path and not backup_path.exists():
                backup_path.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(sanim_path, backup_path)
            sanim_path.write_bytes(new_txt.encode("utf-8", errors="surrogateescape"))
            patched += 1
    return patched


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--locale-lua", type=Path, required=True)
    parser.add_argument("--fonts-lst", type=Path, required=True)
    parser.add_argument("--graphics-dir", type=Path, default=None)
    parser.add_argument("--backup-graphics-dir", type=Path, default=None)
    args = parser.parse_args()
    patch_locale_lua(args.locale_lua)
    patch_fonts_lst(args.fonts_lst)
    if args.graphics_dir and args.graphics_dir.exists():
        n = patch_sanim_text_blend(args.graphics_dir, args.backup_graphics_dir)
        print(f"Patched blend color_add on text in {n} .sanim files")


if __name__ == "__main__":
    main()
