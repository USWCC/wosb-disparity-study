#!/usr/bin/env python3
"""Phase B (1/2) — Fetch ABS availability: women-owned (and other) firm counts by NAICS.

Pulls the Census Annual Business Survey *Company Summary* (abscs) — firm counts
(FIRMPDEMP) by 2022 NAICS and owner SEX — for recent reference years, and writes a
tidy availability table that the disparity build joins to our utilization (contract
dollars by NAICS).

Why these choices (locked for defensibility):
  - Dataset `abscs` (Company Summary): clean firm counts by NAICS x demographic,
    no QDESC/BUSCHAR question filter needed.
  - FIRMPDEMP = number of employer firms (the availability count).
  - SEX=002 (Female) = women-owned numerator.
  - SEX=096 (Classifiable) = denominator base, NOT 001 (Total). Total includes firms
    unclassifiable by owner sex, which would understate the women-owned share.
  - NAICS2022 at 4-digit grain to match our base table's naics_4 (also keeps 2/3-digit).
  - Reference years 2021-2023 (most recent ABS vintages), each mapped to nearest
    contracting FY in the disparity step, with the lag documented.

The API key is read from a LOCAL secrets file (never chat, never Dropbox):
  default: %USERPROFILE%\\.secrets\\census_api_key.txt   (one line: the key)
  or set env var CENSUS_API_KEY, or pass --key-file.

Usage:
  python fetch_abs_availability.py --out-dir <USWCC_FedData> [--years 2021 2022 2023]
"""
from __future__ import annotations

import argparse
import json
import os
import time
import urllib.request
import urllib.error
from pathlib import Path

import pandas as pd

ABS_DATASET = "abscs"
SEX_FEMALE = "002"
SEX_CLASSIFIABLE = "096"
SEX_TOTAL = "001"
# ABS NAICS vintage by reference year: 2021 uses NAICS2017; 2022+ use NAICS2022.
# Our contract base table is 2022-NAICS vintage, so we use 2022/2023 only for exact
# vintage consistency (no 2017->2022 crosswalk, no renumbered-code misalignment).
DEFAULT_YEARS = [2022, 2023]
NAICS_VAR = "NAICS2022"


def _read_key(key_file: str | None) -> str:
    if os.environ.get("CENSUS_API_KEY"):
        return os.environ["CENSUS_API_KEY"].strip()
    candidates = []
    if key_file:
        candidates.append(Path(key_file))
    candidates.append(Path(os.path.expanduser("~")) / ".secrets" / "census_api_key.txt")
    for c in candidates:
        if c and c.exists():
            return c.read_text(encoding="utf-8").strip()
    raise SystemExit(
        "No Census API key found. Put it in a LOCAL file "
        "(%USERPROFILE%\\.secrets\\census_api_key.txt), set CENSUS_API_KEY, "
        "or pass --key-file. Do NOT paste the key into a script or chat.")


