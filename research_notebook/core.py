"""Core logic: ingest public intel posts, dedupe in SQLite, score, digest.

The SQLite file is designed to live on an Archil disk (mounted at
/mnt/archil in serverless execution / sandboxes), so the same database
outlives any single sandbox and can be shared between agents and humans.
Locally it is just a regular file -- no Archil account required.
"""
from __future__ import annotations

import hashlib
import json
import re
import sqlite3
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

VERIFICATION_STATES = ("verified", "official-confirmed", "clue-only", "rejected")

SCHEMA = """
CREATE TABLE IF NOT EXISTS items (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    fingerprint TEXT NOT NULL UNIQUE,
    title TEXT NOT NULL,
    source TEXT NOT NULL DEFAULT '',
    url TEXT NOT NULL DEFAULT '',
    amount TEXT NOT NULL DEFAULT '',
    deadline TEXT NOT NULL DEFAULT '',
    conditions TEXT NOT NULL DEFAULT '',
    verification_status TEXT NOT NULL DEFAULT 'clue-only',
    risk TEXT NOT NULL DEFAULT '',
    summary TEXT NOT NULL DEFAULT '',
    score REAL NOT NULL DEFAULT 0,
    seen_count INTEGER NOT NULL DEFAULT 1,
    first_seen_at TEXT NOT NULL,
    last_seen_at TEXT NOT NULL,
    published INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ran_at TEXT NOT NULL,
    mode TEXT NOT NULL,
    ingested INTEGER NOT NULL,
    duplicates INTEGER NOT NULL,
    note TEXT NOT NULL DEFAULT ''
);
"""


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "").strip().lower())


def fingerprint(item: dict) -> str:
    """Stable dedupe key from normalized title + URL host/path."""
    url = _norm(item.get("url", "")).rstrip("/")
    key = f"{_norm(item.get('title', ''))}|{url}"
    return hashlib.sha256(key.encode("utf-8")).hexdigest()[:24]


def parse_amount_usd(amount: str) -> float:
    """Best-effort USD value from strings like '$10,000 pool' or '1,000 USDC'."""
    if not amount:
        return 0.0
    m = re.search(r"([\d][\d,]*(?:\.\d+)?)\s*(k|m)?", amount.replace("$", " "), re.I)
    if not m:
        return 0.0
    value = float(m.group(1).replace(",", ""))
    suffix = (m.group(2) or "").lower()
    if suffix == "k":
        value *= 1_000
    elif suffix == "m":
        value *= 1_000_000
    return value


def score_item(item: dict, now: datetime | None = None) -> float:
    """Transparent scoring: verification first, then value, urgency, risk."""
    now = now or datetime.now(timezone.utc)
    score = 0.0
    status = item.get("verification_status", "clue-only")
    score += {"verified": 40, "official-confirmed": 35, "clue-only": 5, "rejected": -100}.get(status, 0)
    usd = parse_amount_usd(item.get("amount", ""))
    if usd:
        score += min(30.0, 6.0 * (len(str(int(usd))) - 2)) if usd >= 100 else 3.0
    text = " ".join(str(item.get(k, "")) for k in ("conditions", "summary", "title")).lower()
    if "free" in text or "免费" in text:
        score += 10
    if "no credit card" in text or "no card" in text or "无需绑卡" in text:
        score += 5
    deadline = item.get("deadline", "")
    try:
        dl = datetime.fromisoformat(deadline.replace("Z", "+00:00"))
        if dl.tzinfo is None:
            dl = dl.replace(tzinfo=timezone.utc)
        days = (dl - now).days
        if days < 0:
            score -= 50  # expired
        elif days <= 7:
            score += 15  # urgent but actionable
        elif days <= 30:
            score += 8
    except (ValueError, AttributeError):
        pass
    risk = (item.get("risk") or "").lower()
    for flag in ("deposit", "recharge first", "充值", "拉人头", "referral-only", "绑卡"):
        if flag in risk:
            score -= 20
    return round(score, 2)


@dataclass
class IngestResult:
    ingested: int = 0
    duplicates: int = 0
    items: list = field(default_factory=list)


