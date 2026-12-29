# Data provenance

This small reproducible fixture consists of aggregate numerical facts transcribed from publicly accessible original SEC 10-K income statements. No filing prose, company-produced document images, PDFs, stylesheets or full documents are included.

| Issuer | Accession | Document | Fiscal period end | Location |
| --- | --- | --- | --- | --- |
| Microsoft | 0000950170-24-087843 | [SEC 10-K](https://www.sec.gov/Archives/edgar/data/789019/000095017024087843/msft-20240630.htm) | 2024-06-30 | Part II Item 8, Income Statements; FY2024, FY2023, FY2022 columns |
| Alphabet | 0001652044-25-000014 | [SEC 10-K](https://www.sec.gov/Archives/edgar/data/1652044/000165204425000014/goog-20241231.htm) | 2024-12-31 | Part II Item 8, Consolidated Statements of Income; FY2022, FY2023, FY2024 columns |

The fixture contains seven metrics per fiscal year per issuer: total revenue, cost of revenue, research and development, operating income (income from operations for Alphabet), income tax expense (provision for income taxes), net income, and diluted earnings per share. Values are USD millions except diluted EPS (USD per share). The two distinct period-end dates are retained.

Source records were manually checked against the original public filings. The project does not reproduce the filing text, ingest undisclosed financial material, access accounts, or automatically refresh these values. Raw historical values are stored as decimal strings in the original left-to-right column order. Derived percentages are separately computed from explicit operands. Test expectations were authored from the same curated source snapshot, so the suite is not an independent hidden evaluation.

See [SEC EDGAR API documentation](https://www.sec.gov/search-filings/edgar-application-programming-interfaces) for official information on potential future public-data acquisition. The project does not currently access the API or perform network requests. The original reports and their rights remain separate from the MIT-licensed original code.
