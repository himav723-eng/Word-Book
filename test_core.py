import json
import sys
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core import export, plotting, search
from core.api_client import ApiUnavailable, lookup_word, parse_api_payload, save_cache
from core.importer import ImportFormatError, import_csv
from core.models import LookupRecord
from core.storage import load_records, save_records
from core.summary import compute_summary, generate_alerts
from core.validation import ValidationError, clean_category, clean_word

NOW = datetime(2026, 11, 23, 12, 0)


def rec(word="word", status="found", days_ago=0, **kw):
    kw.setdefault("definition", "a def" if status == "found" else "")
    return LookupRecord(word=word, status=status,
                        looked_up_at=(NOW - timedelta(days=days_ago)).isoformat(timespec="seconds"), **kw)


class ValidationTests(unittest.TestCase):
    def test_accepts_valid(self):
        self.assertEqual(clean_word("  Serendipity "), "serendipity")
        self.assertEqual(clean_word("well-being"), "well-being")
        self.assertEqual(clean_word("o\u2019clock"), "o'clock")
        self.assertEqual(clean_word("a"), "a")

    def test_rejects_bad(self):
        for bad in ["", "   ", None, "two words", "abc123", "123", "x" * 46, "--", "-a", "a--b", "hi!", "a_b"]:
            with self.assertRaises(ValidationError, msg=repr(bad)):
                clean_word(bad)

    def test_category(self):
        self.assertEqual(clean_category(""), "general")
        self.assertEqual(clean_category("  Daily   Life "), "daily life")
        with self.assertRaises(ValidationError):
            clean_category("x" * 31)
        with self.assertRaises(ValidationError):
            clean_category("bad/category")


class ApiTests(unittest.TestCase):
    payload = [{"word": "hi", "phonetic": "/haɪ/", "meanings": [
        {"partOfSpeech": "noun", "synonyms": ["hello"], "definitions": [
            {"definition": "A greeting.", "example": "Say hi."}, {"definition": "Another."}, {"definition": "Third."}]}]}]

    def test_parse(self):
        phonetic, meanings = parse_api_payload(self.payload)
        self.assertEqual(phonetic, "/haɪ/")
        self.assertEqual(len(meanings), 2)
        self.assertEqual(meanings[0]["synonyms"], ["hello"])

    def test_parse_garbage(self):
        for bad in [None, [], {"title": "No Definitions Found"}, [{"meanings": []}]]:
            with self.assertRaises(ApiUnavailable):
                parse_api_payload(bad)

    def test_online_success_updates_cache(self):
        with tempfile.TemporaryDirectory() as d:
            cache = Path(d) / "c.json"
            res = lookup_word("hi", cache_path=cache, fetcher=lambda w: parse_api_payload(self.payload))
            self.assertEqual((res.status, res.source), ("found", "api"))
            self.assertIn("hi", json.loads(cache.read_text()))

    def test_not_found(self):
        res = lookup_word("zzzz", fetcher=lambda w: None)
        self.assertEqual(res.status, "not_found")

    def test_network_failure_falls_back_to_cache(self):
        def boom(w): raise ApiUnavailable("timeout")
        with tempfile.TemporaryDirectory() as d:
            cache = Path(d) / "c.json"
            save_cache({"hi": {"phonetic": "", "meanings": [{"part_of_speech": "noun", "definition": "x",
                                                              "example": "", "synonyms": []}]}}, cache)
            res = lookup_word("hi", cache_path=cache, fetcher=boom)
            self.assertEqual((res.status, res.source), ("found", "cache"))
            res = lookup_word("unknown", cache_path=cache, fetcher=boom)
            self.assertEqual(res.status, "unavailable")

    def test_offline_never_calls_api(self):
        def boom(w): raise AssertionError("should not be called")
        with tempfile.TemporaryDirectory() as d:
            res = lookup_word("hi", offline=True, cache_path=Path(d) / "none.json", fetcher=boom)
            self.assertEqual(res.status, "unavailable")