class Notebook:
    """SQLite-backed shared research notebook (local file or Archil disk)."""

    def __init__(self, db_path: str | Path):
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(str(self.db_path))
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript(SCHEMA)
        self.conn.commit()

    def close(self) -> None:
        self.conn.close()

    def ingest(self, posts: list[dict], mode: str = "local") -> IngestResult:
        result = IngestResult()
        now = datetime.now(timezone.utc).isoformat()
        for post in posts:
            if not post.get("title"):
                continue
            status = post.get("verification_status", "clue-only")
            if status not in VERIFICATION_STATES:
                status = "clue-only"
            item = {**post, "verification_status": status}
            fp = fingerprint(item)
            existing = self.conn.execute(
                "SELECT * FROM items WHERE fingerprint = ?", (fp,)
            ).fetchone()
            if existing:
                # Merge: keep the richer text, never downgrade verification.
                rank = {"rejected": 0, "clue-only": 1, "official-confirmed": 2, "verified": 3}
                merged = dict(existing)
                for key in ("amount", "deadline", "conditions", "risk", "summary", "source"):
                    if len(str(item.get(key, ""))) > len(str(merged.get(key, ""))):
                        merged[key] = item[key]
                if rank[status] > rank[merged["verification_status"]]:
                    merged["verification_status"] = status
                self.conn.execute(
                    "UPDATE items SET seen_count = seen_count + 1, last_seen_at = ?, "
                    "verification_status = ?, amount = ?, deadline = ?, conditions = ?, "
                    "risk = ?, summary = ?, score = ? WHERE fingerprint = ?",
                    (now, merged["verification_status"], merged["amount"], merged["deadline"],
                     merged["conditions"], merged["risk"], merged["summary"],
                     score_item(merged), fp),
                )
                result.duplicates += 1
            else:
                self.conn.execute(
                    "INSERT INTO items (fingerprint, title, source, url, amount, deadline, "
                    "conditions, verification_status, risk, summary, score, first_seen_at, "
                    "last_seen_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (fp, item["title"], item.get("source", ""), item.get("url", ""),
                     item.get("amount", ""), item.get("deadline", ""),
                     item.get("conditions", ""), status, item.get("risk", ""),
                     item.get("summary", ""), score_item(item), now, now),
                )
                result.ingested += 1
        self.conn.execute(
            "INSERT INTO runs (ran_at, mode, ingested, duplicates) VALUES (?,?,?,?)",
            (now, mode, result.ingested, result.duplicates),
        )
        self.conn.commit()
        result.items = self.top_items(limit=50)
        return result

    def top_items(self, limit: int = 10, only_verified: bool = False) -> list[dict]:
        sql = "SELECT * FROM items WHERE verification_status != 'rejected'"
        if only_verified:
            sql += " AND verification_status IN ('verified','official-confirmed')"
        sql += " ORDER BY score DESC, deadline ASC LIMIT ?"
        return [dict(r) for r in self.conn.execute(sql, (limit,))]

    def stats(self) -> dict:
        row = self.conn.execute(
            "SELECT COUNT(*) AS total, "
            "SUM(verification_status IN ('verified','official-confirmed')) AS verified, "
            "SUM(seen_count - 1) AS duplicate_sightings FROM items"
        ).fetchone()
        return {
            "total": row["total"] or 0,
            "verified": row["verified"] or 0,
            "duplicate_sightings": row["duplicate_sightings"] or 0,
        }

    def digest_markdown(self, limit: int = 5, channel: str = "@AIQingbaoShice") -> str:
        today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        stats = self.stats()
        lines = [
            f"# AI 情报每日摘要 · {today}",
            "",
            f"> 由共享研究笔记本 Agent 生成，供 {channel} 人工确认后发布。"
            f"库中共 {stats['total']} 条（已核实 {stats['verified']} 条，"
            f"重复帖已合并 {stats['duplicate_sightings']} 次）。不保证收益。",
            "",
            "## 已核实 · 优先发布",
            "",
        ]
        verified = self.top_items(limit=limit, only_verified=True)
        if not verified:
            lines.append("_暂无已核实条目。_")
        for i, it in enumerate(verified, 1):
            lines += [
                f"### {i}. {it['title']}（评分 {it['score']:.0f}）",
                f"- 金额/额度：{it['amount'] or '未注明'}",
                f"- 截止：{it['deadline'] or '未注明'}",
                f"- 条件：{it['conditions'] or '未注明'}",
                f"- 来源：{it['source']} {it['url']}".rstrip(),
                f"- 实测状态：{it['verification_status']}",
                f"- 风险：{it['risk'] or '无特别提示'}",
                f"- 摘要：{it['summary']}",
                "",
            ]
        clues = [it for it in self.top_items(limit=limit + 5)
                 if it["verification_status"] == "clue-only"][:3]
        lines += ["## 线索 · 待核实（不要直接发布）", ""]
        if not clues:
            lines.append("_暂无待核实线索。_")
        for it in clues:
            lines.append(f"- {it['title']}（来源：{it['source']}，评分 {it['score']:.0f}）")
        lines += [
            "",
            "## 人工确认清单",
            "- [ ] 逐条打开官方来源复核金额、截止与资格",
            "- [ ] 确认无绑卡/充值要求，或已在帖中标注",
            "- [ ] 删除过期条目后再发布",
            "",
        ]
        return "\n".join(lines)


def load_posts(path: str | Path) -> list[dict]:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if isinstance(data, dict):
        data = data.get("posts", [])
    if not isinstance(data, list):
        raise ValueError("input JSON must be a list of posts or {'posts': [...]}")
    return data