def _fetch_year(year: int, key: str) -> pd.DataFrame:
    """Pull firm counts by NAICS x SEX for one ABS reference year."""
    base = f"https://api.census.gov/data/{year}/{ABS_DATASET}"
    # NOTE: abscs does not accept a comma-list on the SEX predicate (returns an empty
    # body). Fetch ALL sex categories unfiltered and split locally — same result, robust.
    # FIRMPDEMP_F is the publication/suppression flag: a non-blank value (e.g. 'D'
    # withheld to avoid disclosure, 'S' below publication standards) means the count
    # is NOT published — the API returns 0 in FIRMPDEMP, indistinguishable from a
    # true zero without the flag. We pull the flag so suppressed cells become NA,
    # not false zeros (a false zero manufactures zero availability -> infinite
    # disparity ratio downstream).
    params = (
        f"get={NAICS_VAR},{NAICS_VAR}_LABEL,SEX,SEX_LABEL,FIRMPDEMP,FIRMPDEMP_F,"
        f"RCPPDEMP,EMP,YEAR"
        f"&for=us:*&key={key}"
    )
    url = f"{base}?{params}"
    try:
        with urllib.request.urlopen(url, timeout=120) as resp:
            raw = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", "ignore")[:300]
        raise SystemExit(f"ABS API HTTP {e.code} for {year}: {body}\nURL (key redacted): "
                         f"{url.split('&key=')[0]}")
    header, *rows = raw
    df = pd.DataFrame(rows, columns=header)
    df["abs_year"] = year
    return df


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description="Fetch ABS availability (women-owned firms by NAICS).")
    p.add_argument("--out-dir", required=True, help="USWCC_FedData root")
    p.add_argument("--years", nargs="+", type=int, default=DEFAULT_YEARS)
    p.add_argument("--key-file", default=None)
    args = p.parse_args(argv)

    key = _read_key(args.key_file)
    out = Path(args.out_dir) / "availability" / "abs"
    out.mkdir(parents=True, exist_ok=True)

    frames = []
    for y in args.years:
        print(f"  fetching ABS {y} ({ABS_DATASET}) ...", flush=True)
        df = _fetch_year(y, key)
        print(f"    {len(df):,} rows (NAICS x SEX)")
        frames.append(df)
        time.sleep(0.5)

    alld = pd.concat(frames, ignore_index=True)
    for c in ("FIRMPDEMP", "RCPPDEMP", "EMP"):
        alld[c] = pd.to_numeric(alld[c], errors="coerce")
    # Suppression screening: any non-blank publication flag means the firm count is
    # withheld — treat it as missing, never as zero.
    if "FIRMPDEMP_F" in alld.columns:
        flagged = alld["FIRMPDEMP_F"].fillna("").astype(str).str.strip() != ""
        n_flag = int(flagged.sum())
        alld.loc[flagged, "FIRMPDEMP"] = pd.NA
        alld["FIRMPDEMP"] = pd.to_numeric(alld["FIRMPDEMP"], errors="coerce")
        print(f"  suppression screening: {n_flag:,} flagged cells set to NA")
    alld = alld.rename(columns={NAICS_VAR: "naics", f"{NAICS_VAR}_LABEL": "naics_label"})
    alld["naics_digits"] = alld["naics"].astype(str).str.len()

    # Tidy wide: one row per (year, naics) with female / classifiable / total firm counts.
    pivot = alld.pivot_table(
        index=["abs_year", "naics", "naics_label", "naics_digits"],
        columns="SEX", values="FIRMPDEMP", aggfunc="first").reset_index()
    pivot = pivot.rename(columns={SEX_FEMALE: "firms_women",
                                  SEX_CLASSIFIABLE: "firms_classifiable_096",
                                  SEX_TOTAL: "firms_total",
                                  "003": "firms_male",
                                  "004": "firms_equally"})
    for c in ("firms_women", "firms_classifiable_096", "firms_total",
              "firms_male", "firms_equally"):
        if c not in pivot:
            pivot[c] = pd.NA
    # ABS provides 096 (Classifiable) only at high NAICS levels, not at 4-digit. Build the
    # sex-classifiable base from its parts where 096 is absent: Female + Male + Equally.
    # This also aligns with SBA's WOSB definition (51%+ women-owned): "Equally" (50/50)
    # firms count in the denominator (they compete) but NOT in the women numerator.
    # STRICT RULE: the parts sum is valid only when ALL THREE parts are present
    # (post-suppression-screening). A suppressed part treated as 0 would either
    # zero the numerator (false zero availability -> infinite ratio) or understate
    # the denominator (overstated share -> overstated underutilization). Either
    # direction is indefensible; a suppressed part makes the industry unscorable.
    part_cols = ["firms_women", "firms_male", "firms_equally"]
    for c in part_cols:
        pivot[c] = pd.to_numeric(pivot[c], errors="coerce")
    parts_ok = pivot[part_cols].notna().all(axis=1)
    parts = pivot[part_cols].sum(axis=1)
    pivot["firms_classifiable"] = pd.to_numeric(
        pivot["firms_classifiable_096"], errors="coerce")
    need = pivot["firms_classifiable"].isna() & parts_ok & (parts > 0)
    pivot.loc[need, "firms_classifiable"] = parts[need]
    pivot["women_share_of_availability"] = (
        pivot["firms_women"] / pivot["firms_classifiable"])
    n_unscorable = int(((pivot["naics_digits"] == 4)
                        & pivot["women_share_of_availability"].isna()).sum())
    print(f"  4-digit (year x NAICS) rows with no computable share "
          f"(suppressed or no base): {n_unscorable:,}")

    alld.to_parquet(out / "abs_availability_raw.parquet", index=False)
    pivot.to_parquet(out / "abs_availability.parquet", index=False)
    pivot.to_csv(out / "abs_availability.csv", index=False)

    print(f"\n  wrote {len(pivot):,} (year x NAICS) availability rows -> {out}")
    n4 = pivot[pivot["naics_digits"] == 4]
    print(f"  4-digit NAICS rows: {len(n4):,}")
    samp = n4[n4["abs_year"] == args.years[-1]].dropna(subset=["women_share_of_availability"]).head(6)
    if len(samp):
        print("\n  sample (latest year, 4-digit):")
        for _, r in samp.iterrows():
            print(f"    {r['naics']} {str(r['naics_label'])[:40]:40s} "
                  f"women {int(r['firms_women']):>7,} / classifiable {int(r['firms_classifiable']):>8,}"
                  f"  = {r['women_share_of_availability']*100:4.1f}%")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
