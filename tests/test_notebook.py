import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from research_notebook.core import Notebook, fingerprint, load_posts, parse_amount_usd, score_item

ROOT = Path(__file__).resolve().parent.parent


class TestNotebook(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.nb = Notebook(Path(self.tmp.name) / "test.db")

    def tearDown(self):
        self.nb.close()
        self.tmp.cleanup()

    def test_ingest_dedupes_sample(self):
        posts = load_posts(ROOT / "data" / "sample_posts.json")
        result = self.nb.ingest(posts)
        self.assertEqual(result.ingested, 6)
        self.assertEqual(result.duplicates, 1)
        stats = self.nb.stats()
        self.assertEqual(stats["total"], 6)
        self.assertEqual(stats["verified"], 5)
        self.assertEqual(stats["duplicate_sightings"], 1)

    def test_reingest_is_idempotent(self):
        posts = load_posts(ROOT / "data" / "sample_posts.json")
        self.nb.ingest(posts)
        again = self.nb.ingest(posts)
        self.assertEqual(again.ingested, 0)
        self.assertEqual(self.nb.stats()["total"], 6)

    def test_fingerprint_stable_and_title_sensitive(self):
        a = {"title": "Archil  Holiday   Hackathon", "url": "https://archil.com/holiday-hackathon/"}
        b = {"title": "archil holiday hackathon", "url": "https://archil.com/holiday-hackathon"}
        c = {"title": "Other", "url": "https://archil.com/holiday-hackathon"}
        self.assertEqual(fingerprint(a), fingerprint(b))
        self.assertNotEqual(fingerprint(a), fingerprint(c))

    def test_scoring_verified_beats_clue_and_risk_penalized(self):
        verified = {"title": "X", "amount": "$30,000 pool", "conditions": "Free entry",
                    "verification_status": "verified", "deadline": "2027-01-26T09:00:00+08:00"}
        clue = {"title": "Y", "amount": "250 USDT/week", "verification_status": "clue-only",
                "risk": "requires deposit / 充值 first"}
        self.assertGreater(score_item(verified), score_item(clue))
        self.assertLess(score_item(clue), 20)

    def test_parse_amount(self):
        self.assertEqual(parse_amount_usd("$10,000 pool"), 10000)
        self.assertEqual(parse_amount_usd("1,000 USDC"), 1000)
        self.assertEqual(parse_amount_usd("$100 credit"), 100)
        self.assertEqual(parse_amount_usd(""), 0)

    def test_digest_structure(self):
        self.nb.ingest(load_posts(ROOT / "data" / "sample_posts.json"))
        md = self.nb.digest_markdown(limit=5)
        self.assertIn("AI 情报每日摘要", md)
        self.assertIn("已核实 · 优先发布", md)
        self.assertIn("人工确认清单", md)
        self.assertIn("Archil Holiday Hackathon", md)
        # clue-only item must appear only in the do-not-publish section
        verified_section = md.split("线索 · 待核实")[0]
        self.assertNotIn("daily chat activity rewards", verified_section)

    def test_top_items_sorted_by_score(self):
        self.nb.ingest(load_posts(ROOT / "data" / "sample_posts.json"))
        scores = [it["score"] for it in self.nb.top_items(limit=10)]
        self.assertEqual(scores, sorted(scores, reverse=True))


if __name__ == "__main__":
    unittest.main()
