#!/usr/bin/env python3
"""
Longitudinal coverage audit for Global Streetscapes (NUS UAL).

Question answered: in a given city, how many street segments have *repeated,
comparable* street-level observations — not just "some images"?

Unit of analysis : OSM street segment (edge u-v-key, both directions merged),
                   taken from Global Streetscapes' osm.csv (images already snapped
                   to the OSMnx network).
Independent obs. : a distinct capture campaign = (sequence_id, capture date).
                   Images in the same sequence share camera/conditions, so they are
                   NOT independent (cf. Tan 2026 on shared campaign errors).

Inputs (from https://huggingface.co/datasets/NUS-UAL/global-streetscapes, data/):
  simplemaps.csv                  uuid -> city
  metadata_common_attributes.csv  lat, lon, datetime_local, year, month, heading,
                                  projection_type, sequence_id ...
  osm.csv                         uuid -> snapped OSM edge (u, v, key), highway, length
  contextual.csv   (optional)     quality, view_direction, weather, lighting ...
File names with a numeric prefix (e.g. 02_metadata_common_attributes.csv) or
.parquet versions are also found automatically.

Usage:
  python gs_longitudinal_audit.py --data-dir ./data --city Singapore --out ./audit_sg
  python gs_longitudinal_audit.py --data-dir ./data --list-cities
"""

import argparse
import glob
import os
import sys

import numpy as np
import pandas as pd

TABLES = {
    "simplemaps": ["uuid", "city", "country"],
    "meta": ["uuid", "source", "orig_id", "lat", "lon", "datetime_local", "year", "month", "hour",
             "heading", "projection_type", "sequence_id"],
    "osm": ["uuid", "u", "v", "key", "name", "highway", "length", "snap_dist"],
    "contextual": None,  # optional; columns detected at load time
}
PATTERNS = {
    "simplemaps": "simplemaps",
    "meta": "metadata_common_attributes",
    "osm": "osm",
    "contextual": "contextual",
}
CONTEXT_COLS = ["quality", "view_direction", "weather", "lighting_condition",
                "glare", "pano_status", "platform", "reflection"]


# ----------------------------------------------------------------------------- IO
def find_file(data_dir, stem):
    """Search data_dir recursively; prefer .parquet, then .csv. Matches names such as
    simplemaps.csv, 01_simplemaps.parquet, parquet/simplemaps.parquet."""
    hits = []
    for ext in ("parquet", "csv"):
        for p in glob.glob(os.path.join(data_dir, "**", f"*{stem}*.{ext}"), recursive=True):
            base = os.path.basename(p).lower()
            if ".cache" in p or base.startswith("."):
                continue
            # avoid e.g. 'osm' matching unrelated longer names: require stem as a token
            name = os.path.splitext(base)[0]
            tokens = name.replace("-", "_").split("_")
            if stem.lower() in name and (stem.lower() == name or stem.lower() in tokens
                                         or name.endswith(stem.lower())):
                hits.append(p)
        if hits:
            break
    hits.sort(key=len)
    return hits[0] if hits else None


def read_filtered(path, usecols, uuids=None, chunksize=1_000_000):
    """Read only the needed columns; keep only rows whose uuid is in `uuids`."""
    if path.endswith(".parquet"):
        import pyarrow.parquet as pq
        available = pq.read_schema(path).names
        cols = [c for c in usecols if c in available] if usecols else None
        if uuids is not None:
            import pyarrow.dataset as ds
            d = ds.dataset(path)
            tbl = d.to_table(columns=cols, filter=ds.field("uuid").isin(list(uuids)))
            return tbl.to_pandas()
        return pd.read_parquet(path, columns=cols)

    header = pd.read_csv(path, nrows=0).columns.tolist()
    cols = [c for c in usecols if c in header] if usecols else header
    parts = []
    for chunk in pd.read_csv(path, usecols=cols, chunksize=chunksize, low_memory=False):
        if uuids is not None:
            chunk = chunk[chunk["uuid"].isin(uuids)]
        parts.append(chunk)
    return pd.concat(parts, ignore_index=True) if parts else pd.DataFrame(columns=cols)


