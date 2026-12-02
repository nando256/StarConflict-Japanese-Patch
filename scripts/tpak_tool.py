#!/usr/bin/env python3
"""TPAK v7 unpacker and repacker for Star Conflict."""

import argparse
import os
import struct
import zlib
from pathlib import Path


def _xor_first_u32(data: bytes | bytearray, key: int) -> bytes:
    buf = bytearray(data)
    if len(buf) >= 4:
        val = struct.unpack_from("<I", buf, 0)[0] ^ (key & 0xFFFFFFFF)
        struct.pack_into("<I", buf, 0, val)
    return bytes(buf)


def _raw_deflate_compress(data: bytes, level: int = 6) -> bytes:
    comp = zlib.compressobj(level=level, method=zlib.DEFLATED, wbits=-15)
    return comp.compress(data) + comp.flush()


def _raw_deflate_decompress(data: bytes) -> bytes:
    return zlib.decompress(data, -15)


def _crypt_filename(raw: bytes, file_index: int) -> bytes:
    slen = len(raw)
    mod5 = slen % 5
    return bytes(b ^ ((2 * (j + slen) + mod5 + file_index) & 0xFF) for j, b in enumerate(raw))


def _align4(pos: int) -> int:
    return (pos + 3) & ~3


def unpack_tpak(pak_path: Path, out_dir: Path, dry_run: bool = False) -> list[str]:
    data = pak_path.read_bytes()
    if len(data) < 28 or data[:4] != b"TPAK":
        raise ValueError(f"Not a TPAK file: {pak_path}")

    version, flags, file_count, check = struct.unpack_from("<4i", data, 4)
    if version != 7:
        raise ValueError(f"Unsupported TPAK version: {version}")
    if ((~check) >> 2) != 7:
        raise ValueError(f"Unexpected check field: {check:#x}")

    pos = 20
    names_uncomp_size, names_comp_size = struct.unpack_from("<2I", data, pos)
    pos += 8
    names_comp = data[pos : pos + names_comp_size]
    pos = _align4(pos + names_comp_size)

    names_raw = _raw_deflate_decompress(_xor_first_u32(names_comp, file_count))
    if len(names_raw) != names_uncomp_size:
        raise ValueError("FilenameRegistry size mismatch")

    # Parse filenames
    filenames = []
    name_offsets = []
    npos = 0
    for i in range(file_count):
        slen = struct.unpack_from("<I", names_raw, npos)[0]
        name_offsets.append(npos + 4)
        enc_name = names_raw[npos + 4 : npos + 4 + slen]
        dec_name = _crypt_filename(enc_name, i).decode("utf-8", errors="replace")
        filenames.append(dec_name)
        npos += 4 + slen + 1

    # File Index Table
    file_indices = struct.unpack_from(f"<{file_count}I", data, pos)
    pos += file_count * 4

    # File Data Table
    fdt_comp_size = struct.unpack_from("<I", data, pos)[0]
    pos += 4
    fdt_comp = data[pos : pos + fdt_comp_size]
    pos = _align4(pos + fdt_comp_size)
    fdt_raw = _raw_deflate_decompress(_xor_first_u32(fdt_comp, file_count + fdt_comp_size))

    file_entries = [struct.unpack_from("<4I", fdt_raw, i * 16) for i in range(file_count)]

    # File Chunk Table
    fct_comp_size, chunk_count = struct.unpack_from("<2I", data, pos)
    pos += 8
    fct_comp = data[pos : pos + fct_comp_size]
    pos = _align4(pos + fct_comp_size)
    fct_raw = _raw_deflate_decompress(
        _xor_first_u32(fct_comp, file_count + chunk_count + fct_comp_size)
    )

    chunk_entries = [struct.unpack_from("<4I", fct_raw, i * 16) for i in range(chunk_count)]
    raw_data_base = pos

    # Map nameOffset -> filename
    offset_to_name = dict(zip(name_offsets, filenames))

    extracted = []
    for i in range(file_count):
        file_size, name_off, ch_cnt, ch_idx = file_entries[i]
        rel_name = offset_to_name[name_off]
        out_bytes = bytearray()
        for c in range(ch_cnt):
            ch_flags, ch_uncomp, ch_off, ch_comp = chunk_entries[ch_idx + c]
            chunk_slice = data[raw_data_base + ch_off : raw_data_base + ch_off + ch_comp]
            if ch_comp == ch_uncomp and ch_flags != 0:
                out_bytes.extend(chunk_slice)
            else:
                try:
                    out_bytes.extend(_raw_deflate_decompress(chunk_slice))
                except zlib.error:
                    if ch_comp == ch_uncomp:
                        out_bytes.extend(chunk_slice)
                    else:
                        raise
        if len(out_bytes) != file_size:
            raise ValueError(f"Size mismatch for {rel_name}: {len(out_bytes)} != {file_size}")

        extracted.append(rel_name)
        if not dry_run:
            norm_rel = rel_name.replace("\\", os.sep)
            target = out_dir / norm_rel
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(out_bytes)

    return extracted


