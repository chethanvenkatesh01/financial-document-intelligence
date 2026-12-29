# Experiment 02 — SEC facts as filed: a point-in-time retrieval study

A number can be factually correct in a later filing but still be unavailable on the date a question refers to. Matching the end date alone can also silently confuse a calendar quarter with a year-to-date interval. This experiment tests those two traps using public SEC XBRL companyconcept records—not model-generated financials, proprietary data, or a live financial service.

## Scope and hypotheses

- **H1:** enforce exact issuer, concept, currency/per-share unit, period start/end, filing family, and filed-date cutoff to reject future-vintage evidence and wrong-period substitutions.
- **H2:** keep historical alternatives rather than overwriting comparative disclosures; later numeric changes are surfaced without guessing the cause.
- **H3:** refuse missing, incompatible, ambiguous, or out-of-snapshot requests rather than filling gaps with a plausible number.

The experiment consumes a bounded snapshot of the SEC's aggregate structured XBRL API. It does not parse original iXBRL documents, OCR, PDF, natural language questions, footnotes, dimensions or custom taxonomies, and it is not an LLM benchmark.

## Data and provenance

The [SEC EDGAR API documentation](https://www.sec.gov/search-filings/edgar-application-programming-interfaces) describes the companyconcept API and XBRL facts. Eleven public concept endpoints were retrieved on 2026-12-29 via the publicly accessible SEC JSON responses. This repository preserves their filtered numeric records in [sec_companyconcept_2018_2024.json](data/sec_companyconcept_2018_2024.json): 965 observations, 4 issuers, 5 US GAAP concepts, 2 unit types. Each selected record retains the source's fields and filing accession, filing date, period dates, form, fiscal labels and optional frame. Endpoint URL and complete response record count are recorded for each series.

| Issuer | CIK | Tag | Source rows | Included |
|---|---|---|---:|---:|
| Microsoft | 0000789019 | RevenueFromContractWithCustomerExcludingAssessedTax | 136 | 108 |
| Microsoft | 0000789019 | NetIncomeLoss | 347 | 113 |
| Microsoft | 0000789019 | EarningsPerShareDiluted | 342 | 110 |
| Microsoft | 0000789019 | Assets | 144 | 58 |
| Alphabet | 0001652044 | RevenueFromContractWithCustomerExcludingAssessedTax | 87 | 78 |
| Alphabet | 0001652044 | OperatingIncomeLoss | 150 | 90 |
| Alphabet | 0001652044 | NetIncomeLoss | 156 | 94 |
| Alphabet | 0001652044 | Assets | 92 | 56 |
| Apple | 0000320193 | EarningsPerShareDiluted | 341 | 109 |
| Apple | 0000320193 | Assets | 148 | 56 |
| Tesla | 0001318605 | EarningsPerShareDiluted | 132 | 93 |
| **Total** | | | **2,075** | **965** |

Selection: inclusive period end 2018-01-01 through 2024-12-31, and filed date no later than 2026-12-29; no period-start filter, no deduplication or value imputation. Records from other forms are intentionally retained (e.g. 8-K and DEF 14A), but the resolver accepts only the requested 10-K/10-K/A or 10-Q/10-Q/A family. This is a purposive, incomplete collection of successfully acquired endpoints, not a random issuer or concept sample. Microsoft operating income and Alphabet diluted EPS were not acquired; the resolver must not fabricate missing series. Numeric JSON was parsed as records, filtered and serialized locally; these are transformed, bounded API excerpts, not byte-for-byte archived complete raw responses. Values are factual numeric disclosures; no filing prose, source-company logos, or full source documents are redistributed.

The endpoint URL pattern is `https://data.sec.gov/api/xbrl/companyconcept/CIK{10-digit-CIK}/us-gaap/{tag}.json`. The frozen fixture is sufficient for complete offline reproduction. The API updates over time; reacquiring today may yield a different response. Anyone fetching directly should review SEC [developer guidance and fair-access policies](https://www.sec.gov/about/developer-resources), identify their requests appropriately and respect rate limits.

### Gold labels

[sec_vintage_gold.json](data/sec_vintage_gold.json) includes 53 positive labels transcribed separately from nine primary filing statement tables, including explicit source URL, statement section, reported scale, exact accession and expected filed date. Dollar amounts reported in millions are multiplied by exactly 1,000,000; EPS remains unscaled USD/share. Nineteen deliberately designed negative cases test the bounded contract. This is an authored regression benchmark; both the selection and the reference answers were known during development. It is not an independently assembled blind or held-out corpus. An additional local reviewer independently checked all 53 positive numeric disclosures against the nine primary statements and all nine formal accession filing dates; this is verification of authored labels, not blind independent benchmark construction.

| Filing | Filed date | Primary source |
|---|---|---|
| Microsoft FY2024 | 2024-07-30 | [10-K](https://www.sec.gov/Archives/edgar/data/789019/000095017024087843/msft-20240630.htm) |
| Microsoft FY2024 Q2 | 2024-01-30 | [10-Q](https://www.sec.gov/Archives/edgar/data/789019/000095017024008814/msft-20231231.htm) |
| Alphabet FY2024 | 2025-02-05 | [10-K](https://www.sec.gov/Archives/edgar/data/1652044/000165204425000014/goog-20241231.htm) |
| Alphabet FY2024 Q2 | 2024-07-24 | [10-Q](https://www.sec.gov/Archives/edgar/data/1652044/000165204424000079/goog-20240630.htm) |
| Apple FY2019 | 2019-10-31 | [10-K](https://www.sec.gov/Archives/edgar/data/320193/000032019319000119/a10-k20199282019.htm) |
| Apple FY2020 | 2020-10-30 | [10-K](https://www.sec.gov/Archives/edgar/data/320193/000032019320000096/aapl-20200926.htm) |
| Tesla FY2019 | 2020-02-13 | [10-K](https://www.sec.gov/Archives/edgar/data/1318605/000156459020004475/tsla-10k_20191231.htm) |
| Tesla FY2020 | 2021-02-08 | [10-K](https://www.sec.gov/Archives/edgar/data/1318605/000156459021004599/tsla-10k_20201231.htm) |
| Tesla FY2022 | 2023-01-31 | [10-K](https://www.sec.gov/Archives/edgar/data/1318605/000095017023001409/tsla-20221231.htm) |

## Protocol

1. Validate the API snapshot's schema, dates, concept/period type and unit, canonical CIK, accession format, expected SEC endpoint, and bounds. Parse every JSON numeric value as integer or Decimal; never normalize via binary floats.
2. Query requires the issuer CIK, concept, unit, exact period start and end (null start for instant assets), explicit cutoff and annual/quarterly form family. Do not use the source's fiscal labels or optional frame as the actual period key; those labels may describe the filing rather than its comparative rows.
3. Select only matching periods and filings dated on or before the explicit cutoff (inclusive), with optional exact accession. The default policy takes the latest eligible filed date; earliest chooses the earliest eligible filed date within this bounded snapshot.
4. Keep all same-date selected filing evidence. Conflicting distinct values in a chosen vintage produce an abstention; no guessing based on accession sort order. Equal numeric evidence is corroborating, not ambiguous. Evidence includes original numeric value, concept, unit, period, formal filed date, form, accession, XBRL source URL, SEC accession directory and available source fiscal labels. The result lists eligible filed-date vintages (within the cutoff) and a flag denoting a numeric change across those candidates. Neither flag nor value is a declaration of an accounting restatement.
5. Exact positive grading requires numeric equality as Decimal, correct issuer/concept/unit/period, filing family, expected accession set and filed date, and no evidence beyond the query cutoff. Exact negative grading requires the expected abstention reason, no amount and no evidence. Also count numeric/positive accession matches separately, future evidence, wrong-period evidence and false answers on negatives.
6. Compare two deliberately unsafe *guardrail-isolation ablations*, not general-purpose retrieval baselines or competitive LLMs:
   - **No as-of filter:** otherwise identical to strict; allows post-cutoff filing records (pinned accession and earliest policy still apply).
   - **End-only period:** otherwise identical to strict, except matches by end date and chooses the longest available duration. This explicitly exposes quarter/YTD confusion.
7. Rerun deterministically; unit-test controlled malformed/conflicting records, duplicate evidence, exact decimals, period distinction and strict grading. Controlled conflicts are synthetic mutations of an otherwise real record for testing only, not allegations about a company.

## Recorded experiment

All metrics below come from the [case-level evaluation output](results/sec_vintage_evaluation.json) reproducible with the committed snapshot and gold.

| Resolver | Exact cases / 72 | Numeric positives / 53 | Positive accession matches / 53 | Exact abstentions / 19 | False answers on negatives | Future-evidence cases | Wrong-period evidence cases |
|---|---:|---:|---:|---:|---:|---:|---:|
| Strict | 72 | 53 | 53 | 19 | 0 | 0 | 0 |
| No as-of filter | 34 | 48 | 20 | 14 | 5 | 38 | 0 |
| End-only period | 65 | 47 | 53 | 18 | 1 | 0 | 7 |

| Case group | Strict | No as-of | End-only |
|---|---:|---:|---:|
| Annual duration (18) | 18 | 8 | 18 |
| Instant balances (8) | 8 | 5 | 8 |
| Quarter vs. YTD (12) | 12 | 2 | 6 |
| Split-adjusted comparative EPS (13) | 13 | 3 | 13 |
| Explicit policy/accession (2) | 2 | 2 | 2 |
| Abstention (19) | 19 | 14 | 18 |

Numeric-only scoring misses important provenance failures. The no-as-of ablation often returns the same numerical amount published later, and end-only often uses the right accession but wrong column. The strict implementation passed all 72 designed cases; this is not evidence of 100% general SEC retrieval or document QA accuracy, nor a statistically representative estimate.

### Examples

- Microsoft's quarter ending 2023-12-31 had USD 62.020 billion in revenue, whereas the six-month period ending on the same date had USD 118.537 billion. The end-only ablation substitutes the latter when asked for the quarter; both values occur in the same 10-Q.
- Apple's FY2019 diluted EPS appears as USD 11.89/share in its 2019 annual filing and USD 2.97/share in its 2020 annual comparative column, reflecting split-adjusted presentation (see the 2020 10-K and [stock split SEC exhibit](https://www.sec.gov/Archives/edgar/data/320193/000119312520213158/d49399dex31.htm)). The older answer remains appropriate for the earlier cutoff; this is a comparative vintage change, not evidence of misreporting.
- A request for Microsoft FY2024 full-year revenue as of 2024-07-29 abstains; its relevant annual fact enters the fixture's eligible filed-date window on 2024-07-30.

## Reproduce offline

Python 3.10+, standard library only. From the repository root:

```bash
python -m unittest -v
python sec_vintage.py evaluate
python sec_vintage.py verify
python sec_vintage.py lookup --query '{"cik":"0000320193","tag":"EarningsPerShareDiluted","unit":"USD/shares","start":"2018-09-30","end":"2019-09-28","as_of":"2019-10-31","filing_family":"annual"}'
```

The lookup prints the exact value, eligible vintage dates and auditable filing evidence. `verify` compares the deterministic rerun byte-for-byte to the committed report. The snapshot is frozen: no API key, external service, network, paid model or accelerator required. Twelve dedicated tests passed locally, including exact report replay.

## Limitations and nonclaims

- The companyconcept data was retrieved retrospectively, not archived on every historical query date. Eligibility is the SEC **formal filing date**, date-resolution only; it is not publication time, market session, exact acceptance time or verified availability at a historical instant. For example, Alphabet's Q2 2024 acceptance occurred late July 23, with July 24 formal filed date, and Apple's FY2020 annual filing was accepted late October 29 with October 30 formal filed date. These cases use formal filing dates by design.
- No returned numeric evidence or eligible vintage date from after the query cutoff is exposed by strict answers. However, the retrospective snapshot can identify that a matching fact will appear later: `not_yet_filed` is a post-hoc diagnostic. Independent replay after physically removing all post-cutoff records preserved every answer/abstain status and every answered payload; five `not_yet_filed` reasons became `exact_period_not_found`. Do not interpret that reason as knowledge available on the earlier date.
- The SEC aggregates qualifying financial-statement facts. This excerpt lacks full XBRL contexts, original tagging details, dimensional disaggregation and exact filing acceptance metadata. No taxonomic extension mapping, amended filing completeness, corporate-action adjustment engine, currency conversion, arithmetic inference, or arbitrary document parsing is implemented. An absent series or period only means absent from this bounded fixture.
- Changes to a numeric vintage may reflect splits, comparatives, taxonomy changes, revisions or other causes; the numeric flag alone cannot determine why. The earliest/latest policy only uses the retained filing family and snapshot, not an authoritative history of all disclosures.
- The purposively chosen issuers, 5 concepts and authored 72 cases are unsuitable for extrapolating general accuracy or model performance. Wider independently curated gold, cross-taxonomy and dimensional cases, true historical snapshots, acceptance timestamps and raw inline-XBRL validation are future work.
- No investment recommendation, live market data, automated trading, private financial or proprietary intelligence is used.

## Attribution and license

The project MIT license covers original code and documentation; it does not assert rights over SEC sources or issuer-authored filings. The data is a limited numeric-record transformation of publicly available, factual SEC submissions and separately linked primary filing disclosures. Source URLs and accessions are preserved for verification; consult the [SEC website policy](https://www.sec.gov/about/privacy-information) and original filing context for reuse. No proprietary source or paid data feed is necessary.
