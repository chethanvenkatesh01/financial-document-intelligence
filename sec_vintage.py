"""Point-in-time lookup of a bounded SEC companyconcept snapshot; no live API calls."""
from __future__ import annotations

import argparse
import json
import re
from collections import Counter, defaultdict
from dataclasses import asdict, dataclass
from datetime import date
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data/sec_companyconcept_2018_2024.json"
GOLD = ROOT / "data/sec_vintage_gold.json"
REPORT = ROOT / "results/sec_vintage_evaluation.json"
REVENUE = "RevenueFromContractWithCustomerExcludingAssessedTax"
EPS = "EarningsPerShareDiluted"
NI = "NetIncomeLoss"
OI = "OperatingIncomeLoss"
ASSETS = "Assets"
# Canonical period semantics, not guesses from fiscal-year labels.
CONCEPTS = {REVENUE: ("USD", "duration"), NI: ("USD", "duration"),
            OI: ("USD", "duration"), EPS: ("USD/shares", "duration"),
            ASSETS: ("USD", "instant")}
FORMS = {"annual": {"10-K", "10-K/A"}, "quarterly": {"10-Q", "10-Q/A"}}
CIK_RE = re.compile(r"[0-9]{10}")
ACCN_RE = re.compile(r"[0-9]{10}-[0-9]{2}-[0-9]{6}")


def canonical_date(value: str) -> date:
    if not isinstance(value, str):
        raise ValueError("date must be YYYY-MM-DD")
    parsed = date.fromisoformat(value)
    if parsed.isoformat() != value:
        raise ValueError("date must be YYYY-MM-DD")
    return parsed


def parse_decimal(value) -> Decimal:
    if isinstance(value, bool) or not isinstance(value, (int, Decimal)):
        raise ValueError("source val must be a JSON number (not float or string)")
    number = Decimal(value)
    if not number.is_finite():
        raise ValueError("nonfinite source value")
    return number


def decimal_text(value: Decimal) -> str:
    # Fixed-point output, no scientific notation, no loss of numeric precision.
    if value == 0:
        return "0"
    result = format(value, "f")
    return result.rstrip("0").rstrip(".") if "." in result else result


@dataclass(frozen=True)
class Fact:
    cik: str
    tag: str
    unit: str
    start: str | None
    end: str
    value: Decimal
    accn: str
    filed: str
    form: str
    fy: int | None
    fp: str | None
    frame: str | None
    source: str

    def evidence(self):
        return {
            "cik": self.cik, "taxonomy": "us-gaap", "tag": self.tag,
            "unit": self.unit, "start": self.start, "end": self.end,
            "value": decimal_text(self.value), "filed": self.filed,
            "accession": self.accn, "form": self.form,
            "filing_directory": (f"https://www.sec.gov/Archives/edgar/data/"
                                 f"{int(self.cik)}/{self.accn.replace('-', '')}/"),
            "companyconcept_source": self.source,
            "source_fy": self.fy, "source_fp": self.fp, "source_frame": self.frame,
        }


@dataclass(frozen=True)
class Query:
    cik: str
    tag: str
    unit: str
    start: str | None
    end: str
    as_of: str
    filing_family: str
    policy: str = "latest"
    accession: str | None = None


@dataclass(frozen=True)
class Result:
    status: str
    reason: str | None = None
    value: str | None = None
    evidence: tuple[dict, ...] = ()
    eligible_vintages: tuple[str, ...] = ()
    changed_numeric_value: bool = False

    @property
    def accessions(self):
        return tuple(sorted({e["accession"] for e in self.evidence}))


def abstain(reason: str) -> Result:
    return Result("abstain", reason=reason)


