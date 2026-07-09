#!/usr/bin/env python3
"""Phase B (2/2) — Disparity ratios: WOSB utilization vs availability, by NAICS-4.

The disparity ratio underpins WOSB set-aside eligibility (the RAND study beneath the
March-2022 WOSB rule, 87 FR 15468):

  disparity ratio (NAICS) = (WOSB share of contract DOLLARS in that NAICS)
                          / (women-owned share of available FIRMS in that NAICS)

A ratio < threshold (commonly 0.80) flags an industry where women-owned firms are
UNDERUTILIZED relative to their availability — i.e., winning less work than their
presence in the economy would predict.

  utilization  : from our base table — WOSB dollars / all dollars, by NAICS-4 & FY.
  availability : from ABS — women-owned firms / sex-classifiable firms, by NAICS-4.
                 (built in fetch_abs_availability.py; classifiable = F+M+Equally,
                  matching SBA's 51% standard — Equally firms in denom, not numerator.)

Guards (defensibility):
  - Suppress tiny availability cells (< MIN_FIRMS classifiable) — noisy shares.
  - Suppress tiny utilization cells (< MIN_DOLLARS) — a single award distorts the share.
  - ABS years (2022/2023) mapped to contracting FY; the lag is documented, not hidden.

Usage:
  python build_disparity.py --base-dir <USWCC_FedData> --out-dir <reports>
"""
from __future__ import annotations

import argparse
from pathlib import Path

import pandas as pd

import build_fy_report as r

OBLIG = r.OBLIG

MIN_FIRMS = 50          # suppress availability shares from cells under this many firms
MIN_DOLLARS = 5_000_000 # suppress utilization shares from NAICS-FYs under $5M total
THRESHOLD = 0.80        # disparity flag threshold

# ABS reference year -> contracting FY it best informs (availability moves slowly;
# use the same-year ABS where present, else the nearest available).
ABS_FOR_FY = {2022: 2022, 2023: 2023, 2024: 2023, 2025: 2023}


