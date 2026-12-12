"""CLI: ingest -> dedupe/score in SQLite -> Markdown digest.

Local mode (default, no key needed):
    python -m research_notebook.cli demo
    python -m research_notebook.cli ingest data/sample_posts.json
    python -m research_notebook.cli digest --out digest.md

Archil mode (ARCHIL_API_KEY set + `pip install archil`):
    python -m research_notebook.cli sync-archil   # upload DB+digest, verify via disk.exec
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from .core import Notebook, load_posts

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DB = ROOT / "notebook.db"
SAMPLE = ROOT / "data" / "sample_posts.json"


def _open(args) -> Notebook:
    return Notebook(args.db)


def cmd_ingest(args) -> int:
    nb = _open(args)
    result = nb.ingest(load_posts(args.file), mode="local")
    print(json.dumps({"ingested": result.ingested, "duplicates_merged": result.duplicates,
                      **nb.stats()}, ensure_ascii=False))
    nb.close()
    return 0


def cmd_digest(args) -> int:
    nb = _open(args)
    md = nb.digest_markdown(limit=args.limit)
    nb.close()
    if args.out:
        Path(args.out).write_text(md, encoding="utf-8")
        print(f"digest written to {args.out} ({len(md)} chars)")
    else:
        print(md)
    return 0


def cmd_status(args) -> int:
    nb = _open(args)
    print(json.dumps(nb.stats(), ensure_ascii=False))
    for it in nb.top_items(limit=10):
        print(f"  [{it['score']:6.1f}] {it['verification_status']:<18} {it['title']}")
    nb.close()
    return 0


def cmd_demo(args) -> int:
    """End-to-end local demo on the bundled public sample posts."""
    nb = _open(args)
    result = nb.ingest(load_posts(SAMPLE), mode="demo")
    print(f"ingested={result.ingested} duplicates_merged={result.duplicates} stats={nb.stats()}")
    md = nb.digest_markdown(limit=5)
    out = ROOT / "digest-demo.md"
    out.write_text(md, encoding="utf-8")
    print(f"digest -> {out}\n")
    print(md)
    nb.close()
    return 0


def cmd_sync_archil(args) -> int:
    from . import archil_adapter

    nb = _open(args)
    if nb.stats()["total"] == 0:
        nb.ingest(load_posts(SAMPLE), mode="archil-seed")
    digest = nb.digest_markdown(limit=5)
    nb.close()
    try:
        disk = archil_adapter.get_or_create_disk()
    except archil_adapter.ArchilUnavailable as exc:
        print(f"Archil mode unavailable: {exc}", file=sys.stderr)
        print("Local notebook is ready; set ARCHIL_API_KEY and `pip install archil` to sync.")
        return 2
    info = archil_adapter.sync_to_disk(disk, args.db, digest)
    print(f"uploaded to Archil disk: {info}")
    counts = archil_adapter.verify_on_disk(disk)
    print(f"serverless disk.exec verification (total verified): {counts}")
    if args.sandbox:
        print("sandbox smoke test:", archil_adapter.sandbox_smoke_test().strip())
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="research-notebook", description=__doc__)
    parser.add_argument("--db", default=str(DEFAULT_DB), help="SQLite path (local or disk mount)")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("ingest", help="ingest a JSON file of public posts")
    p.add_argument("file")
    p.set_defaults(func=cmd_ingest)

    p = sub.add_parser("digest", help="generate the daily Markdown digest")
    p.add_argument("--out", default="")
    p.add_argument("--limit", type=int, default=5)
    p.set_defaults(func=cmd_digest)

    sub.add_parser("status", help="show counts and top-scored items").set_defaults(func=cmd_status)
    sub.add_parser("demo", help="run the bundled sample end to end").set_defaults(func=cmd_demo)

    p = sub.add_parser("sync-archil", help="upload DB+digest to an Archil disk and verify server-side")
    p.add_argument("--sandbox", action="store_true", help="also run a persistent-sandbox smoke test")
    p.set_defaults(func=cmd_sync_archil)

    args = parser.parse_args(argv)
    if os.environ.get("ARCHIL_API_KEY") and args.command == "demo":
        print("(ARCHIL_API_KEY detected; demo still runs locally. Use sync-archil to push to Archil.)")
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
