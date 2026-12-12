"""Archil integration layer (real SDK calls, isolated for local fallback).

Verified against official docs (docs.archil.com, accessed 2026-12-12) and
the `archil` PyPI package (v0.27.0):

- `archil.configure(api_key=..., region=...)` or ARCHIL_API_KEY / ARCHIL_REGION env
- `archil.create_disk(name=...)` -> result with `.disk`; `archil.get_disk("dsk-...")`
- `disk.put_object(key, str|bytes)` / `disk.get_object(key)` -> bytes
  (S3-compatible object API, no mount needed)
- `disk.exec(command)` -> serverless execution: runs the command in a
  microVM with the disk mounted at /mnt/archil (one serverless tool call)
- `archil.create_sandbox(name=...)`, `sandbox.exec(cmd).stdout`, `sandbox.delete()`
- `disk.agent_tools()` -> filesystem toolset for agent frameworks

Branches/checkpoints exist on Archil-managed disks (checkpoint ~13 ms,
branch = writable fork). The Python SDK surface we verified does not expose
a checkpoint call, so this adapter does not invent one; checkpointing can be
done with the `archil` CLI against a mounted disk. See README.

Without ARCHIL_API_KEY (or without the SDK installed) every function here
raises ArchilUnavailable and the CLI stays in local mode.
"""
from __future__ import annotations

import os
from pathlib import Path


class ArchilUnavailable(RuntimeError):
    pass


def _sdk():
    if not os.environ.get("ARCHIL_API_KEY"):
        raise ArchilUnavailable("ARCHIL_API_KEY is not set; running in local mode")
    try:
        import archil  # type: ignore
    except ImportError as exc:
        raise ArchilUnavailable("pip install archil to enable Archil mode") from exc
    archil.configure(
        api_key=os.environ["ARCHIL_API_KEY"],
        region=os.environ.get("ARCHIL_REGION", "aws-us-east-1"),
    )
    return archil


def get_or_create_disk(name: str = "ai-research-notebook"):
    """Open ARCHIL_DISK_ID if set, otherwise create a named disk."""
    archil = _sdk()
    disk_id = os.environ.get("ARCHIL_DISK_ID")
    if disk_id:
        return archil.get_disk(disk_id)
    return archil.create_disk(name=name).disk


def sync_to_disk(disk, db_path: str | Path, digest_md: str) -> dict:
    """Upload the SQLite notebook + digest to the disk via the object API."""
    db_bytes = Path(db_path).read_bytes()
    disk.put_object("notebook/notebook.db", db_bytes)
    disk.put_object("notebook/digest-latest.md", digest_md)
    return {"db_bytes": len(db_bytes), "digest_chars": len(digest_md)}


def verify_on_disk(disk) -> str:
    """Serverless execution: query the SQLite DB on the mounted disk.

    disk.exec runs in an Archil microVM with the disk at /mnt/archil, so
    this proves the database is readable server-side without any local
    mount -- the same path an agent loop would use as a bash tool.
    """
    cmd = (
        "python3 -c \"import sqlite3; "
        "c=sqlite3.connect('/mnt/archil/notebook/notebook.db'); "
        "print(c.execute('SELECT COUNT(*) FROM items').fetchone()[0], "
        "c.execute(\\\"SELECT COUNT(*) FROM items WHERE verification_status "
        "IN ('verified','official-confirmed')\\\").fetchone()[0])\""
    )
    result = disk.exec(cmd)
    stdout = getattr(result, "stdout", "") or ""
    if isinstance(stdout, bytes):
        stdout = stdout.decode("utf-8", "replace")
    return stdout.strip()


def sandbox_smoke_test() -> str:
    """Optional: prove persistent-sandbox execution, then clean up."""
    archil = _sdk()
    sandbox = archil.create_sandbox(name="research-notebook-smoke")
    try:
        out = sandbox.exec("uname -a && python3 --version").stdout
        return out.decode() if isinstance(out, bytes) else str(out)
    finally:
        sandbox.delete()