class Snapshot:
    def __init__(self, facts: list[Fact], retrieved_date: str, end_from: str, end_through: str):
        self.facts = tuple(facts)
        self.retrieved_date = retrieved_date
        self.end_from = end_from
        self.end_through = end_through
        self.by_series = defaultdict(list)
        for fact in facts:
            self.by_series[(fact.cik, fact.tag, fact.unit)].append(fact)

    @classmethod
    def load(cls, path: Path = DATA):
        raw = json.loads(path.read_text(encoding="utf-8"), parse_float=Decimal)
        if raw["schema_version"] != 1:
            raise ValueError("unsupported snapshot schema")
        cutoff = raw["retrieved_date"]
        lower = raw["selection"]["end_from"]
        upper = raw["selection"]["end_through"]
        if not canonical_date(lower) <= canonical_date(upper) <= canonical_date(cutoff):
            raise ValueError("snapshot period bounds")
        if raw["selection"]["filed_through"] != cutoff:
            raise ValueError("snapshot cutoff mismatch")
        facts, series = [], set()
        for c in raw["concepts"]:
            cik, tag, source = c["cik"], c["tag"], c["source"]
            if not CIK_RE.fullmatch(cik) or tag not in CONCEPTS or c["taxonomy"] != "us-gaap":
                raise ValueError("invalid company or concept")
            if source != f"https://data.sec.gov/api/xbrl/companyconcept/CIK{cik}/us-gaap/{tag}.json":
                raise ValueError("unexpected source URL")
            unit, kind = CONCEPTS[tag]
            if (cik, tag) in series or set(c["units"]) != {unit}:
                raise ValueError("duplicate concept series or unexpected source unit")
            series.add((cik, tag))
            rows = c["units"][unit]
            if not isinstance(c["source_record_count"], int) or c["source_record_count"] < len(rows):
                raise ValueError("invalid source count")
            for r in rows:
                end, start, filed = r["end"], r.get("start"), r["filed"]
                if (not canonical_date(lower) <= canonical_date(end) <= canonical_date(upper)
                        or not canonical_date(end) <= canonical_date(filed) <= canonical_date(cutoff)):
                    raise ValueError("record outside snapshot bounds")
                if (kind == "instant" and start is not None) or (kind == "duration" and
                        (start is None or canonical_date(start) > canonical_date(end))):
                    raise ValueError("source period type mismatch")
                if not ACCN_RE.fullmatch(r["accn"]) or not isinstance(r["form"], str):
                    raise ValueError("invalid filing identity")
                facts.append(Fact(cik, tag, unit, start, end, parse_decimal(r["val"]),
                                  r["accn"], filed, r["form"], r.get("fy"), r.get("fp"),
                                  r.get("frame"), source))
        return cls(facts, cutoff, lower, upper)

    def resolve(self, q: Query, mode: str = "strict") -> Result:
        """Strict is production-like. Two deliberately unsafe ablations isolate guardrails."""
        if mode not in {"strict", "no_as_of", "end_only"}:
            raise ValueError("unknown resolution mode")
        if not isinstance(q.tag, str) or q.tag not in CONCEPTS:
            return abstain("unknown_concept")
        unit, kind = CONCEPTS[q.tag]
        if q.unit != unit:
            return abstain("unsupported_unit")
        if (not isinstance(q.cik, str) or not CIK_RE.fullmatch(q.cik)
                or not isinstance(q.filing_family, str) or q.filing_family not in FORMS
                or not isinstance(q.policy, str) or q.policy not in {"latest", "earliest"}
                or (q.accession is not None and (not isinstance(q.accession, str)
                    or not ACCN_RE.fullmatch(q.accession)))):
            return abstain("invalid_query")
        try:
            end = canonical_date(q.end)
            as_of = canonical_date(q.as_of)
            if kind == "instant":
                if q.start is not None:
                    return abstain("invalid_period_type")
            elif q.start is None:
                return abstain("invalid_period_type")
            elif canonical_date(q.start) > end:
                return abstain("invalid_period")
        except (TypeError, ValueError):
            return abstain("invalid_date")
        if q.as_of > self.retrieved_date:
            return abstain("beyond_snapshot")
        if not self.end_from <= q.end <= self.end_through:
            return abstain("outside_period_coverage")
        facts = self.by_series.get((q.cik, q.tag, q.unit), [])
        if not facts:
            return abstain("series_not_in_snapshot")
        matches = [f for f in facts if f.end == q.end and
                   (mode == "end_only" or f.start == q.start)]
        if not matches:
            return abstain("exact_period_not_found")
        matches = [f for f in matches if f.form in FORMS[q.filing_family]]
        if not matches:
            return abstain("filing_family_not_found")
        if q.accession:
            matches = [f for f in matches if f.accn == q.accession]
            if not matches:
                return abstain("accession_not_found")
        if mode != "no_as_of":
            matches = [f for f in matches if f.filed <= q.as_of]
        if not matches:
            return abstain("not_yet_filed")
        # End-only comparator prefers the longest matching duration, illustrating
        # quarter/YTD confusion; it still honors family, unit and cutoff.
        if mode == "end_only":
            longest_start = min(f.start or f.end for f in matches)
            matches = [f for f in matches if (f.start or f.end) == longest_start]
        vintages = sorted({f.filed for f in matches})
        chosen_date = vintages[-1] if q.policy == "latest" else vintages[0]
        chosen = sorted(set(f for f in matches if f.filed == chosen_date),
                        key=lambda f: (f.accn, f.form, f.start or "", f.frame or "",
                                       f.fy or 0, f.fp or "", str(f.value)))
        values = {f.value for f in chosen}
        if len(values) != 1:
            return abstain("conflicting_selected_vintage")
        return Result("answer", value=decimal_text(chosen[0].value),
                      evidence=tuple(f.evidence() for f in chosen),
                      eligible_vintages=tuple(vintages),
                      changed_numeric_value=len({f.value for f in matches}) > 1)


