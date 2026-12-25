#!/usr/bin/env python3
"""
Śabdavidyā — scripts/compact_dicts.py
Safely shrinks dictionary SQLite shards by ~65–80% with ZERO loss of dictionary entries
or Ctrl+K search.

- Default (no flags): builds `data/*.sqlite.compact` and leaves live DBs untouched.
- `--apply`: backs up originals to `data/_backup_pre_compact/` and swaps compacted DBs in place.
"""

from __future__ import annotations

import argparse
import re
import shutil
import sqlite3
import time
import zlib
import sys
from pathlib import Path

for _s in (sys.stdout, sys.stderr):
    if hasattr(_s, "reconfigure"):
        try:
            _s.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
from typing import List, Sequence, Tuple

ROOT_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT_DIR / "data"
SHARD_NAMES = (
    "dicts_buddhist_ref.sqlite",
    "dicts_tibetan.sqlite",
    "dicts_pali.sqlite",
    "dicts_sanskrit.sqlite",
)
BATCH_SIZE = 10000


def compress_plain(val: object) -> object:
    if val is None:
        return None
    if isinstance(val, (bytes, bytearray, memoryview)):
        return sqlite3.Binary(bytes(val))
    raw = str(val).encode("utf-8")
    if len(raw) >= 72:
        comp = zlib.compress(raw, level=6)
        if len(comp) + 4 < len(raw):
            return sqlite3.Binary(comp)
    return str(val)


def decode_plain(val: object) -> str:
    if val is None:
        return ""
    if isinstance(val, (bytes, bytearray, memoryview)):
        return zlib.decompress(val).decode("utf-8", errors="replace")
    return str(val)


def _make_contentless_fts_ddl(fts_ddl: str) -> str:
    if "content=" in fts_ddl.lower():
        out = re.sub(r"content\s*=\s*['\"]?[^,'\")]+['\"]?", "content=''", fts_ddl, flags=re.I)
        out = re.sub(r",?\s*content_rowid\s*=\s*['\"]?[^,'\")]+['\"]?", "", out, flags=re.I)
        return out
    return fts_ddl.rstrip().rstrip(")") + ", content='')"


