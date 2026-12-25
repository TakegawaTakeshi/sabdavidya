#!/usr/bin/env python3
"""
File 1: Inspect all local .mdx dictionaries in data/mdx/
and auto-generate a starter data/mdx_manifest.json.
"""

from __future__ import annotations

import itertools
import json
import re
import sys

for _s in (sys.stdout, sys.stderr):
    if hasattr(_s, "reconfigure"):
        try:
            _s.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
from pathlib import Path

from bs4 import BeautifulSoup
from opencc import OpenCC

try:
    from mdict_utils.base.readmdict import MDX
except ImportError:
    from readmdict import MDX

ROOT_DIR = Path(__file__).resolve().parent.parent
MDX_DIR = ROOT_DIR / "data" / "mdx"
MANIFEST_PATH = ROOT_DIR / "data" / "mdx_manifest.json"

TIBETAN_RE = re.compile(r"[\u0F00-\u0FFF]")
CJK_RE = re.compile(r"[\u4E00-\u9FFF]")
LATIN_RE = re.compile(r"[A-Za-z]")
VERB_MARKERS = ("ཐ་དད་པ", "ཐ་མི་དད་པ", "འདས་པ", "མ་འོངས་པ", "སྐུལ་ཚིག", "ད་ལྟ་བ", "v.t.", "v.i.")

CC_S2T = OpenCC("s2twp")


def decode_bytes(raw: bytes | str) -> str:
    if isinstance(raw, str):
        return raw
    for enc in ("utf-8", "utf-16", "gb18030", "latin-1"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace")


def strip_html(html: str) -> str:
    soup = BeautifulSoup(html, "lxml")
    return " ".join(soup.get_text(" ").split())


def inspect_single_mdx(mdx_path: Path, sample_limit: int = 250) -> dict:
    mdx = MDX(str(mdx_path))

    raw_title = mdx.header.get(b"Title", b"")
    title = strip_html(decode_bytes(raw_title)).strip() or mdx_path.stem

    total_keys = sum(1 for _ in mdx.keys())

    sample_keys: list[str] = []
    sample_texts: list[str] = []

    for k_bytes, v_bytes in itertools.islice(mdx.items(), sample_limit * 2):
        key = decode_bytes(k_bytes).strip()
        val = decode_bytes(v_bytes).strip()
        if not key or val.startswith("@@@LINK="):
            continue
        sample_keys.append(key)
        sample_texts.append(strip_html(val)[:300])
        if len(sample_keys) >= sample_limit:
            break

    n = max(len(sample_keys), 1)
    tib_keys = sum(1 for k in sample_keys if TIBETAN_RE.search(k))
    cjk_keys = sum(1 for k in sample_keys if CJK_RE.search(k))
    lat_keys = sum(1 for k in sample_keys if LATIN_RE.search(k))

    if tib_keys / n >= 0.4:
        key_encoding = "unicode_tibetan"
    elif lat_keys / n >= 0.4 and cjk_keys / n < 0.2:
        key_encoding = "wylie_or_latin"
    elif cjk_keys / n >= 0.4:
        key_encoding = "chinese"
    else:
        key_encoding = "mixed"

    joined_defs = " ".join(sample_texts)
    tib_chars = len(TIBETAN_RE.findall(joined_defs))
    cjk_chars = len(CJK_RE.findall(joined_defs))
    lat_chars = len(LATIN_RE.findall(joined_defs))
    total_chars = max(tib_chars + cjk_chars + lat_chars, 1)

    cjk_ratio = cjk_chars / total_chars
    lat_ratio = lat_chars / total_chars
    tib_ratio = tib_chars / total_chars

    if cjk_ratio >= 0.25:
        category = "zh"
    elif lat_ratio >= 0.45:
        category = "en"
    elif tib_ratio >= 0.50:
        category = "bo_commentary"
    else:
        category = "mixed"

    # Check if Chinese definitions appear Simplified (OpenCC changes characters)
    cjk_only = "".join(CJK_RE.findall(joined_defs))[:2000]
    converted = CC_S2T.convert(cjk_only) if cjk_only else ""
    diff_chars = sum(1 for a, b in zip(cjk_only, converted) if a != b)
    needs_s2t = bool(cjk_only and (diff_chars / max(len(cjk_only), 1)) > 0.03)

    verb_hits = sum(1 for t in sample_texts if any(m in t for m in VERB_MARKERS))
    has_verb_info = verb_hits >= 3

    return {
        "file": mdx_path.name,
        "title": title,
        "entries": total_keys,
        "key_encoding": key_encoding,
        "category": category,
        "convert_to_hant": needs_s2t,
        "has_verb_info": has_verb_info,
        "enabled": True,
        "priority": 10,
        "sample_keys": sample_keys[:5],
    }


def main() -> None:
    mdx_files = sorted(MDX_DIR.glob("*.mdx"))
    if not mdx_files:
        print(f"No .mdx files found in: {MDX_DIR}")
        print("Place your .mdx files there and re-run this script.")
        sys.exit(1)

    print(f"Found {len(mdx_files)} .mdx file(s) in {MDX_DIR}\n")
    manifest = []

    for idx, path in enumerate(mdx_files, start=1):
        print(f"[{idx}/{len(mdx_files)}] Inspecting: {path.name} ...", flush=True)
        try:
            info = inspect_single_mdx(path)
            info["priority"] = idx * 10
            manifest.append(info)
            print(
                f"    Title: {info['title']} | Entries: {info['entries']:,}\n"
                f"    Keys: {info['key_encoding']} | Category: {info['category']} | "
                f"S->T: {info['convert_to_hant']} | Verbs: {info['has_verb_info']}\n"
                f"    Samples: {', '.join(info['sample_keys'])}\n"
            )
        except Exception as exc:
            print(f"    ERROR reading {path.name}: {exc}\n")

    MANIFEST_PATH.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(f"Saved manifest to: {MANIFEST_PATH}")


if __name__ == "__main__":
    main()