# ------------------------------------------------------------------ comparability
def season_key(row):
    """Season used for matching. Tropical cities: no deciduous season -> one bucket."""
    if row.get("tropical", False):
        return "tropical"
    m = int(row["month"]) if pd.notna(row["month"]) else -1
    north = {12: "DJF", 1: "DJF", 2: "DJF", 3: "MAM", 4: "MAM", 5: "MAM",
             6: "JJA", 7: "JJA", 8: "JJA", 9: "SON", 10: "SON", 11: "SON"}
    south = {12: "JJA", 1: "JJA", 2: "JJA", 3: "SON", 4: "SON", 5: "SON",
             6: "DJF", 7: "DJF", 8: "DJF", 9: "MAM", 10: "MAM", 11: "MAM"}
    return (north if row["lat"] >= 0 else south).get(m, "unknown")


def heading_diff(a, b):
    d = abs(a - b) % 360
    return min(d, 360 - d)


def hav_m(lat1, lon1, lat2, lon2):
    r = 6371000.0
    p1, p2 = np.radians(lat1), np.radians(lat2)
    a = (np.sin((p2 - p1) / 2) ** 2
         + np.cos(p1) * np.cos(p2) * np.sin(np.radians(lon2 - lon1) / 2) ** 2)
    return 2 * r * np.arcsin(np.sqrt(a))


def campaigns_comparable(c1, c2, args):
    """Two campaigns on the same unit form a usable pair if they are (1) far enough
    apart in time, (2) season-matched, (3) captured from roughly the same position,
    (4) looking the same way, and optionally (5) at a similar hour of day.
    Opposite-direction perspective images are NOT comparable (they face different
    scenes); only 360-degree panoramas can be re-projected to any view."""
    if abs((c2["date"] - c1["date"]).days) < int(args.min_gap_years * 365):
        return False
    if c1["season"] != c2["season"]:
        return False
    if hav_m(c1["lat"], c1["lon"], c2["lat"], c2["lon"]) > args.max_pos_dist:
        return False
    if args.max_hour_diff is not None:
        if np.isnan(c1["hour"]) or np.isnan(c2["hour"]) or \
           abs(c1["hour"] - c2["hour"]) > args.max_hour_diff:
            return False
    if c1["any_pano"] and c2["any_pano"]:
        return True
    if np.isnan(c1["heading"]) or np.isnan(c2["heading"]):
        return False
    hd = heading_diff(c1["heading"], c2["heading"])
    if hd <= args.max_heading_diff:
        return True
    return args.allow_opposite and abs(180 - hd) <= args.max_heading_diff


def has_three_period_set(recs, args):
    """True if three campaigns from three different years are pairwise comparable."""
    n = len(recs)
    for i in range(n):
        for j in range(i + 1, n):
            if not campaigns_comparable(recs[i], recs[j], args):
                continue
            for k in range(j + 1, n):
                ys = {recs[i]["date"].year, recs[j]["date"].year, recs[k]["date"].year}
                if len(ys) == 3 and campaigns_comparable(recs[i], recs[k], args) \
                        and campaigns_comparable(recs[j], recs[k], args):
                    return True
    return False


def along_track_units(df, unit_len):
    """Split each OSM edge into fixed-length units: project image positions onto
    the edge's main axis (PCA of image coordinates) and bin the along-track distance.
    Approximation for straight-ish edges; units exist only where images exist."""
    out = pd.Series(index=df.index, dtype=object)
    for sid, g in df.groupby("segment_id"):
        lat0 = np.radians(g["lat"].mean())
        x = np.radians(g["lon"].to_numpy()) * 6371000 * np.cos(lat0)
        y = np.radians(g["lat"].to_numpy()) * 6371000
        xy = np.column_stack([x - x.mean(), y - y.mean()])
        if len(g) >= 2 and np.ptp(xy, axis=0).max() > 0:
            _, _, vt = np.linalg.svd(xy, full_matrices=False)
            t = xy @ vt[0]
        else:
            t = np.zeros(len(g))
        b = np.floor((t - t.min()) / unit_len).astype(int)
        out.loc[g.index] = [f"{sid}#{k}" for k in b]
    return out


