#!/usr/bin/env python3
"""Batch-translate all_strings.csv into Japanese using Gemini API or OpenAI-compatible API (stdlib only).

Features:
- Deduplicates identical English strings (29,537 unique out of 41,620 rows).
- Preserves $placeholder$ tokens and '|' line breaks.
- Detects and rejects Simplified Chinese leakage from multilingual LLMs.
- Saves progress periodically and safely on Ctrl+C (resume-safe).
"""

import argparse
import csv
import json
import os
import re
import time
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path

# Simplified Chinese characters / particles that never appear in Japanese
CN_ONLY_CHARS = set("的了这们为么与对说会着过里还进没从给让把被将已使只因虽但在")


def looks_like_chinese(text: str) -> bool:
    if not text:
        return False
    has_hira = any("\u3041" <= c <= "\u3096" for c in text)
    # Any CJK kanji outside JIS (cp932) is almost certainly Simplified Chinese
    for ch in text:
        if "\u4e00" <= ch <= "\u9fff":
            try:
                ch.encode("cp932")
            except UnicodeEncodeError:
                return True
    if any(c in CN_ONLY_CHARS for c in text):
        if not has_hira and len(text) > 6:
            return True
        if any(c in "这们为么与对说会着过里还进没从给让把被将" for c in text):
            return True
    # Sentence (>12 chars) with CJK kanji but zero Hiragana/Katakana
    if len(text) > 12:
        has_kana = any("\u3041" <= c <= "\u30ff" for c in text)
        has_cjk = any("\u4e00" <= c <= "\u9fff" for c in text)
        if has_cjk and not has_kana:
            return True
    return False


def call_gemini(api_key: str, model: str, batch: list[tuple[str, str]]) -> dict[str, str]:
    prompt_items = [{"id": idx, "en": en} for idx, (_, en) in enumerate(batch)]
    system_inst = (
        "You are localizing the sci-fi space combat MMO 'Star Conflict' into natural Japanese (日本語). "
        "Translate each 'en' field to natural Japanese using hiragana, katakana, and Japanese kanji. "
        "NEVER output Chinese (Simplified or Traditional). "
        "Keep all $...$ placeholders, %s/%d formatters, HTML/color tags, and '|' newline markers intact. "
        'Return ONLY a JSON array of objects: [{"id": 0, "jp": "..."}, ...].'
    )
    payload = {
        "systemInstruction": {"parts": [{"text": system_inst}]},
        "contents": [{"parts": [{"text": json.dumps(prompt_items, ensure_ascii=False)}]}],
        "generationConfig": {"responseMimeType": "application/json", "temperature": 0.2},
    }
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=90) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    text = data["candidates"][0]["content"]["parts"][0]["text"]
    parsed = json.loads(text)
    out: dict[str, str] = {}
    for item in parsed:
        idx = int(item["id"])
        if 0 <= idx < len(batch):
            jp = str(item["jp"]).strip()
            if jp and not looks_like_chinese(jp):
                out[batch[idx][0]] = jp
    return out


def call_openai_compat(base_url: str, api_key: str, model: str, batch: list[tuple[str, str]]) -> dict[str, str]:
    prompt_items = [{"id": idx, "en": en} for idx, (_, en) in enumerate(batch)]
    system_inst = (
        "You are localizing the sci-fi space combat MMO 'Star Conflict' into natural Japanese (日本語). "
        "Translate each 'en' field into natural Japanese (ひらがな・カタカナ・日本語の漢字). "
        "CRITICAL: NEVER output Chinese (中文/簡体字/繁体字). Output ONLY Japanese. "
        "Keep all $...$ placeholders, %s/%d formatters, and '|' newline markers intact. "
        'Return ONLY a JSON object: {"items": [{"id": 0, "jp": "..."}]}.'
    )
    payload = {
        "model": model,
        "temperature": 0.2,
        "options": {"num_ctx": 4096, "num_predict": 2048, "repeat_penalty": 1.15},
        "response_format": {"type": "json_object"},
        "messages": [
            {"role": "system", "content": system_inst},
            {"role": "user", "content": json.dumps(prompt_items, ensure_ascii=False)},
        ],
    }
    url = base_url.rstrip("/") + "/chat/completions"
    headers = {"Content-Type": "application/json"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    req = urllib.request.Request(url, data=json.dumps(payload).encode("utf-8"), headers=headers, method="POST")
    with urllib.request.urlopen(req, timeout=180) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    text = data["choices"][0]["message"]["content"]
    items = []
    try:
        parsed = json.loads(text)
        items = parsed["items"] if isinstance(parsed, dict) else parsed
    except Exception:
        # Salvage valid {"id": ..., "jp": "..."} pairs even if JSON was truncated
        for m in re.finditer(r'\{\s*"id"\s*:\s*(\d+)\s*,\s*"jp"\s*:\s*"((?:\\.|[^"\\])*)"\s*\}', text):
            try:
                items.append({"id": int(m.group(1)), "jp": json.loads('"' + m.group(2) + '"')})
            except Exception:
                pass
        if not items:
            raise
    out: dict[str, str] = {}
    for item in items:
        idx = int(item["id"])
        if 0 <= idx < len(batch):
            jp = str(item["jp"]).strip()
            if jp and not looks_like_chinese(jp):
                out[batch[idx][0]] = jp
    return out


def save_csv(path: Path, rows: list[dict[str, str]]):
    tmp = path.with_suffix(".tmp")
    with tmp.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=["key", "english", "chinese", "japanese"])
        writer.writeheader()
        writer.writerows(rows)
    tmp.replace(path)


