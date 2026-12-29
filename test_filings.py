import copy
import json
import unittest

from filings import ROOT, parse_tables, load_facts, question, answer, run


class FilingTests(unittest.TestCase):
    def setUp(self):
        self.facts = load_facts()

    def test_column_order_and_units(self):
        self.assertEqual(len(self.facts), 42)
        self.assertEqual(self.facts["Microsoft", 2022, "revenue"].value, "198270")
        self.assertEqual(self.facts["Alphabet", 2022, "revenue"].value, "282836")
        self.assertEqual(self.facts["Microsoft", 2024, "diluted_eps"].unit, "USD/share")
        self.assertEqual(self.facts["Alphabet", 2024, "revenue"].period_end, "2024-12-31")

    def test_source_and_conversion(self):
        x = question(self.facts, "What was Microsoft's revenue in FY2024 in USD billion?")
        self.assertEqual((x["status"], x["value"], x["unit"]), ("ANSWERED", "245.122", "USD billion"))
        self.assertEqual(x["evidence"][0]["accession"], "0000950170-24-087843")

    def test_per_share_no_scaling(self):
        self.assertEqual(question(self.facts, "Alphabet diluted EPS in FY2024")["value"], "8.04")
        self.assertEqual(question(self.facts, "Alphabet diluted EPS in FY2024 in USD million")["status"], "ABSTAIN")

    def test_derived_uses_two_operands(self):
        r = question(self.facts, "Microsoft operating margin in FY2024")
        self.assertEqual((r["value"], r["unit"]), ("44.64", "percent"))
        self.assertEqual(len(r["evidence"]), 2)
        self.assertEqual(question(self.facts, "Microsoft revenue growth in FY2022")["status"], "ABSTAIN")

    def test_unknown_and_ambiguous(self):
        for q in ("Microsoft and Alphabet revenue in FY2024", "Microsoft latest revenue",
                  "Microsoft net income Q4 2024", "Microsoft revenue in FY2025",
                  "Apple revenue in FY2024", "Alphabet EPS in FY2024",
                  "Microsoft revenue and net income in FY2024"):
            self.assertEqual(question(self.facts, q)["status"], "ABSTAIN")

    def test_duplicate_or_conflicting_fact(self):
        tables = json.loads((ROOT / "data/filing_tables.json").read_text())
        with self.assertRaises(ValueError):
            parse_tables(tables + [tables[0]])
        mutated = copy.deepcopy(tables)
        mutated[0]["rows"][0]["values"].pop()
        with self.assertRaises(ValueError):
            parse_tables(mutated)

    def test_unit_provenance_validation(self):
        tables = json.loads((ROOT / "data/filing_tables.json").read_text())
        tables[0]["rows"][0]["unit"] = "USD/share"
        with self.assertRaises(ValueError):
            parse_tables(tables)
        tables = json.loads((ROOT / "data/filing_tables.json").read_text())
        tables[1]["source"] = tables[0]["source"]
        with self.assertRaises(ValueError):
            parse_tables(tables)

    def test_cases_all_pass(self):
        r = run()
        self.assertEqual(r["cases"], r["passed"])
        self.assertGreater(r["abstain_expected"], 10)
        self.assertGreater(r["answer_expected"], 40)


if __name__ == "__main__":
    unittest.main()
