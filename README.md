# AI情报实测站 · Shared Research Notebook Agent

An agent that turns a firehose of public AI-intel posts into a verified,
deduplicated daily digest — built for the **Archil Holiday Hackathon**
(deadline 2026-12-15 15:59 Beijing time).

**Real user:** the public Telegram channel [@AIQingbaoShice](https://t.me/AIQingbaoShice)
（AI情报实测站）, which publishes verified AI free quotas, APIs, open-source
tools and bounty tasks. Every day the channel operator mines dozens of
channels; the same opportunity appears again and again, amounts and deadlines
drift between reposts, and unverified "rewards" must never be published as
fact. This agent is the shared memory that fixes that.

## What it does

1. **Ingest** public posts as JSON (`title, source, url, amount, deadline,
   conditions, verification_status, risk, summary`).
2. **Dedupe & track verification state** in SQLite: a stable fingerprint
   (normalized title + URL) merges reposts, keeps the richest text, never
   downgrades verification (`verified` / `official-confirmed` / `clue-only`
   / `rejected`), and counts duplicate sightings.
3. **Score** transparently: verification first, then prize value, free /
   no-card bonus, deadline urgency, and hard penalties for deposit-first or
   referral-only "rewards".
4. **Digest**: generate a daily Markdown briefing with a verified section, a
   do-not-publish clue section, and a human confirmation checklist. A human
   approves before anything is posted.

## How it uses Archil

The SQLite notebook is designed to live on an **Archil disk**, so it outlives
any single sandbox and is shared between the mining agent, the digest agent
and the human editor — exactly Archil's "shared disk" model. Integration uses
only documented Python SDK calls (verified against
[docs.archil.com](https://docs.archil.com/) and the `archil` PyPI package,
2026-12-12):

| Archil feature | SDK call used | Role here |
|---|---|---|
| Disks + object API | `archil.create_disk(name=...)`, `archil.get_disk(id)`, `disk.put_object(key, bytes)`, `disk.get_object(key)` | Store `notebook.db` + `digest-latest.md` on the disk without mounting |
| Serverless execution ("serverless tools") | `disk.exec(command)` — microVM with disk mounted at `/mnt/archil` | Run cleaning/scoring queries server-side, next to the data; verify DB counts after sync |
| Persistent sandboxes | `archil.create_sandbox(name=...)`, `sandbox.exec(cmd)`, `sandbox.delete()` | Optional smoke test / long-running digest jobs |
| Agent tools | `disk.agent_tools()` (documented; not wired in this build) | Future: give an LLM agent a filesystem toolset over the notebook disk |
| Branches & checkpoints | Documented for Archil-managed disks (~13 ms checkpoints, writable branch forks) | Roadmap: checkpoint before each digest, branch per editor. The verified Python SDK surface does not expose a checkpoint call, so this build does **not** invent one — checkpointing is available via the `archil` CLI on a mounted disk |

Auth is `ARCHIL_API_KEY` (+ optional `ARCHIL_REGION`, default
`aws-us-east-1`; optional `ARCHIL_DISK_ID` to reuse a disk). No key is stored
in this repo.

**Verified live (2026-12-12):** disk `ai-research-notebook`
(`dsk-00000000002a3cd9`, aws-us-east-1) was created through the Archil
control-plane API, `notebook/notebook.db` (20,480 bytes) and
`notebook/digest-latest.md` were uploaded through the S3-compatible object
API, and a serverless `disk.exec` microVM queried the SQLite database on the
mounted disk (`items 6`, `verified 5`) and read the digest back. Local mode
remains fully functional without Archil.

## Architecture

```
 public channels                shared research notebook              human
 ───────────────                ────────────────────────              ─────
 Telegram posts ──JSON──▶ ingest ─▶ dedupe/merge ─▶ SQLite on Archil disk
 (mining agent)                      │  verification state, scores      │
                                     ▼                                  │
                              disk.exec (serverless microVM,            │
                              disk mounted at /mnt/archil)              │
                              cleaning + scoring queries                │
                                     │                                  │
                                     ▼                                  │
                              daily digest Markdown ──▶ confirm ──▶ publish
                                                              @AIQingbaoShice
 local fallback: same SQLite file + CLI, no account needed
```

## Run it

```bash
# Local mode — no key, no dependencies beyond Python 3.10+
python3 -m research_notebook.cli demo          # sample data end to end
python3 -m research_notebook.cli ingest data/sample_posts.json
python3 -m research_notebook.cli status
python3 -m research_notebook.cli digest --out digest.md

# Tests
python3 -m unittest discover -s tests -v

# Archil mode
pip install archil
export ARCHIL_API_KEY=...            # from the Archil console
export ARCHIL_REGION=aws-us-east-1   # optional
python3 -m research_notebook.cli sync-archil            # upload + serverless verify
python3 -m research_notebook.cli sync-archil --sandbox  # + sandbox smoke test
```

## Data & safety

- Sample data (`data/sample_posts.json`) contains only opportunities already
  published on the public channel (Cognizant, Cloud9 × JetBrains, Superteam ×
  Transit, Archil, Twilio) plus one deliberately unverified clue and one
  duplicate repost to demonstrate merging.
- No credentials, no private chats, no personal data.
- Unverified clues are quarantined in the digest's do-not-publish section;
  nothing is auto-published. Earnings are never guaranteed.

## Layout

```
research_notebook/core.py            ingest, dedupe, scoring, digest (SQLite)
research_notebook/archil_adapter.py  documented Archil SDK calls, isolated
research_notebook/cli.py             demo / ingest / status / digest / sync-archil
data/sample_posts.json               public sample posts
tests/test_notebook.py               7 unit tests
docs/demo-script.md                  3-minute demo narration
docs/x-post-draft.md                 submission post draft
```