class StorageTests(unittest.TestCase):
    def test_round_trip(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "r.json"
            save_records([rec("alpha", synonyms=["a", "b"])], p)
            records, notes = load_records(p)
            self.assertEqual(notes, [])
            self.assertEqual(records[0].synonyms, ["a", "b"])

    def test_missing_file_creates_template(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "sub" / "r.json"
            records, notes = load_records(p)
            self.assertEqual(records, [])
            self.assertTrue(p.exists() and notes)

    def test_corrupt_file_backed_up(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "r.json"
            p.write_text("{not json", encoding="utf-8")
            records, notes = load_records(p)
            self.assertEqual(records, [])
            self.assertTrue(list(Path(d).glob("r.json.corrupt-*.bak")))
            self.assertEqual(load_records(p)[0], [])       # clean file now readable

    def test_bad_records_skipped(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "r.json"
            good = rec("ok").to_dict()
            p.write_text(json.dumps({"records": [good, {"word": ""}, "junk", {**good, "status": "weird"}]}))
            records, notes = load_records(p)
            self.assertEqual(len(records), 1)
            self.assertEqual(len(notes), 3)


class SearchTests(unittest.TestCase):
    def setUp(self):
        self.data = [rec("apple", category="food", definition="a fruit", synonyms=["pome"]),
                     rec("brick", category="work", days_ago=5),
                     rec("zzz", status="not_found", category="work", days_ago=10)]

    def test_keyword_hits_definition_and_synonyms(self):
        self.assertEqual([r.word for r in search.filter_records(self.data, "fruit")], ["apple"])
        self.assertEqual([r.word for r in search.filter_records(self.data, "POME")], ["apple"])

    def test_category_status_dates(self):
        self.assertEqual(len(search.filter_records(self.data, categories=["work"])), 2)
        self.assertEqual(len(search.filter_records(self.data, status="not_found")), 1)
        self.assertEqual(len(search.filter_records(self.data, date_from=(NOW - timedelta(days=6)).date())), 2)

    def test_sort_and_paginate(self):
        self.assertEqual(search.sort_records(self.data, "Word A-Z")[0].word, "apple")
        items, pages, page = search.paginate(list(range(25)), 99, 10)
        self.assertEqual((len(items), pages, page), (5, 3, 3))
        self.assertEqual(search.paginate([], 1, 10), ([], 1, 1))


class SummaryTests(unittest.TestCase):
    def test_empty(self):
        s = compute_summary([], NOW)
        self.assertEqual((s["total"], s["status"]), (0, "healthy"))

    def test_metrics(self):
        data = [rec("a", synonyms=["x", "y"]), rec("a"), rec("b", status="not_found")]
        s = compute_summary(data, NOW)
        self.assertEqual((s["total"], s["unique_words"], s["found"], s["not_found"]), (3, 2, 2, 1))
        self.assertAlmostEqual(s["avg_synonyms"], 1.0)
        self.assertEqual(s["top_words"][0], ("a", 2))

    def test_alerts(self):
        data = [rec(f"w{i}", status="not_found", days_ago=9 - i) for i in range(9)]
        codes = {a.code for a in generate_alerts(data, NOW)}
        self.assertIn("not_found_rate", codes)
        self.assertIn("failure_streak", codes)
        self.assertEqual(compute_summary(data, NOW)["status"], "critical")
        self.assertIn("repeat_lookup", {a.code for a in generate_alerts([rec("x")] * 4, NOW)})
        self.assertIn("anomaly_long_word", {a.code for a in generate_alerts([rec("q" * 31)], NOW)})
        self.assertIn("stale", {a.code for a in generate_alerts([rec("x", days_ago=20)], NOW)})
        self.assertIn("anomaly_no_definition", {a.code for a in generate_alerts([rec("x", definition="")], NOW)})


class ImportTests(unittest.TestCase):
    CSV = ("word,category,definition,looked_up_at\n"
           "good,work,A def,2026-11-01\n"
           ",work,Blank word,2026-11-01\n"
           "abc1,work,Digits,2026-11-01\n"
           "late,work,Bad date,tomorrow\n"
           "nodef,work,,2026-11-01\n"
           "good,work,Dup,2026-11-01\n")

    def test_row_errors(self):
        res = import_csv(self.CSV)
        self.assertEqual(res.total_rows, 6)
        self.assertEqual([r.word for r in res.records], ["good"])
        self.assertEqual([e.row for e in res.errors], [3, 4, 5, 6, 7])
        self.assertIn("row,word,reason", res.error_log_csv())

    def test_enrich_from_cache(self):
        with tempfile.TemporaryDirectory() as d:
            cache = Path(d) / "c.json"
            save_cache({"nodef": {"phonetic": "", "meanings": [{"part_of_speech": "noun", "definition": "from cache",
                                                                 "example": "", "synonyms": []}]}}, cache)
            res = import_csv(self.CSV, enrich=True, offline=True, cache_path=cache)
            self.assertIn("nodef", [r.word for r in res.records])

    def test_format_errors(self):
        for bad in ["", "name,def\nx,y\n", b"\xff\xfe\x00bad"]:
            with self.assertRaises(ImportFormatError):
                import_csv(bad)


class ExportTests(unittest.TestCase):
    def test_exports(self):
        data = [rec("alpha", synonyms=["a"]), rec("beta", status="not_found")]
        s = compute_summary(data, NOW)
        self.assertIn("alpha", export.build_markdown(data, s))
        self.assertIn("AUDIT LOG", export.build_audit_log(data, s))
        self.assertTrue(export.records_to_csv(data).startswith("word,category"))
        with tempfile.TemporaryDirectory() as d:
            paths = export.write_report_bundle(data, s, d)
            self.assertEqual(len(paths), 4 + 5)
            self.assertTrue(all(p.stat().st_size > 0 for p in paths))

    def test_charts_with_no_data(self):
        for fig in plotting.all_charts(compute_summary([], NOW)).values():
            self.assertIsNotNone(fig)


if __name__ == "__main__":
    unittest.main()
