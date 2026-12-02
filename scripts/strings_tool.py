#!/usr/bin/env python3
"""Export/import Star Conflict string.txt dictionaries to/from CSV or JSON."""

import argparse
import csv
import json
import re
from pathlib import Path

LINE_RE = re.compile(r'^"([^"]*)"\t"(.*)"$')


def parse_string_txt(path: Path) -> list[tuple[str, str]]:
    entries: list[tuple[str, str]] = []
    for raw_line in path.read_text(encoding="utf-8-sig").splitlines():
        if not raw_line.strip():
            continue
        m = LINE_RE.match(raw_line)
        if m:
            entries.append((m.group(1), m.group(2)))
    return entries


def _sanitize_value(val: str) -> str:
    val = val.replace("\r\n", "|").replace("\n", "|").replace("\r", "|")
    val = val.replace("\t", " ").replace('"', "”")
    return val


def write_string_txt(path: Path, entries: list[tuple[str, str]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = [f'"{k}"\t"{_sanitize_value(v)}"' for k, v in entries]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def cmd_export(en_path: Path, zh_path: Path | None, out_path: Path, fmt: str) -> None:
    en_entries = parse_string_txt(en_path)
    zh_map = dict(parse_string_txt(zh_path)) if zh_path and zh_path.exists() else {}

    out_path.parent.mkdir(parents=True, exist_ok=True)
    if fmt == "json":
        rows = [
            {
                "key": k,
                "english": v,
                "chinese": zh_map.get(k, ""),
                "japanese": "",
            }
            for k, v in en_entries
        ]
        out_path.write_text(json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf-8")
    else:
        with out_path.open("w", encoding="utf-8-sig", newline="") as f:
            writer = csv.writer(f)
            writer.writerow(["key", "english", "chinese", "japanese"])
            for k, v in en_entries:
                writer.writerow([k, v, zh_map.get(k, ""), ""])
    print(f"Exported {len(en_entries)} entries -> {out_path}")


def cmd_import(en_path: Path, trans_paths: list[Path], out_path: Path) -> None:
    en_entries = parse_string_txt(en_path)
    jp_map: dict[str, str] = {}

    for tp in trans_paths:
        if tp.suffix.lower() == ".json":
            rows = json.loads(tp.read_text(encoding="utf-8-sig"))
            for row in rows:
                jp = (row.get("japanese") or "").strip()
                if jp:
                    jp_map[row["key"]] = jp
        else:
            with tp.open("r", encoding="utf-8-sig", newline="") as f:
                reader = csv.DictReader(f)
                for row in reader:
                    jp = (row.get("japanese") or "").strip()
                    if jp:
                        jp_map[row["key"]] = jp

    merged = [(k, jp_map.get(k, v)) for k, v in en_entries]
    translated_count = sum(1 for k, _ in en_entries if k in jp_map)
    write_string_txt(out_path, merged)
    print(f"Imported {translated_count}/{len(en_entries)} translated entries -> {out_path}")


def main():
    parser = argparse.ArgumentParser(description="Star Conflict string.txt CSV/JSON converter")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_exp = sub.add_parser("export")
    p_exp.add_argument("english_txt", type=Path)
    p_exp.add_argument("out_file", type=Path)
    p_exp.add_argument("--chinese", type=Path, default=None)
    p_exp.add_argument("--format", choices=["csv", "json"], default="csv")

    p_imp = sub.add_parser("import")
    p_imp.add_argument("english_txt", type=Path)
    p_imp.add_argument("out_txt", type=Path)
    p_imp.add_argument("translations", type=Path, nargs="+")

    args = parser.parse_args()
    if args.cmd == "export":
        cmd_export(args.english_txt, args.chinese, args.out_file, args.format)
    elif args.cmd == "import":
        cmd_import(args.english_txt, args.translations, args.out_txt)


if __name__ == "__main__":
    main()