def utilization_by_naics(df: pd.DataFrame) -> pd.DataFrame:
    """WOSB utilization by NAICS-4 and FY — three denominations of the same dollars.

    Measures (all against the same ABS availability downstream):
      1. wosb_share_of_dollars    : WOSB $ / ALL $ — whole-market position. The
         strictest measure; counts dollars structurally walled off in large
         vehicles against women-owned firms.
      2. wosb_share_of_sb_dollars : WOSB $ / SMALL-BUSINESS-awarded $ — position
         within the small-business channel. NOTE deviation from SBA's 2022 study,
         which denominates by small-business-ELIGIBLE dollars (a study-specific
         construction not reproducible from FPDS); SB-awarded is tighter and is
         stated as such wherever published.
      3. wosb_share_excl_setaside : WOSB $ / ALL $, both sides excluding awards
         made under WOSB/EDWOSB set-aside or sole-source procedures — SBA's own
         robustness check (87 FR 15468): what the unassisted market does.

    Memory-lean: the snapshot concat is ~30M rows across many columns. Build a
    slim frame of only the needed columns first; filter and aggregate that.
    """
    if "naics_4" in df.columns:
        naics4 = df["naics_4"].astype("string")
    else:
        naics4 = df["naics_code"].astype("string").str.slice(0, 4)
    slim = pd.DataFrame({
        "fiscal_year": df["fiscal_year"].to_numpy(),
        "naics_4": naics4.to_numpy(),
        OBLIG: pd.to_numeric(df[OBLIG], errors="coerce").to_numpy(),
        "_wosb": r.mask_for(df, "wosb_sba").to_numpy(),
        "_small": r.mask_for(df, "is_small").to_numpy(),
        "_wosb_sa": r._setaside_in(df, *r.SBA_WOSB_SETASIDES).to_numpy(),
    })
    slim = slim[slim[OBLIG] > 0]  # share of positive obligations
    o = slim[OBLIG]
    slim["_wosb_d"] = o.where(slim["_wosb"], 0.0)
    slim["_sb_d"] = o.where(slim["_small"], 0.0)
    slim["_all_x_d"] = o.where(~slim["_wosb_sa"], 0.0)
    slim["_wosb_x_d"] = o.where(slim["_wosb"] & ~slim["_wosb_sa"], 0.0)
    out = slim.groupby(["fiscal_year", "naics_4"], observed=True).agg(
        all_dollars=(OBLIG, "sum"),
        wosb_dollars=("_wosb_d", "sum"),
        sb_dollars=("_sb_d", "sum"),
        all_dollars_excl_setaside=("_all_x_d", "sum"),
        wosb_dollars_excl_setaside=("_wosb_x_d", "sum")).reset_index()
    out["wosb_share_of_dollars"] = out["wosb_dollars"] / out["all_dollars"]
    out["wosb_share_of_sb_dollars"] = (
        out["wosb_dollars"] / out["sb_dollars"]).where(out["sb_dollars"] > 0)
    out["wosb_share_excl_setaside"] = (
        out["wosb_dollars_excl_setaside"] / out["all_dollars_excl_setaside"]
    ).where(out["all_dollars_excl_setaside"] > 0)
    return out


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description="Phase B — disparity ratios by NAICS-4.")
    p.add_argument("--base-dir", required=True)
    p.add_argument("--out-dir", required=True)
    p.add_argument("--min-firms", type=int, default=MIN_FIRMS)
    p.add_argument("--min-dollars", type=float, default=MIN_DOLLARS)
    p.add_argument("--threshold", type=float, default=THRESHOLD)
    args = p.parse_args(argv)

    base = Path(args.base_dir)
    out = Path(args.out_dir); out.mkdir(parents=True, exist_ok=True)

    # availability
    avail_path = base / "availability" / "abs" / "abs_availability.parquet"
    if not avail_path.exists():
        raise SystemExit(f"availability not found: {avail_path}\nRun fetch_abs_availability.py first.")
    av = pd.read_parquet(avail_path)
    av = av[av["naics_digits"] == 4].copy()
    av["naics_4"] = av["naics"].astype("string")

    # Scorability guards on the availability side (per abs_year x NAICS cell):
    #   1) share is NA   -> a component firm count was Census-suppressed (fetch v2
    #                       screening); unscorable, never treated as zero.
    #   2) share == 0    -> zero women-owned EMPLOYER firms published. A true zero
    #                       cannot produce a finite ratio against positive WOSB
    #                       dollars; ABS counts employer firms only, and women-owned
    #                       nonemployer firms can and do win awards. Excluded with
    #                       that stated reason rather than scored as infinite.
    #   3) small cell    -> under --min-firms classifiable firms, shares are noisy
    #                       (existing guard, unchanged).
    n0 = len(av)
    na_mask = av["women_share_of_availability"].isna()
    zero_mask = ~na_mask & (av["women_share_of_availability"] <= 0)
    tiny_mask = (~na_mask & ~zero_mask
                 & (av["firms_classifiable"] < args.min_firms))
    av_ok = av[~(na_mask | zero_mask | tiny_mask)].copy()
    print(f"availability guards (4-digit, abs_year x NAICS cells): {n0} total | "
          f"{int(na_mask.sum())} suppressed (NA share) | "
          f"{int(zero_mask.sum())} zero availability | "
          f"{int(tiny_mask.sum())} under {args.min_firms} firms | "
          f"{len(av_ok)} scorable")

    # utilization
    df, comp = r.load_snapshots(base)
    util = utilization_by_naics(df)
    util = util[util["all_dollars"] >= args.min_dollars].copy()

    # join per FY using the mapped ABS year
    rows = []
    for fy in sorted(util["fiscal_year"].unique()):
        abs_y = ABS_FOR_FY.get(int(fy))
        if abs_y is None:
            continue
        u = util[util["fiscal_year"] == fy]
        a = av_ok[av_ok["abs_year"] == abs_y][
            ["naics_4", "naics_label", "firms_women", "firms_classifiable",
             "women_share_of_availability"]]
        m = u.merge(a, on="naics_4", how="inner")
        m["abs_year"] = abs_y
        rows.append(m)
    disp = pd.concat(rows, ignore_index=True) if rows else pd.DataFrame()
    if disp.empty:
        raise SystemExit("No NAICS-4 overlap between utilization and availability after guards.")

    disp["disparity_ratio"] = (disp["wosb_share_of_dollars"]
                               / disp["women_share_of_availability"])
    disp["underutilized"] = disp["disparity_ratio"] < args.threshold
    # Measure 2 — SB-channel: position within small-business-awarded dollars.
    disp["disparity_ratio_sb_channel"] = (disp["wosb_share_of_sb_dollars"]
                                          / disp["women_share_of_availability"])
    disp["underutilized_sb_channel"] = (
        disp["disparity_ratio_sb_channel"] < args.threshold)
    # Measure 3 — set-aside-excluded: the unassisted market (SBA robustness check).
    disp["disparity_ratio_excl_setaside"] = (disp["wosb_share_excl_setaside"]
                                             / disp["women_share_of_availability"])
    disp["underutilized_excl_setaside"] = (
        disp["disparity_ratio_excl_setaside"] < args.threshold)
    # Measure 4 — the wall gap: how much of the whole-market disparity is the
    # large-vehicle wall itself (SB-channel ratio minus whole-market ratio).
    disp["wall_gap"] = (disp["disparity_ratio_sb_channel"]
                        - disp["disparity_ratio"])
    disp = disp.sort_values(["fiscal_year", "disparity_ratio"])
    disp.to_csv(out / "disparity_naics.csv", index=False)

    print("\n=== PHASE B — DISPARITY RATIOS (WOSB utilization vs availability, NAICS-4) ===")
    print(f"ratio = WOSB $-share / women firm-share | flag < {args.threshold} | "
          f"min {args.min_firms} firms, min ${args.min_dollars/1e6:.0f}M")
    print(f"ABS year->FY map: {ABS_FOR_FY}\n")
    for fy in sorted(disp["fiscal_year"].unique()):
        sub = disp[disp["fiscal_year"] == fy]
        n = len(sub); under = int(sub["underutilized"].sum())
        n_sb = int(sub["disparity_ratio_sb_channel"].notna().sum())
        u_sb = int(sub["underutilized_sb_channel"].fillna(False).sum())
        n_x = int(sub["disparity_ratio_excl_setaside"].notna().sum())
        u_x = int(sub["underutilized_excl_setaside"].fillna(False).sum())
        gap_med = sub["wall_gap"].median()
        print(f"  FY{int(fy)} (ABS {sub['abs_year'].iloc[0]}): {n} NAICS-4 industries scored | "
              f"{under} underutilized (ratio < {args.threshold}) = {under/n*100:.0f}%")
        print(f"        SB-channel:      {u_sb}/{n_sb} underutilized = {u_sb/n_sb*100:.0f}%"
              f" | excl. set-asides: {u_x}/{n_x} = {u_x/n_x*100:.0f}%"
              f" | median wall gap: {gap_med:+.2f}")
    print()
    # show the most underutilized industries in the most recent scored year
    last_fy = sorted(disp["fiscal_year"].unique())[-1]
    recent = disp[disp["fiscal_year"] == last_fy]
    print(f"  Most underutilized NAICS-4 (FY{int(last_fy)}, biggest WOSB $):")
    worst = recent[recent["underutilized"]].sort_values("wosb_dollars", ascending=False).head(10)
    print(f"    {'NAICS':<6}{'industry':<40}{'$-shr':>7}{'firm-shr':>9}{'ratio':>7}")
    for _, x in worst.iterrows():
        lbl = str(x["naics_label"])[:38]
        print(f"    {x['naics_4']:<6}{lbl:<40}{x['wosb_share_of_dollars']*100:>6.1f}%"
              f"{x['women_share_of_availability']*100:>8.1f}%{x['disparity_ratio']:>7.2f}")
    print(f"\nexhibits -> {out}  (disparity_naics.csv: all scored NAICS-4 x FY)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