def grade(result: Result, expected: dict, query: Query):
    if expected["status"] == "abstain":
        return (result.status == "abstain" and result.reason == expected["reason"]
                and not result.evidence and result.value is None)
    if result.status != "answer":
        return False
    return (Decimal(result.value) == Decimal(expected["value"])
            and list(result.accessions) == expected["accessions"]
            and bool(result.evidence)
            and all(e["filed"] == expected["filed"] and e["filed"] <= query.as_of
                    and e["cik"] == query.cik and e["tag"] == query.tag
                    and e["unit"] == query.unit and e["start"] == query.start
                    and e["end"] == query.end and e["form"] in FORMS[query.filing_family]
                    for e in result.evidence))


def evaluate(snapshot: Snapshot, gold_path: Path = GOLD):
    gold = json.loads(gold_path.read_text(encoding="utf-8"))
    modes = ("strict", "no_as_of", "end_only")
    rows = []
    keys = set()
    for case in gold["cases"]:
        if case["id"] in keys:
            raise ValueError("duplicate gold case ID")
        keys.add(case["id"])
        q = Query(**case["query"])
        outputs = {}
        for mode in modes:
            result = snapshot.resolve(q, mode)
            outputs[mode] = {**asdict(result), "accessions": result.accessions,
                             "exact_match": grade(result, case["expected"], q),
                             "future_evidence": any(e["filed"] > q.as_of for e in result.evidence),
                             "wrong_period_evidence": any(e["start"] != q.start or
                                                         e["end"] != q.end for e in result.evidence)}
        rows.append({**case, "outputs": outputs})
    metrics = {}
    for mode in modes:
        scores = [r["outputs"][mode] for r in rows]
        positives = [r for r in rows if r["expected"]["status"] == "answer"]
        negatives = [r for r in rows if r["expected"]["status"] == "abstain"]
        answered = sum(s["status"] == "answer" for s in scores)
        correct = sum(s["exact_match"] for s in scores)
        counts = Counter()
        for r in positives:
            out = r["outputs"][mode]
            if out["status"] == "answer":
                counts["value_matches"] += Decimal(out["value"]) == Decimal(r["expected"]["value"])
                counts["provenance_matches"] += list(out["accessions"]) == r["expected"]["accessions"]
        metrics[mode] = {
            "cases": len(rows), "exact_matches": correct,
            "exact_match_rate": round(correct / len(rows), 6),
            "answered": answered,
            "positive_cases": len(positives),
            "positive_exact_matches": sum(r["outputs"][mode]["exact_match"] for r in positives),
            "positive_numeric_matches": counts["value_matches"],
            "positive_accession_matches": counts["provenance_matches"],
            "negative_cases": len(negatives),
            "negative_exact_abstentions": sum(r["outputs"][mode]["exact_match"] for r in negatives),
            "negative_false_answers": sum(r["outputs"][mode]["status"] == "answer" for r in negatives),
            "future_evidence_cases": sum(s["future_evidence"] for s in scores),
            "wrong_period_evidence_cases": sum(s["wrong_period_evidence"] for s in scores),
            "per_group": {group: {"cases": sum(r["group"] == group for r in rows),
                                 "exact_matches": sum(r["group"] == group and
                                                      r["outputs"][mode]["exact_match"] for r in rows)}
                          for group in sorted({r["group"] for r in rows})},
        }
    return {"schema_version": 1, "source_records": len(snapshot.facts),
            "source_series": len(snapshot.by_series), "metrics": metrics, "cases": rows}


def encode_report(report):
    """Readable metrics and compact case rows; raw evidence remains complete."""
    header = json.dumps({k: v for k, v in report.items() if k != "cases"},
                        indent=2, sort_keys=True).rstrip()[:-1].rstrip()
    rows = ",\n".join("    " + json.dumps(row, sort_keys=True, separators=(",", ":"))
                        for row in report["cases"])
    return header + ",\n  \"cases\": [\n" + rows + "\n  ]\n}\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("lookup", "evaluate", "verify"))
    parser.add_argument("--output", type=Path, default=REPORT)
    parser.add_argument("--query", help="JSON object containing exact Query fields (lookup only)")
    args = parser.parse_args()
    snapshot = Snapshot.load()
    if args.action == "lookup":
        if not args.query:
            parser.error("lookup requires --query")
        try:
            query = Query(**json.loads(args.query))
        except (TypeError, ValueError) as exc:
            parser.error(f"invalid query object: {exc}")
        result = snapshot.resolve(query)
        print(json.dumps({**asdict(result), "accessions": result.accessions}, indent=2))
        return
    report = evaluate(snapshot)
    encoded = encode_report(report)
    if args.action == "verify":
        if args.output.read_text(encoding="utf-8") != encoded:
            raise SystemExit("report differs from deterministic rerun")
    else:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(encoded, encoding="utf-8")
    print(json.dumps(report["metrics"], indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
