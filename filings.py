"""Deterministic, citation-preserving lookup over curated historical financial facts.

The input is a manually curated numeric table fixture, not raw SEC filing HTML.
No network access, generative model, external services or user portfolio data.
"""
from __future__ import annotations

import argparse
import json
import re
from dataclasses import asdict, dataclass
from datetime import date
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP, localcontext
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parent
ISSUERS = {"microsoft": "Microsoft", "msft": "Microsoft",
           "alphabet": "Alphabet", "goog": "Alphabet", "googl": "Alphabet"}
METRICS = {
    "revenue": "revenue", "total revenue": "revenue", "revenues": "revenue",
    "cost of revenue": "cost_of_revenue", "cost of revenues": "cost_of_revenue",
    "r&d": "research_and_development", "research and development": "research_and_development",
    "operating income": "operating_income", "income from operations": "operating_income",
    "income tax expense": "income_tax_expense", "provision for income taxes": "income_tax_expense",
    "net income": "net_income", "net profit": "net_income",
    "diluted eps": "diluted_eps", "diluted earnings per share": "diluted_eps",
    "operating margin": "operating_margin", "revenue growth": "revenue_growth",
}
RAW = {"revenue", "cost_of_revenue", "research_and_development", "operating_income",
       "income_tax_expense", "net_income", "diluted_eps"}
UNIT_SCALE = {"USD": Decimal(1), "USD million": Decimal(10**6), "USD billion": Decimal(10**9)}
UNIT_ALIASES = {"usd": "USD", "usd million": "USD million", "usd billion": "USD billion",
                "usd/share": "USD/share", "percent": "percent", "%": "percent"}
SOURCES = {
    "Microsoft": ("0000789019", "0000950170-24-087843", "06-30",
                  "https://www.sec.gov/Archives/edgar/data/789019/000095017024087843/msft-20240630.htm"),
    "Alphabet": ("0001652044", "0001652044-25-000014", "12-31",
                 "https://www.sec.gov/Archives/edgar/data/1652044/000165204425000014/goog-20241231.htm"),
}


@dataclass(frozen=True)
class Fact:
    issuer: str
    cik: str
    accession: str
    period_end: str
    metric: str
    unit: str
    value: str
    source: str
    statement: str


def parse_decimal(raw: str) -> Decimal:
    if type(raw) is not str or not re.fullmatch(r"-?[0-9]+(?:\.[0-9]+)?", raw):
        raise ValueError("strict decimal string required")
    try:
        value = Decimal(raw)
    except InvalidOperation as exc:
        raise ValueError("invalid decimal") from exc
    if not value.is_finite():
        raise ValueError("finite value required")
    return value


def parse_tables(tables: list[dict]) -> dict[tuple[str, int, str], Fact]:
    result = {}
    for table in tables:
        issuer = table["issuer"]
        if issuer not in SOURCES:
            raise ValueError("unexpected issuer")
        cik, accession, month_day, source = SOURCES[issuer]
        if (table["cik"], table["accession"], table["source"]) != (cik, accession, source):
            raise ValueError("provenance mismatch")
        columns = table["columns"]
        if not columns or len(columns) != len(set(columns)):
            raise ValueError("duplicate or empty periods")
        for period in columns:
            dt = date.fromisoformat(period)
            if period != dt.isoformat() or period[5:] != month_day or dt.year not in (2022, 2023, 2024):
                raise ValueError("invalid fiscal-year end")
        for row in table["rows"]:
            metric = row["metric"]
            if metric not in RAW or len(row["values"]) != len(columns):
                raise ValueError("unknown metric or misaligned row")
            expected_unit = "USD/share" if metric == "diluted_eps" else "USD million"
            if row["unit"] != expected_unit:
                raise ValueError("unit incompatible with metric")
            for period, value in zip(columns, row["values"]):
                parse_decimal(value)
                key = (issuer, date.fromisoformat(period).year, metric)
                if key in result:
                    raise ValueError("duplicate or conflicting fact")
                result[key] = Fact(issuer, cik, accession, period, metric, expected_unit,
                                   value, source, table["statement"])
    return result


def load_facts(path: Path | str = ROOT / "data" / "filing_tables.json"):
    return parse_tables(json.loads(Path(path).read_text(encoding="utf-8")))


def abstain(reason: str) -> dict:
    return {"status": "ABSTAIN", "reason": reason, "evidence": []}