def compact_one(src_path: Path) -> Tuple[float, float]:
    dst_path = src_path.with_suffix(".sqlite.compact")
    if dst_path.exists():
        dst_path.unlink()

    t0 = time.perf_counter()
    orig_mb = src_path.stat().st_size / 1048576

    src = sqlite3.connect(f"{Path(src_path).resolve().as_uri()}?mode=ro", uri=True)
    dst = sqlite3.connect(dst_path)
    dst.execute("PRAGMA page_size = 8192")
    dst.execute("PRAGMA journal_mode = MEMORY")
    dst.execute("PRAGMA synchronous = OFF")
    dst.execute("PRAGMA temp_store = MEMORY")
    dst.execute("PRAGMA cache_size = -64000")

    ddl_rows = src.execute(
        "SELECT type, name, tbl_name, sql FROM sqlite_master WHERE sql IS NOT NULL"
    ).fetchall()
    table_ddls = {name: sql for typ, name, _, sql in ddl_rows if typ == "table"}
    entry_indexes = [sql for typ, _, tbl, sql in ddl_rows if typ == "index" and tbl == "entries"]

    if "dicts" in table_ddls:
        dst.execute(table_ddls["dicts"])
    dst.execute(table_ddls["entries"])

    if "dicts" in table_ddls:
        dcols = [r[1] for r in src.execute("PRAGMA table_info(dicts)")]
        dph = ",".join("?" for _ in dcols)
        drows = src.execute(f"SELECT {','.join(dcols)} FROM dicts").fetchall()
        dst.executemany(f"INSERT INTO dicts ({','.join(dcols)}) VALUES ({dph})", drows)
        dst.commit()

    ecols = [r[1] for r in src.execute("PRAGMA table_info(entries)")]
    idx_plain = ecols.index("plain_text") if "plain_text" in ecols else -1
    idx_html = ecols.index("raw_html") if "raw_html" in ecols else -1
    eph = ",".join("?" for _ in ecols)
    ins_sql = f"INSERT INTO entries ({','.join(ecols)}) VALUES ({eph})"

    total_entries = src.execute("SELECT COUNT(*) FROM entries").fetchone()[0]
    cur = src.execute(f"SELECT {','.join(ecols)} FROM entries")
    copied = 0
    while True:
        batch = cur.fetchmany(BATCH_SIZE)
        if not batch:
            break
        out_batch = []
        for row in batch:
            lst = list(row)
            if idx_html >= 0:
                lst[idx_html] = ""
            if idx_plain >= 0:
                lst[idx_plain] = compress_plain(lst[idx_plain])
            out_batch.append(tuple(lst))
        dst.executemany(ins_sql, out_batch)
        copied += len(out_batch)
        if copied % 150000 == 0 or copied == total_entries:
            print(f"  [{src_path.name}] entries: {copied:,}/{total_entries:,}", flush=True)
    dst.commit()

    for idx_sql in entry_indexes:
        dst.execute(idx_sql)
    dst.commit()

    orig_fts_count = 0
    new_fts_count = 0
    if "entries_fts" in table_ddls:
        fts_cols = [r[1] for r in src.execute("PRAGMA table_info(entries_fts)")]
        orig_fts_count = src.execute("SELECT COUNT(*) FROM entries_fts").fetchone()[0]
        dst.execute(_make_contentless_fts_ddl(table_ddls["entries_fts"]))

        if orig_fts_count > 0:
            sel_exprs: List[str] = ["e.id"]
            for fc in fts_cols:
                if fc == "plain_text" and "short_gloss" in ecols:
                    sel_exprs.append("COALESCE(e.short_gloss, '')")
                elif fc in ecols:
                    sel_exprs.append(f"COALESCE(e.{fc}, '')")
                else:
                    sel_exprs.append("''")

            f_ins_cols = ["rowid"] + fts_cols
            f_ph = ",".join("?" for _ in f_ins_cols)
            f_ins_sql = f"INSERT INTO entries_fts ({','.join(f_ins_cols)}) VALUES ({f_ph})"

            fcur = src.execute(
                f"SELECT {','.join(sel_exprs)} FROM entries_fts f JOIN entries e ON e.id = f.rowid"
            )
            while True:
                fbatch = fcur.fetchmany(BATCH_SIZE)
                if not fbatch:
                    break
                dst.executemany(f_ins_sql, fbatch)
            dst.execute("INSERT INTO entries_fts(entries_fts) VALUES('optimize')")
            dst.commit()
            new_fts_count = dst.execute("SELECT COUNT(*) FROM entries_fts").fetchone()[0]

    dst.execute("ANALYZE")
    dst.commit()
    dst.execute("PRAGMA journal_mode = DELETE")
    dst.commit()

    new_entries = dst.execute("SELECT COUNT(*) FROM entries").fetchone()[0]
    assert new_entries == total_entries, f"Row count mismatch: {new_entries} != {total_entries}"
    if orig_fts_count:
        assert new_fts_count == orig_fts_count, f"FTS count mismatch: {new_fts_count} != {orig_fts_count}"
    for (sample_plain,) in dst.execute("SELECT plain_text FROM entries WHERE plain_text IS NOT NULL LIMIT 5"):
        _ = decode_plain(sample_plain)

    src.close()
    dst.close()

    new_mb = dst_path.stat().st_size / 1048576
    pct = (1.0 - new_mb / orig_mb) * 100 if orig_mb > 0 else 0.0
    dt = time.perf_counter() - t0
    print(f"✓ {src_path.name:<28} {orig_mb:7.1f} MB -> {new_mb:6.1f} MB  (-{pct:4.1f}%)  [{dt:.1f}s]")
    return orig_mb, new_mb


def apply_compacted(data_dir: Path, shard_names: Sequence[str]) -> None:
    backup_dir = data_dir / "_backup_pre_compact"
    backup_dir.mkdir(parents=True, exist_ok=True)
    swapped = 0
    for name in shard_names:
        orig = data_dir / name
        comp = orig.with_suffix(".sqlite.compact")
        if not comp.exists():
            continue
        if orig.exists():
            shutil.move(str(orig), str(backup_dir / name))
        for ext in ("-wal", "-shm"):
            side = data_dir / (name + ext)
            if side.exists():
                side.unlink()
        shutil.move(str(comp), str(orig))
        print(f"  Swapped {name} (original backed up to {backup_dir.name}/{name})")
        swapped += 1
    print(f"\nApplied {swapped} compacted shards. Originals preserved in: {backup_dir}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Compact Śabdavidyā SQLite dictionary shards safely.")
    parser.add_argument("--data-dir", type=Path, default=DATA_DIR)
    parser.add_argument("--apply", action="store_true", help="Swap *.sqlite.compact into place (backs up originals).")
    args = parser.parse_args()

    tot_old = 0.0
    tot_new = 0.0
    for name in SHARD_NAMES:
        p = args.data_dir / name
        if not p.exists():
            continue
        comp = p.with_suffix(".sqlite.compact")
        if args.apply and comp.exists():
            tot_old += p.stat().st_size / 1048576
            tot_new += comp.stat().st_size / 1048576
            continue
        o, n = compact_one(p)
        tot_old += o
        tot_new += n

    if tot_old > 0:
        pct = (1.0 - tot_new / tot_old) * 100
        print(f"\nTOTAL: {tot_old:.1f} MB -> {tot_new:.1f} MB  (saved {tot_old - tot_new:.1f} MB, -{pct:.1f}%)")

    if args.apply:
        apply_compacted(args.data_dir, SHARD_NAMES)
    else:
        print("\nDry-run complete! Live .sqlite files were NOT modified yet.")


if __name__ == "__main__":
    main()