def main():
    parser = argparse.ArgumentParser(description="Batch-translate all_strings.csv to Japanese")
    parser.add_argument("csv_path", type=Path)
    parser.add_argument("--provider", choices=["gemini", "openai"], default="gemini")
    parser.add_argument("--model", default="gemini-2.5-flash")
    parser.add_argument("--base-url", default="http://localhost:11434/v1", help="For openai/ollama provider")
    parser.add_argument("--api-key", default="", help="Or set GEMINI_API_KEY / OPENAI_API_KEY env var")
    parser.add_argument("--batch-size", type=int, default=30)
    parser.add_argument("--save-every", type=int, default=10, help="Save CSV every N batches")
    parser.add_argument("--clean-chinese", action="store_true", help="Clear existing Chinese-leaked translations to re-translate")
    args = parser.parse_args()

    api_key = args.api_key or os.environ.get("GEMINI_API_KEY" if args.provider == "gemini" else "OPENAI_API_KEY", "")
    if args.provider == "gemini" and not api_key:
        raise SystemExit("Error: provide --api-key or set GEMINI_API_KEY")

    with args.csv_path.open("r", encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))

    if args.clean_chinese:
        cleaned = 0
        for r in rows:
            jp = (r.get("japanese") or "").strip()
            if jp and looks_like_chinese(jp):
                r["japanese"] = ""
                cleaned += 1
        print(f"Cleared {cleaned} Chinese-leaked entries for re-translation.")
        save_csv(args.csv_path, rows)

    en_to_jp: dict[str, str] = {}
    for r in rows:
        if (r.get("japanese") or "").strip():
            en_to_jp[r["english"]] = r["japanese"].strip()

    todo_unique = sorted({r["english"] for r in rows if r["english"].strip() and r["english"] not in en_to_jp})
    initial_done = sum(1 for r in rows if (r.get("japanese") or "").strip())
    start_ts = time.time()
    print(f"[{datetime.now():%H:%M:%S}] Total rows: {len(rows)}, already translated unique: {len(en_to_jp)}, remaining unique: {len(todo_unique)}")

    batch_num = 0
    try:
        for start in range(0, len(todo_unique), args.batch_size):
            chunk = [(en, en) for en in todo_unique[start : start + args.batch_size]]
            for attempt in range(3):
                try:
                    if args.provider == "gemini":
                        res = call_gemini(api_key, args.model, chunk)
                    else:
                        res = call_openai_compat(args.base_url, api_key, args.model, chunk)
                    en_to_jp.update(res)
                    break
                except urllib.error.HTTPError as e:
                    body = ""
                    try:
                        body = e.read().decode("utf-8", errors="ignore")
                    except Exception:
                        pass
                    print(f"[{datetime.now():%H:%M:%S}]   Batch {start} attempt {attempt+1} error: {e} | {body}")
                    time.sleep(2 * (attempt + 1))
                except Exception as e:
                    print(f"[{datetime.now():%H:%M:%S}]   Batch {start} attempt {attempt+1} error: {e}")
                    time.sleep(2 * (attempt + 1))

            for r in rows:
                if not (r.get("japanese") or "").strip() and r["english"] in en_to_jp:
                    r["japanese"] = en_to_jp[r["english"]]

            batch_num += 1
            done = sum(1 for r in rows if (r.get("japanese") or "").strip())
            elapsed = max(0.1, time.time() - start_ts)
            gained = done - initial_done
            rate_min = (gained / elapsed) * 60.0
            eta_str = f", ETA ~{(len(rows) - done) / rate_min:.0f}m" if rate_min > 0.1 else ""
            now_str = f"[{datetime.now():%H:%M:%S}]"

            if batch_num % args.save_every == 0:
                save_csv(args.csv_path, rows)
                print(f"{now_str} Progress (saved): {done}/{len(rows)} rows ({rate_min:.0f} rows/min{eta_str})")
            else:
                print(f"{now_str} Progress: {done}/{len(rows)} rows ({rate_min:.0f} rows/min{eta_str})")
    finally:
        save_csv(args.csv_path, rows)
        done = sum(1 for r in rows if (r.get("japanese") or "").strip())
        print(f"[{datetime.now():%H:%M:%S}] Saved final progress: {done}/{len(rows)} rows translated")


if __name__ == "__main__":
    main()