def answer(facts: dict, issuer: str, year: int, metric: str, unit: str | None = None) -> dict:
    entity = ISSUERS.get(issuer.strip().casefold())
    concept = METRICS.get(metric.strip().casefold())
    if entity is None or concept is None or type(year) is not int:
        return abstain("unknown entity, metric, or fiscal-year identifier")
    requested = UNIT_ALIASES.get(unit.strip().casefold()) if unit is not None else None
    if unit is not None and requested is None:
        return abstain("unsupported unit")
    key = (entity, year, concept)
    with localcontext() as ctx:
        ctx.prec = 40
        if concept in RAW:
            item = facts.get(key)
            if item is None:
                return abstain("period or metric not present in snapshot")
            evidence = [item]
            out_unit = requested or item.unit
            val = parse_decimal(item.value)
            if item.unit == "USD/share":
                if out_unit != item.unit:
                    return abstain("per-share and aggregate units are incompatible")
            else:
                if out_unit not in UNIT_SCALE:
                    return abstain("aggregate and requested units are incompatible")
                val = val * UNIT_SCALE[item.unit] / UNIT_SCALE[out_unit]
            operation = "reported"
        else:
            if requested not in (None, "percent"):
                return abstain("ratio requires percent units")
            out_unit = "percent"
            current = facts.get((entity, year, "revenue"))
            other = facts.get((entity, year if concept == "operating_margin" else year-1,
                               "operating_income" if concept == "operating_margin" else "revenue"))
            if current is None or other is None or current.unit != other.unit:
                return abstain("required operands missing or incompatible")
            evidence = [current, other]
            a, b = parse_decimal(current.value), parse_decimal(other.value)
            denominator = a if concept == "operating_margin" else b
            if denominator == 0:
                return abstain("zero denominator")
            val = (b/a if concept == "operating_margin" else (a-b)/b) * 100
            val = val.quantize(Decimal(".01"), rounding=ROUND_HALF_UP)
            operation = "operating_income / revenue * 100" if concept == "operating_margin" else "(current_revenue - previous_revenue) / previous_revenue * 100"
    return {"status": "ANSWERED", "issuer": entity, "fiscal_year": year, "metric": concept,
            "value": format(val, "f"), "unit": out_unit, "operation": operation,
            "evidence": [asdict(x) for x in evidence]}


def question(facts: dict, text: str) -> dict:
    """A constrained grammar, deliberately not a general natural-language parser."""
    match = re.fullmatch(r"\s*(?:what was |show )?([a-z]+)(?:'s)?\s+(.+?)\s+in\s+fy\s*([0-9]{4})(?:\s+in\s+(.+?))?\s*\??\s*",
                         text.casefold())
    if not match:
        return abstain("unsupported grammar; specify issuer, metric, FY and optional unit")
    issuer, metric, year, unit = match.groups()
    return answer(facts, issuer, int(year), metric, unit)


def run() -> dict:
    facts = load_facts()
    cases = json.loads((ROOT / "data" / "evaluation_cases.json").read_text(encoding="utf-8"))
    rows = []
    for case in cases:
        output = question(facts, case["question"])
        expected = case["expected"]
        if expected["status"] == "ABSTAIN":
            passed = output["status"] == "ABSTAIN" and output["evidence"] == []
        else:
            passed = all(output.get(k) == v for k, v in expected.items())
            evidence = output.get("evidence", [])
            entity, year, concept = expected["issuer"], expected["fiscal_year"], expected["metric"]
            if concept == "operating_margin":
                required = [(entity, year, "revenue"), (entity, year, "operating_income")]
            elif concept == "revenue_growth":
                required = [(entity, year, "revenue"), (entity, year-1, "revenue")]
            else:
                required = [(entity, year, concept)]
            actual = [(item["issuer"], date.fromisoformat(item["period_end"]).year, item["metric"])
                      for item in evidence]
            cik, accession, month_day, source = SOURCES[entity]
            passed = passed and actual == required and all(
                item["source"] == source and item["cik"] == cik and item["accession"] == accession
                and item["period_end"][5:] == month_day
                and item == asdict(facts[key])
                for item, key in zip(evidence, required))
        rows.append({"id": case["id"], "question": case["question"], "expected": expected,
                     "actual": output, "pass": passed})
    return {"facts": len(facts), "cases": len(rows),
            "answer_expected": sum(x["expected"]["status"] == "ANSWERED" for x in rows),
            "abstain_expected": sum(x["expected"]["status"] == "ABSTAIN" for x in rows),
            "passed": sum(x["pass"] for x in rows), "rows": rows}


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="mode")
    lookup = sub.add_parser("lookup")
    lookup.add_argument("question")
    sub.add_parser("evaluate")
    a = p.parse_args()
    out = question(load_facts(), a.question) if a.mode == "lookup" else run()
    print(json.dumps(out, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
