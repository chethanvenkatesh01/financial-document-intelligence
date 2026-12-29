# Financial Document Intelligence

## Experiment 02 — SEC facts as filed

**Exact-period, filed-date-aware retrieval across 965 real SEC XBRL companyconcept records.**

This second experiment addresses temporal leakage and quarter-versus-year-to-date ambiguity using a frozen public API snapshot of four issuers (Microsoft, Alphabet, Apple and Tesla), five concepts and two unit types. It uses the formal SEC filing date, explicit period start/end and units, exact Decimal arithmetic, accession evidence and abstention—not arbitrary document parsing or language-model inference.

| Designed regression study | Exact cases (72) | Future evidence | Wrong-period evidence |
|---|---:|---:|---:|
| Strict resolver | 72 | 0 | 0 |
| No as-of filter | 34 | 38 | 0 |
| End-date-only comparator | 65 | 0 | 7 |

The 72 cases are an authored regression set: 53 primary-filing-derived positive labels across nine filings and 19 explicit contract checks. The two alternative methods are deliberately unsafe guardrail ablations, not model performance benchmarks. The API snapshot is retrospective and date-resolution only; it does not establish exact historical market-time availability. No proprietary information, paid API or GPU is required.

```bash
python -m unittest -v
python sec_vintage.py evaluate
python sec_vintage.py verify
```

[Read the study protocol, primary-source provenance, results and limitations](RESEARCH_SEC_VINTAGES.md) · [Frozen API excerpt](data/sec_companyconcept_2018_2024.json) · [Gold cases](data/sec_vintage_gold.json) · [Full case-level evaluation](results/sec_vintage_evaluation.json)

---

## Experiment 01 — exact historical financial facts

**Experiment 01 — Exact historical financial facts, explicit units and traceable citations**

A small deterministic question-answering study over normalized numeric tables sourced from two public SEC annual filings. It focuses on an important failure mode: reporting the right-looking number for the wrong company, fiscal period, metric, or unit.

## Scope and provenance

[Microsoft FY2024 Form 10-K](https://www.sec.gov/Archives/edgar/data/789019/000095017024087843/msft-20240630.htm), Part II Item 8, income statements (fiscal year ends June 30), and [Alphabet FY2024 Form 10-K](https://www.sec.gov/Archives/edgar/data/1652044/000165204425000014/goog-20241231.htm), Part II Item 8, consolidated income statement (fiscal year ends December 31).

The [numeric table fixture](data/filing_tables.json) contains 42 historical facts across fiscal years 2022–2024, seven metrics and two issuers. The values are manually transcribed numeric disclosures, not synthetic financials. Original table column order is retained: Microsoft's newest-first versus Alphabet's oldest-first. See the [data provenance record](DATA_PROVENANCE.md). These are historical comparative figures in those specific annual filings, not current estimates or a restatement database.

The parser normalizes the wide numeric table into exact entity/year/metric keys, preserving the actual period-end date, source URL, filing accession, CIK, original value and unit. It rejects duplicate or conflicting facts, mismatched periods, provenance, malformed decimals and misaligned rows. Calculations use Decimal.

## Reproduce

Python 3.10+; no third-party packages, network access, API keys, model calls or GPU.

```bash
python -m unittest -v
python filings.py lookup "What was Microsoft's revenue in FY2024 in USD billion?"
python filings.py lookup "Alphabet operating margin in FY2024"
python filings.py lookup "Microsoft revenue in FY2025"
python filings.py evaluate
```

The first query returns 245.122 USD billion, with the original FY2024 aggregate of 245122 USD million and its accession. The second computes 32.11 percent from the cited operating income and revenue values, rounding half-up to two decimal places. The third abstains because the requested period is absent in the source snapshot.

## Constrained query contract

Supported grammar: `[what was | show] issuer [possessive] metric in FYyear [in unit]`. Known issuer aliases include Microsoft/MSFT and Alphabet/GOOG/GOOGL. Known metrics include revenue, cost of revenue, research and development, operating income, income tax expense, net income and diluted EPS; operating margin and year-over-year revenue growth are explicitly derived. Aggregate amounts can be converted among USD, USD million and USD billion; diluted EPS is USD/share only. Derived metrics are percent only. Unsupported questions are rejected without pretending to perform broad language understanding.

## Evaluation

The committed evaluation set was deliberately authored against the known fixture and contract. It is a regression suite, **not an unseen benchmark**.

| Evaluation category | Cases | Passed |
| --- | ---: | ---: |
| Direct fact queries | 42 | 42 |
| Conversion or calculation queries | 6 | 6 |
| Negative / abstention queries | 16 | 16 |
| Total | 64 | 64 |

The positive cases require exact expected decimal strings, issuer, fiscal year, metric, unit and explicit evidence. Derived answers must provide both intended operands. The tests check citations against the correct issuer, fiscal year, concept, accession, original unit and exact fixture value. The negative cases include unavailable years, unknown companies, ambiguous compound questions, incompatible units and unsupported financial questions; they must abstain with no evidence.

Eight local regression tests passed. See [summary.json](summary.json) for recorded aggregate results and `evaluate` for complete case-level output.

## Limitations

- This implementation **does not parse raw PDF, HTML, XBRL or OCR**, retrieve embeddings, call language models, or infer arbitrary questions. The normalized wide table was curated by hand from public statements.
- It covers only two known filings, three historical years and seven input metrics; no claims about other filings, current data, data completeness or restatements.
- Tests are authored alongside the fixture; a 64/64 result reflects the bounded regression suite, not broad accuracy or independent out-of-distribution evaluation.
- No live financial service, investing guidance, trading or private financial information is involved.

## Provenance and license

New standalone implementation and manually curated factual numeric cells. MIT applies to original project code and documentation; original source filings are separately identified, not redistributed or relicensed here.
