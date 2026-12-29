import json
import tempfile
import unittest
from dataclasses import replace
from decimal import Decimal
from pathlib import Path

from sec_vintage import (ASSETS, DATA, EPS, GOLD, NI, REPORT, REVENUE, Fact, Query,
                         Snapshot, decimal_text, encode_report, evaluate, grade, parse_decimal)


class SecVintageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.snapshot = Snapshot.load()
        cls.ms = Query("0000789019", REVENUE, "USD", "2023-07-01", "2024-06-30",
                       "2024-07-30", "annual")
        cls.apple = Query("0000320193", EPS, "USD/shares", "2018-09-30", "2019-09-28",
                          "2019-10-31", "annual")

    def test_source_snapshot_counts_and_units(self):
        self.assertEqual(len(self.snapshot.facts), 965)
        self.assertEqual(len(self.snapshot.by_series), 11)
        self.assertEqual({f.cik for f in self.snapshot.facts},
                         {"0000789019", "0001652044", "0000320193", "0001318605"})
        self.assertTrue(all(isinstance(f.value, Decimal) for f in self.snapshot.facts))
        self.assertTrue(all(f.end <= f.filed <= self.snapshot.retrieved_date
                            for f in self.snapshot.facts))

    def test_decimal_exact(self):
        self.assertEqual(parse_decimal(Decimal("11.890")), Decimal("11.89"))
        self.assertEqual(decimal_text(Decimal("-0.9800")), "-0.98")
        self.assertEqual(decimal_text(Decimal("245122000000")), "245122000000")
        self.assertEqual(decimal_text(Decimal("0E-20")), "0")
        for bad in (True, 1.1, "1.1", Decimal("NaN"), Decimal("Infinity")):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                parse_decimal(bad)

    def test_as_of_inclusive_and_evidence(self):
        r = self.snapshot.resolve(self.ms)
        self.assertEqual(r.value, "245122000000")
        self.assertEqual(r.accessions, ("0000950170-24-087843",))
        self.assertEqual(r.evidence[0]["filed"], self.ms.as_of)
        self.assertEqual(r.evidence[0]["start"], "2023-07-01")
        self.assertEqual(self.snapshot.resolve(replace(self.ms, as_of="2024-07-29")).reason,
                         "not_yet_filed")

    def test_quarter_vs_ytd(self):
        q = replace(self.ms, start="2023-10-01", end="2023-12-31",
                    as_of="2024-01-30", filing_family="quarterly")
        self.assertEqual(self.snapshot.resolve(q).value, "62020000000")
        self.assertEqual(self.snapshot.resolve(replace(q, start="2023-07-01")).value,
                         "118537000000")
        self.assertEqual(self.snapshot.resolve(q, "end_only").value, "118537000000")

    def test_stock_split_comparatives_and_policy(self):
        original = self.snapshot.resolve(self.apple)
        newer = self.snapshot.resolve(replace(self.apple, as_of="2020-10-30"))
        self.assertEqual((original.value, newer.value), ("11.89", "2.97"))
        self.assertFalse(original.changed_numeric_value)
        self.assertTrue(newer.changed_numeric_value)
        self.assertEqual(self.snapshot.resolve(replace(self.apple, as_of="2023-12-31",
                                                       policy="earliest")).value, "11.89")
        pinned = self.snapshot.resolve(replace(self.apple, as_of="2023-12-31",
                                              accession=original.accessions[0]))
        self.assertEqual(pinned.value, "11.89")
        self.assertTrue(all(d <= "2020-10-30" for d in newer.eligible_vintages))

    def test_instant_annual_and_quarter(self):
        balance = replace(self.ms, tag=ASSETS, start=None)
        self.assertEqual(self.snapshot.resolve(balance).value, "512163000000")
        self.assertEqual(self.snapshot.resolve(replace(balance, start="2023-07-01")).reason,
                         "invalid_period_type")
        q = replace(balance, end="2023-12-31", as_of="2024-01-30", filing_family="quarterly")
        self.assertEqual(self.snapshot.resolve(q).value, "470558000000")

    def test_fy_is_filing_label_not_period(self):
        q = replace(self.ms, start="2021-07-01", end="2022-06-30")
        r = self.snapshot.resolve(q)
        self.assertEqual(r.value, "198270000000")
        self.assertEqual(r.evidence[0]["source_fy"], 2024)
        self.assertEqual(r.evidence[0]["end"], "2022-06-30")

    def test_wrong_contract_abstains_without_evidence(self):
        for changes, reason in [
            ({"unit": "USD/shares"}, "unsupported_unit"),
            ({"tag": "NeverExisted"}, "unknown_concept"),
            ({"start": "2023-07-02"}, "exact_period_not_found"),
            ({"start": None}, "invalid_period_type"),
            ({"end": "2024-6-30"}, "invalid_date"),
            ({"filing_family": "quarterly"}, "filing_family_not_found"),
            ({"as_of": "2026-12-30"}, "beyond_snapshot"),
            ({"tag": []}, "unknown_concept"),
            ({"filing_family": []}, "invalid_query"),
            ({"policy": []}, "invalid_query"),
        ]:
            with self.subTest(changes=changes):
                r = self.snapshot.resolve(replace(self.ms, **changes))
                self.assertEqual((r.status, r.reason, r.value, r.evidence),
                                 ("abstain", reason, None, ()))

    def test_same_day_conflict_controlled_records_and_pinned_resolution(self):
        source = next(f for f in self.snapshot.facts
                      if f.cik == self.ms.cik and f.tag == self.ms.tag
                      and f.start == self.ms.start and f.end == self.ms.end
                      and f.filed == self.ms.as_of and f.form == "10-K")
        # Controlled mutation, not a claim of a real contradictory filing.
        conflict = replace(source, value=source.value + 1, accn="0000950170-24-999999",
                           form="10-K/A")
        s = Snapshot([source, conflict], self.snapshot.retrieved_date,
                     self.snapshot.end_from, self.snapshot.end_through)
        r = s.resolve(self.ms)
        self.assertEqual((r.status, r.reason, r.evidence),
                         ("abstain", "conflicting_selected_vintage", ()))
        self.assertEqual(s.resolve(replace(self.ms, accession=source.accn)).value,
                         decimal_text(source.value))
        # Identical values across same-day filings are corroborating evidence, not a conflict.
        same = replace(conflict, value=source.value)
        s = Snapshot([source, same, same], self.snapshot.retrieved_date,
                     self.snapshot.end_from, self.snapshot.end_through)
        self.assertEqual(len(s.resolve(self.ms).evidence), 2)

    def test_malformed_snapshot_rejected(self):
        source = json.loads(DATA.read_text(encoding="utf-8"))
        mutations = [
            lambda r: r["concepts"][0].update(source="https://example.invalid"),
            lambda r: r["concepts"][0]["units"]["USD"][0].update(val=True),
            lambda r: r["concepts"][0]["units"]["USD"][0].update(filed="2000-01-01"),
            lambda r: r["concepts"][0]["units"]["USD"][0].update(start=None),
        ]
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "snapshot.json"
            for mutate in mutations:
                with self.subTest(mutate=mutate):
                    raw = json.loads(json.dumps(source))
                    mutate(raw)
                    path.write_text(json.dumps(raw), encoding="utf-8")
                    with self.assertRaises(ValueError):
                        Snapshot.load(path)

    def test_exact_grade_rejects_wrong_period_same_value(self):
        r = self.snapshot.resolve(self.ms)
        gold = {"status": "answer", "value": r.value, "accessions": list(r.accessions),
                "filed": self.ms.as_of}
        wrong = replace(r, evidence=({**r.evidence[0], "start": "2023-08-01"},))
        self.assertTrue(grade(r, gold, self.ms))
        self.assertFalse(grade(wrong, gold, self.ms))

    def test_gold_and_deterministic_committed_artifact(self):
        report = evaluate(self.snapshot)
        self.assertEqual(encode_report(report), REPORT.read_text(encoding="utf-8"))
        self.assertEqual(report["metrics"]["strict"]["exact_matches"], 72)
        self.assertEqual(report["metrics"]["strict"]["future_evidence_cases"], 0)
        self.assertEqual(report["metrics"]["strict"]["wrong_period_evidence_cases"], 0)
        self.assertEqual(report["metrics"]["no_as_of"]["future_evidence_cases"], 38)
        self.assertEqual(report["metrics"]["end_only"]["wrong_period_evidence_cases"], 7)


if __name__ == "__main__":
    unittest.main()
