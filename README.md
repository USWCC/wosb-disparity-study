# WOSB Federal-Contracting Disparity Study — Reproducibility Repository

This repository holds the public backing for the U.S. Women's Chamber of
Commerce (USWCC) analysis of women-owned small business (WOSB) utilization in
federal contracting, prepared as Exhibit A to USWCC's comments on the FAR
Overhaul proposed rules (FAR Cases 2026-005 and 2026-002).

## The claim, in one line

**Utilization** from public federal award data (FPDS, via USAspending)
**+ availability** from the U.S. Census Bureau's Annual Business Survey (ABS)
**+ the method in this repository**
= the results in `data/disparity_naics.csv` and in USWCC's filed comments.

Everything needed to reproduce the result is here: the screened availability
table, the results table, and the two scripts that build them. Nothing is
asserted that a reader cannot recompute.

The underlying federal award data is also published, in neutral all-category
form, by the Federal Marketplace Index (https://federalmarketplaceindex.org),
an independent public resource. This study is USWCC's own overlay on that
public data.

## What a disparity ratio measures

For each four-digit NAICS industry:

> disparity ratio = (WOSB share of contract **dollars** in that industry)
> ÷ (women-owned share of available **firms** in that industry)

A ratio below **0.80** flags an industry where women-owned firms win materially
less federal work than their presence in the economy would predict. The 0.80
line is deliberately **stricter than parity** (1.00): an industry can be
underutilized and still not be flagged.

- **Utilization** (numerator): WOSB dollars ÷ all dollars, by NAICS-4 and fiscal
  year, from FPDS.
- **Availability** (denominator): women-owned firms ÷ sex-classifiable firms
  (women + men + equally-owned), by NAICS-4, from ABS — matching SBA's
  51%-ownership standard, with equally-owned firms placed in the denominator,
  never the numerator.

## Headline result

Across scorable four-digit industry-year observations, the share below the 0.80
threshold (whole-market measure):

| Fiscal year | Underutilized | Scored | Share |
|-------------|---------------|--------|-------|
| FY2022      | 149           | 190    | 78.4% |
| FY2023      | 133           | 167    | 79.6% |
| FY2024      | 137           | 167    | 82.0% |
| FY2025      | 137           | 168    | 81.5% |

(692 scored industry-year observations in total.)

## How conservative this is

Every design choice cuts against finding disparity, not toward it:

- **0.80 threshold**, stricter than parity — industries between 0.80 and 1.00
  are *not* flagged.
- **Suppressed cells are excluded, never imputed.** Where the Census suppressed
  a component firm count, that industry cell is dropped — not filled with a zero
  or an estimate.
- **Strict all-parts rule.** An industry-year is scored only when *both* sides
  clear their guards: scorable availability *and* at least $5M in total
  utilization. Partial observations are not scored.
- **$5M utilization floor** — industry-years under $5M in total obligations are
  dropped, so a single award cannot distort a share.
- **50-firm availability floor** — availability shares from cells with fewer than
  50 sex-classifiable firms are dropped as too noisy.
- **Zero-availability cells are excluded** with that reason stated, rather than
  scored as an infinite ratio.

On the ABS reference years used here (2022 and 2023), all 118 excluded four-digit
availability cells were Census-suppressed (NA share). The zero-availability and
50-firm guards, though part of the method and applied in `build_disparity.py`,
removed no additional cells on this data; `abs_availability_screened.csv` records
each cell's status in its `exclusion_reason` column.

## Contents

- `data/disparity_naics.csv` — the results: every scored NAICS-4 x fiscal-year
  observation, with utilization shares, availability shares, and disparity
  ratios (whole-market, small-business-channel, and set-aside-excluded measures).
- `data/abs_availability_screened.csv` — the screened availability table: all 556
  four-digit ABS cells (reference years 2022 and 2023), each flagged `scorable`
  or carrying its `exclusion_reason`. 438 are scorable; 118 are Census-suppressed.
- `scripts/fetch_abs_availability.py` — retrieves and assembles the ABS
  availability table.
- `scripts/build_disparity.py` — screens availability, computes utilization from
  the federal award data, joins them, and writes `disparity_naics.csv`.

## Data provenance and disclosure

- **Availability** was retrieved from the Census Bureau's ABS API under a Census
  API key registered to USWCC (suppliers@uswcc.org). This is USWCC's study; the
  registration is appropriate and is disclosed here.
- **Utilization** is derived from FPDS contract award data obtained via
  USAspending (fiscal years 2022-2026; FY2026 partial).
- **ABS reference-year mapping:** ABS 2022 informs FY2022; ABS 2023 informs
  FY2023 through FY2025. Availability moves slowly year to year; the lag is
  documented, not hidden.

## License

- Scripts (`scripts/`): MIT License.
- Data outputs (`data/`): Creative Commons Attribution 4.0 International
  (CC BY 4.0) — attribution to the U.S. Women's Chamber of Commerce.

See `LICENSE`.