# ----------------------------------------------------------------------- main
def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--data-dir", required=True)
    ap.add_argument("--city", help="City name as in simplemaps.csv (e.g. Singapore)")
    ap.add_argument("--out", default="./audit_out")
    ap.add_argument("--list-cities", action="store_true")
    ap.add_argument("--max-snap-dist", type=float, default=10.0,
                    help="Drop images snapped > N m from the street centreline")
    ap.add_argument("--min-gap-years", type=float, default=1.0,
                    help="Minimum time between two campaigns to count as a change pair")
    ap.add_argument("--max-heading-diff", type=float, default=45.0)
    ap.add_argument("--allow-opposite", action="store_true",
                    help="Also accept ~180-degree heading pairs (NOT recommended for "
                         "perspective images)")
    ap.add_argument("--max-pos-dist", type=float, default=25.0,
                    help="Max distance (m) between the median positions of two campaigns")
    ap.add_argument("--max-hour-diff", type=float, default=None,
                    help="Optional: max difference in median capture hour")
    ap.add_argument("--unit-length", type=float, default=None,
                    help="Analyse fixed-length along-track units (e.g. 25, 50, 100, 200 m) "
                         "instead of raw OSM edges")
    ap.add_argument("--tropical", action="store_true",
                    help="Treat all months as one season (e.g. Singapore)")
    ap.add_argument("--min-quality", default=None,
                    help="If contextual.csv present: keep only this quality label "
                         "(e.g. 'good'); check label values with --list-context")
    ap.add_argument("--list-context", action="store_true")
    ap.add_argument("--exclude-footway", action="store_true",
                    help="Drop OSM footway/steps/path/cycleway/pedestrian edges (sidewalks are "
                         "often mapped separately, so one street would be counted 2-3 times)")
    ap.add_argument("--min-year", type=int, default=2013,
                    help="Drop images dated before this year (camera-clock errors; "
                         "crowdsourced SVI platforms post-date it)")
    ap.add_argument("--pilot-n", type=int, default=100)
    ap.add_argument("--seed", type=int, default=42)
    args = ap.parse_args()

    paths = {k: find_file(args.data_dir, p) for k, p in PATTERNS.items()}
    for k in ("simplemaps", "meta", "osm"):
        if not paths[k]:
            found = sorted(glob.glob(os.path.join(args.data_dir, "**", "*.*"), recursive=True))
            found = [f for f in found if ".cache" not in f][:30]
            sys.exit(f"Missing {PATTERNS[k]} (.csv/.parquet) under {args.data_dir}.\nFiles found:\n  " + "\n  ".join(found))

    # 1. city -> uuids ----------------------------------------------------------
    sm = read_filtered(paths["simplemaps"], TABLES["simplemaps"])
    if args.list_cities or not args.city:
        print(sm.groupby(["country", "city"]).size().sort_values(ascending=False)
                .rename("n_images").to_string())
        return
    city_sm = sm[sm["city"].str.casefold() == args.city.casefold()]
    if city_sm.empty:
        sys.exit(f"City '{args.city}' not found. Run with --list-cities.")
    uuids = set(city_sm["uuid"])
    print(f"[1] {args.city}: {len(uuids):,} images in Global Streetscapes")

    # 2. metadata + OSM snapping -----------------------------------------------
    meta = read_filtered(paths["meta"], TABLES["meta"], uuids)
    osm = read_filtered(paths["osm"], TABLES["osm"], uuids)
    df = meta.merge(osm, on="uuid", how="inner")
    n0 = len(df)
    df = df.dropna(subset=["u", "v"])
    if "snap_dist" in df:
        df = df[df["snap_dist"] <= args.max_snap_dist]
    print(f"[2] snapped to a street segment within {args.max_snap_dist} m: "
          f"{len(df):,} / {n0:,} images")

    # 2b. footway / date filters ------------------------------------------------
    if args.exclude_footway:
        before = len(df)
        foot = df["highway"].astype(str).str.contains(
            "footway|steps|path|cycleway|pedestrian|corridor|bridleway", regex=True)
        df = df[~foot]
        print(f"[2b] excluded footway-type edges: {len(df):,} / {before:,} images kept")
    yr = pd.to_numeric(df["year"], errors="coerce")
    bad = yr < args.min_year
    if bad.any():
        print(f"[2b] dropped {int(bad.sum())} images dated before {args.min_year}")
    df = df[~bad]

    # 3. optional image-quality filter -----------------------------------------
    if paths["contextual"]:
        hdr = (pd.read_csv(paths["contextual"], nrows=0).columns.tolist()
               if paths["contextual"].endswith(".csv") else
               __import__("pyarrow.parquet", fromlist=["x"]).read_schema(paths["contextual"]).names)
        ccols = ["uuid"] + [c for c in CONTEXT_COLS if c in hdr]
        ctx = read_filtered(paths["contextual"], ccols, uuids)
        df = df.merge(ctx, on="uuid", how="left")
        if args.list_context:
            for c in ccols[1:]:
                print(f"--- {c}\n{df[c].value_counts(dropna=False).to_string()}")
        if args.min_quality and "quality" in df:
            before = len(df)
            df = df[df["quality"].astype(str).str.casefold() == args.min_quality.casefold()]
            print(f"[3] quality == '{args.min_quality}': {len(df):,} / {before:,} images")
    else:
        print("[3] contextual.csv not found: no image-quality filter applied")

    # 4. derive segment & campaign ids -----------------------------------------
    df["u"] = df["u"].astype("int64")
    df["v"] = df["v"].astype("int64")
    df["key"] = df["key"].fillna(0).astype("int64")
    lo, hi = np.minimum(df["u"], df["v"]), np.maximum(df["u"], df["v"])
    df["segment_id"] = lo.astype(str) + "_" + hi.astype(str) + "_" + df["key"].astype(str)
    if args.unit_length:
        df["osm_edge"] = df["segment_id"]
        df["segment_id"] = along_track_units(df, args.unit_length)
        print(f"[4] fixed-length units of {args.unit_length:g} m: "
              f"{df['segment_id'].nunique():,} units on {df['osm_edge'].nunique():,} OSM edges")
    df["date"] = pd.to_datetime(df["datetime_local"].astype(str).str[:10], errors="coerce")
    df = df.dropna(subset=["date"])
    df["tropical"] = args.tropical
    df["season"] = df.apply(season_key, axis=1)
    df["is_pano"] = df["projection_type"].astype(str).str.lower().isin(
        ["spherical", "equirectangular", "panorama", "360"])
    df["campaign_id"] = df["sequence_id"].astype(str) + "@" + df["date"].dt.strftime("%Y-%m-%d")

    camp = (df.groupby(["segment_id", "campaign_id"])
              .agg(date=("date", "min"), season=("season", "first"),
                   heading=("heading", lambda h: np.degrees(np.arctan2(
                       np.sin(np.radians(h.dropna())).mean(),
                       np.cos(np.radians(h.dropna())).mean())) % 360 if h.notna().any() else np.nan),
                   any_pano=("is_pano", "any"), n_img=("uuid", "count"),
                   lat=("lat", "median"), lon=("lon", "median"),
                   hour=("hour", "median"))
              .reset_index())

    # 5. per-segment longitudinal summary --------------------------------------
    min_gap = int(args.min_gap_years * 365)
    rows = []
    seg_attr = (df.groupby("segment_id")
                  .agg(name=("name", "first"), highway=("highway", "first"),
                       length_m=("length", "first"), n_images=("uuid", "count"),
                       lat=("lat", "mean"), lon=("lon", "mean")))
    for seg, g in camp.groupby("segment_id"):
        g = g.sort_values("date").reset_index(drop=True)
        dates = g["date"]
        n_pairs, best_gap = 0, 0
        recs = g.to_dict("records")
        for i in range(len(recs)):
            for j in range(i + 1, len(recs)):
                if campaigns_comparable(recs[i], recs[j], args):
                    n_pairs += 1
                    best_gap = max(best_gap, abs((recs[j]["date"] - recs[i]["date"]).days))
        distinct_years = dates.dt.year.nunique()
        three = has_three_period_set(recs, args) if n_pairs >= 2 else False
        rows.append({
            "segment_id": seg,
            "n_campaigns": len(g),
            "n_distinct_years": distinct_years,
            "first_date": dates.min().date(), "last_date": dates.max().date(),
            "span_years": round((dates.max() - dates.min()).days / 365.25, 2),
            "n_comparable_pairs": n_pairs,
            "max_comparable_gap_years": round(best_gap / 365.25, 2),
            "share_pano_campaigns": round(g["any_pano"].mean(), 2),
            "three_period_comparable": three,
        })
    seg = pd.DataFrame(rows).merge(seg_attr, left_on="segment_id", right_index=True)

    seg["tier"] = np.select(
        [seg["three_period_comparable"],
         seg["n_comparable_pairs"] >= 1,
         seg["n_campaigns"] >= 2],
        ["A: 3 pairwise-comparable periods (persistence candidate, metadata only)",
         "B: >=1 comparable pair (2-period, needs corroboration)",
         "C: repeated but not comparable"],
        default="D: single campaign")
    if args.unit_length:
        seg["length_m"] = args.unit_length
    seg["length_bin"] = pd.cut(seg["length_m"], [0, 25, 50, 100, 200, np.inf],
                               labels=["<=25m", "25-50m", "50-100m", "100-200m", ">200m"])

    # 6. outputs -----------------------------------------------------------------
    os.makedirs(args.out, exist_ok=True)
    seg.sort_values(["tier", "n_comparable_pairs"], ascending=[True, False]) \
       .to_csv(os.path.join(args.out, "segment_longitudinal_summary.csv"), index=False)

    tier_tbl = seg["tier"].value_counts().sort_index().to_frame("n_segments")
    tier_tbl["share"] = (tier_tbl["n_segments"] / len(seg)).round(3)
    by_hw = pd.crosstab(seg["highway"].astype(str), seg["tier"], margins=True)
    by_len = pd.crosstab(seg["length_bin"], seg["tier"], margins=True)
    years = df.groupby(df["date"].dt.year)["campaign_id"].nunique().rename("n_campaigns")

    eligible = seg[seg["tier"].str.startswith(("A", "B"))]
    # stratified by highway type, proportional allocation (>=1 per stratum)
    picks = []
    for hw, x in eligible.groupby(eligible["highway"].astype(str)):
        k = min(len(x), max(1, round(args.pilot_n * len(x) / max(len(eligible), 1))))
        picks.append(x.sample(k, random_state=args.seed))
    pilot = (pd.concat(picks).head(args.pilot_n) if picks
             else eligible.iloc[0:0])
    pilot.to_csv(os.path.join(args.out, "pilot_sample_segments.csv"), index=False)
    pilot_imgs = df[df["segment_id"].isin(pilot["segment_id"])][
        ["segment_id", "uuid", "source", "orig_id", "campaign_id", "date", "season", "heading",
         "projection_type", "lat", "lon"]].sort_values(["segment_id", "date"])
    pilot_imgs.to_csv(os.path.join(args.out, "pilot_sample_images.csv"), index=False)

    report = [
        f"# Longitudinal coverage audit — {args.city}",
        "",
        f"- Images in GS for city: {len(uuids):,}; usable after snapping/filters: {len(df):,}",
        f"- Street segments with >=1 image: {len(seg):,}",
        f"- Settings: min gap {args.min_gap_years} yr, heading tolerance ±{args.max_heading_diff}°, "
        f"snap <= {args.max_snap_dist} m, tropical={args.tropical}, quality={args.min_quality}, "
        f"exclude_footway={args.exclude_footway}, min_year={args.min_year}, "
        f"max_pos_dist={args.max_pos_dist} m, allow_opposite={args.allow_opposite}, "
        f"max_hour_diff={args.max_hour_diff}, unit_length={args.unit_length}",
        "",
        "## Segments by longitudinal tier", "", tier_tbl.to_markdown(),
        "", "## Tier by OSM highway type", "", by_hw.to_markdown(),
        "", "## Tier by segment length", "", by_len.to_markdown(),
        "", "## Distinct capture campaigns per year", "", years.to_frame().to_markdown(),
        "", f"## Pilot sample: {len(pilot)} segments from tiers A/B, stratified by highway type",
        "", "See pilot_sample_segments.csv and pilot_sample_images.csv.",
        "", "## Caveats",
        "- Denominator = segments with at least one GS image, not all streets in the city.",
        "- Global Streetscapes may not contain every Mapillary/KartaView image of the city;",
        "  absence here is not proof of absence on the source platforms.",
        "- Spatial extent of the imaged area: lat "
        f"{df['lat'].min():.4f}-{df['lat'].max():.4f}, lon {df['lon'].min():.4f}-{df['lon'].max():.4f}"
        " (check whether this is the whole city or a sub-area before generalising).",
        "- Season matching does not control lighting, weather or phenology within a season.",
        "- Comparability is a metadata screen only. Pairs still need visual review",
        "  (occlusion, construction hoarding, camera height, image quality).",
    ]
    with open(os.path.join(args.out, "audit_report.md"), "w") as f:
        f.write("\n".join(report))
    print("\n".join(report[:4]))
    print(tier_tbl.to_string())
    print(f"\nOutputs written to {args.out}/")


if __name__ == "__main__":
    main()