def pack_tpak(src_dir: Path, out_pak: Path, file_list: list[str] | None = None, level: int = 6) -> None:
    if file_list is None:
        files = sorted(
            str(p.relative_to(src_dir)).replace("/", "\\")
            for p in src_dir.rglob("*")
            if p.is_file()
        )
    else:
        files = [f.replace("/", "\\") for f in file_list]

    file_count = len(files)

    # 1. Build FilenameRegistry
    names_buf = bytearray()
    name_offsets = []
    for i, rel in enumerate(files):
        raw_name = rel.encode("utf-8")
        enc_name = _crypt_filename(raw_name, i)
        names_buf.extend(struct.pack("<I", len(raw_name)))
        name_offsets.append(len(names_buf))
        names_buf.extend(enc_name)
        names_buf.append(0)

    names_raw = bytes(names_buf)
    names_comp = _xor_first_u32(_raw_deflate_compress(names_raw, level), file_count)

    # 2. Build FileIndexTable (identity mapping 0..N-1)
    fit_raw = struct.pack(f"<{file_count}I", *range(file_count))

    # 3. Compress files & build FileDataTable + FileChunkTable
    fdt_buf = bytearray()
    fct_buf = bytearray()
    raw_chunks = bytearray()

    for i, rel in enumerate(files):
        file_path = src_dir / rel.replace("\\", os.sep)
        plain = file_path.read_bytes()
        comp = _raw_deflate_compress(plain, level)
        ch_off = len(raw_chunks)
        raw_chunks.extend(comp)

        fdt_buf.extend(struct.pack("<4I", len(plain), name_offsets[i], 1, i))
        fct_buf.extend(struct.pack("<4I", 0, len(plain), ch_off, len(comp)))

    fdt_comp_raw = _raw_deflate_compress(bytes(fdt_buf), level)
    fdt_comp = _xor_first_u32(fdt_comp_raw, file_count + len(fdt_comp_raw))

    chunk_count = file_count
    fct_comp_raw = _raw_deflate_compress(bytes(fct_buf), level)
    fct_comp = _xor_first_u32(fct_comp_raw, file_count + chunk_count + len(fct_comp_raw))

    # 4. Assemble TPAK
    out = bytearray()
    out.extend(b"TPAK")
    out.extend(struct.pack("<4i", 7, 0, file_count, ~(7 << 2)))
    out.extend(struct.pack("<2I", len(names_raw), len(names_comp)))
    out.extend(names_comp)
    while len(out) % 4 != 0:
        out.append(0)

    out.extend(fit_raw)

    out.extend(struct.pack("<I", len(fdt_comp)))
    out.extend(fdt_comp)
    while len(out) % 4 != 0:
        out.append(0)

    out.extend(struct.pack("<2I", len(fct_comp), chunk_count))
    out.extend(fct_comp)
    while len(out) % 4 != 0:
        out.append(0)

    out.extend(raw_chunks)
    out_pak.parent.mkdir(parents=True, exist_ok=True)
    out_pak.write_bytes(out)


def main():
    parser = argparse.ArgumentParser(description="Star Conflict TPAK v7 unpack/repack tool")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_list = sub.add_parser("list", help="List files in a .pak")
    p_list.add_argument("pak", type=Path)

    p_unpack = sub.add_parser("unpack", help="Unpack a .pak to directory")
    p_unpack.add_argument("pak", type=Path)
    p_unpack.add_argument("out_dir", type=Path)

    p_pack = sub.add_parser("pack", help="Pack a directory into a .pak")
    p_pack.add_argument("src_dir", type=Path)
    p_pack.add_argument("out_pak", type=Path)
    p_pack.add_argument("--level", type=int, default=6)

    args = parser.parse_args()
    if args.cmd == "list":
        for name in unpack_tpak(args.pak, Path("."), dry_run=True):
            print(name)
    elif args.cmd == "unpack":
        files = unpack_tpak(args.pak, args.out_dir)
        print(f"Unpacked {len(files)} files to {args.out_dir}")
    elif args.cmd == "pack":
        pack_tpak(args.src_dir, args.out_pak, level=args.level)
        print(f"Packed {args.src_dir} -> {args.out_pak}")


if __name__ == "__main__":
    main()
