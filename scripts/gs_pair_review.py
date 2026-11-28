#!/usr/bin/env python3
"""
Pick 5-10 longitudinal image pairs from the coverage audit, download them, and
build a side-by-side review page + a CSV to fill in by hand.

Purpose: estimate what share of "metadata-comparable" pairs are actually
visually comparable, and what kinds of change / artefacts appear.

Input : the --out folder of gs_longitudinal_audit.py (needs pilot_sample_images.csv
        WITH an orig_id column -> re-run the audit with the latest script version)
Output: <out>/images/*.jpg
        <out>/review.html   open in a browser to look at pairs side by side
        <out>/pairs.csv     one row per pair; fill in the empty review columns

Image sources:
  Mapillary  needs a free client access token (mapillary.com/developer ->
             register an application -> "Client Token"). Pass with
             --mapillary-token or the MAPILLARY_TOKEN environment variable.
  KartaView  public API, no token.

Usage:
  export MAPILLARY_TOKEN=MLY|xxxx
  python gs_pair_review.py --audit-dir ./audit_sg --out ./review_sg --n-pairs 8
  python gs_pair_review.py --audit-dir ./audit_sg --out ./review_sg --dry-run   # choose pairs only
"""

import argparse
import html
import json
import os
import random
import sys
import time
import urllib.request

import numpy as np
import pandas as pd

FOOT = "footway|steps|path|cycleway|pedestrian|corridor|bridleway"
REVIEW_COLS = {
    "visually_comparable": "Y / N  (same scene & roughly same view?)",
    "main_issue": "none / viewpoint / occlusion / lighting / quality / construction / other",
    "change_observed": "Y / N / unsure",
    "change_category": "greenery-shade / enclosure / active-edge / street-space / fixed-elements / other",
    "notes": "free text",
}


# ------------------------------------------------------------------- geometry
def hav_m(lat1, lon1, lat2, lon2):
    r = 6371000.0
    p1, p2 = np.radians(lat1), np.radians(lat2)
    dp, dl = p2 - p1, np.radians(lon2 - lon1)
    a = np.sin(dp / 2) ** 2 + np.cos(p1) * np.cos(p2) * np.sin(dl / 2) ** 2
    return 2 * r * np.arcsin(np.sqrt(a))


def hdiff(a, b):
    if pd.isna(a) or pd.isna(b):
        return np.nan
    d = abs(a - b) % 360
    return min(d, 360 - d)


def circ_mean(h):
    h = h.dropna()
    if h.empty:
        return np.nan
    r = np.radians(h)
    return np.degrees(np.arctan2(np.sin(r).mean(), np.cos(r).mean())) % 360


# --------------------------------------------------------------- pair choice
def best_pair_for_segment(g, min_gap_days, max_hd):
    """g: images of one segment. Return dict for the best (earlier, later) image pair."""
    camps = (g.groupby("campaign_id")
              .agg(date=("date", "min"), season=("season", "first"),
                   heading=("heading", circ_mean))
              .reset_index().sort_values("date"))
    cand = []
    rec = camps.to_dict("records")
    for i in range(len(rec)):
        for j in range(i + 1, len(rec)):
            a, b = rec[i], rec[j]
            gap = (b["date"] - a["date"]).days
            if gap < min_gap_days or a["season"] != b["season"]:
                continue
            d = hdiff(a["heading"], b["heading"])
            if np.isnan(d) or d > max_hd:       # same travel direction only, for visual review
                continue
            cand.append((gap, a["campaign_id"], b["campaign_id"]))
    if not cand:
        return None
    cand.sort(reverse=True)                     # longest time gap first
    for gap, ca, cb in cand[:5]:
        A = g[g["campaign_id"] == ca]
        B = g[g["campaign_id"] == cb]
        best = None
        for _, ra in A.iterrows():
            for _, rb in B.iterrows():
                dist = hav_m(ra["lat"], ra["lon"], rb["lat"], rb["lon"])
                hd = hdiff(ra["heading"], rb["heading"])
                if np.isnan(hd) or hd > max_hd:
                    continue
                score = dist + 0.5 * hd          # metres + half a metre per degree
                if best is None or score < best[0]:
                    best = (score, ra, rb, dist, hd)
        if best is not None:
            _, ra, rb, dist, hd = best
            return {"gap_years": round(gap / 365.25, 2), "dist_m": round(float(dist), 1),
                    "heading_diff": round(float(hd), 1), "a": ra, "b": rb}
    return None


# ------------------------------------------------------------------ download
def http_json(url, retries=3):
    for k in range(retries):
        try:
            with urllib.request.urlopen(url, timeout=30) as r:
                return json.loads(r.read().decode())
        except Exception as e:
            if k == retries - 1:
                raise
            time.sleep(1 + k)


def image_url(source, orig_id, token):
    oid = str(orig_id).split(".")[0]
    if source == "Mapillary":
        if not token:
            raise RuntimeError("Mapillary token missing (--mapillary-token or MAPILLARY_TOKEN)")
        d = http_json(f"https://graph.mapillary.com/{oid}?fields=thumb_1024_url&access_token={token}")
        return d["thumb_1024_url"], f"https://www.mapillary.com/app/?pKey={oid}"
    if source == "KartaView":
        d = http_json(f"https://api.openstreetcam.org/2.0/photo/?id={oid}")
        data = d["result"]["data"][0]
        url = data.get("fileurlProc") or data.get("fileurl")
        url = url.replace("{{sizeprefix}}", "proc")
        return url, None
    raise ValueError(f"unknown source {source}")


def download(url, dst):
    req = urllib.request.Request(url, headers={"User-Agent": "gs-pair-review/1.0"})
    with urllib.request.urlopen(req, timeout=60) as r, open(dst, "wb") as f:
        f.write(r.read())


# ---------------------------------------------------------------------- html
def build_html(rows, out):
    parts = ["""<!doctype html><html><head><meta charset="utf-8">
<title>Street-view pair review</title><style>
body{font-family:-apple-system,Helvetica,Arial,sans-serif;margin:24px;background:#fafafa;color:#222}
.pair{background:#fff;border:1px solid #ddd;border-radius:8px;padding:16px;margin-bottom:28px}
.imgs{display:flex;gap:12px}.imgs figure{margin:0;flex:1}
.imgs img{width:100%;border-radius:4px;background:#eee;min-height:120px}
figcaption{font-size:13px;color:#555;margin-top:4px}
h2{font-size:17px;margin:0 0 6px}.meta{font-size:13px;color:#444;margin-bottom:10px}
.q{font-size:13px;margin-top:10px;color:#333}.missing{padding:40px;text-align:center;color:#999}
</style></head><body>
<h1>Longitudinal pair review</h1>
<p>Judge each pair, then fill in the matching row of <code>pairs.csv</code>.
Columns: visually_comparable · main_issue · change_observed · change_category · notes.</p>"""]
    for r in rows:
        def fig(side):
            img = r[f"{side}_file"]
            link = r.get(f"{side}_link") or ""
            body = (f'<img src="images/{html.escape(img)}">' if img
                    else '<div class="missing">image not downloaded</div>')
            ln = f' · <a href="{html.escape(link)}" target="_blank">source</a>' if link else ""
            return (f"<figure>{body}<figcaption>{r[f'{side}_date']} · {r[f'{side}_source']} · "
                    f"heading {r[f'{side}_heading']}°{ln}</figcaption></figure>")
        osm = f"https://www.openstreetmap.org/?mlat={r['a_lat']}&mlon={r['a_lon']}#map=19/{r['a_lat']}/{r['a_lon']}"
        parts.append(f"""<div class="pair"><h2>#{r['pair_no']} · {html.escape(str(r['street']))}
 <small>({html.escape(str(r['highway']))}, tier {r['tier']})</small></h2>
<div class="meta">gap {r['gap_years']} yr · images {r['dist_m']} m apart · heading diff {r['heading_diff']}° ·
segment {r['segment_id']} · <a href="{osm}" target="_blank">map</a></div>
<div class="imgs">{fig('a')}{fig('b')}</div>
<div class="q">Same view? · Main artefact? · Real change? · Which category?</div></div>""")
    parts.append("</body></html>")
    with open(os.path.join(out, "review.html"), "w") as f:
        f.write("\n".join(parts))


# ---------------------------------------------------------------------- main
def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--audit-dir", required=True)
    ap.add_argument("--out", default="./review_out")
    ap.add_argument("--n-pairs", type=int, default=8)
    ap.add_argument("--tiers", default="A", help="Tiers to draw from, e.g. A or AB")
    ap.add_argument("--include-footway", action="store_true")
    ap.add_argument("--min-gap-years", type=float, default=1.0)
    ap.add_argument("--max-heading-diff", type=float, default=30.0,
                    help="Stricter than the audit: same direction only, for visual review")
    ap.add_argument("--mapillary-token", default=os.environ.get("MAPILLARY_TOKEN"))
    ap.add_argument("--dry-run", action="store_true", help="Choose pairs, skip downloads")
    ap.add_argument("--seed", type=int, default=7)
    args = ap.parse_args()

    seg = pd.read_csv(os.path.join(args.audit_dir, "pilot_sample_segments.csv"))
    img = pd.read_csv(os.path.join(args.audit_dir, "pilot_sample_images.csv"))
    if "orig_id" not in img.columns:
        sys.exit("pilot_sample_images.csv has no orig_id column. Re-run "
                 "gs_longitudinal_audit.py (latest version) to regenerate it.")
    img["date"] = pd.to_datetime(img["date"], errors="coerce")
    img = img.dropna(subset=["date", "lat", "lon"])
    img = img[img["date"].dt.year >= 2013]

    seg = seg[seg["tier"].str[0].isin(list(args.tiers.upper()))]
    if not args.include_footway:
        seg = seg[~seg["highway"].astype(str).str.contains(FOOT, regex=True)]
    if seg.empty:
        sys.exit("No segments left after tier/footway filters.")

    # round-robin over highway types -> variety of street types
    rng = random.Random(args.seed)
    groups = {hw: list(g.sample(frac=1, random_state=args.seed)["segment_id"])
              for hw, g in seg.groupby(seg["highway"].astype(str))}
    order, keys = [], list(groups)
    rng.shuffle(keys)
    while any(groups.values()):
        for k in keys:
            if groups[k]:
                order.append(groups[k].pop(0))

    seg_idx = seg.set_index("segment_id")
    rows, min_gap = [], int(args.min_gap_years * 365)
    for sid in order:
        if len(rows) >= args.n_pairs:
            break
        p = best_pair_for_segment(img[img["segment_id"] == sid], min_gap, args.max_heading_diff)
        if p is None:
            continue
        s = seg_idx.loc[sid]
        r = {"pair_no": len(rows) + 1, "segment_id": sid, "street": s.get("name"),
             "highway": s.get("highway"), "tier": str(s["tier"])[0],
             "gap_years": p["gap_years"], "dist_m": p["dist_m"],
             "heading_diff": p["heading_diff"]}
        for side in ("a", "b"):
            x = p[side]
            r.update({f"{side}_uuid": x["uuid"], f"{side}_source": x["source"],
                      f"{side}_orig_id": str(x["orig_id"]).split(".")[0],
                      f"{side}_date": x["date"].date(), f"{side}_heading": round(float(x["heading"]), 1),
                      f"{side}_lat": round(float(x["lat"]), 6), f"{side}_lon": round(float(x["lon"]), 6),
                      f"{side}_file": "", f"{side}_link": ""})
        rows.append(r)

    if not rows:
        sys.exit("No segment produced a same-direction pair. Try --tiers AB or "
                 "--max-heading-diff 45.")
    print(f"Selected {len(rows)} pairs from {len(order)} candidate segments.")

    os.makedirs(os.path.join(args.out, "images"), exist_ok=True)
    if not args.dry_run:
        for r in rows:
            for side in ("a", "b"):
                fn = f"pair{r['pair_no']:02d}_{side}_{r[f'{side}_date']}.jpg"
                dst = os.path.join(args.out, "images", fn)
                try:
                    url, link = image_url(r[f"{side}_source"], r[f"{side}_orig_id"],
                                          args.mapillary_token)
                    if not os.path.exists(dst):
                        download(url, dst)
                    r[f"{side}_file"], r[f"{side}_link"] = fn, link or ""
                    print(f"  pair {r['pair_no']} {side}: ok ({r[f'{side}_source']})")
                except Exception as e:
                    print(f"  pair {r['pair_no']} {side}: FAILED ({e})")
                time.sleep(0.3)

    df = pd.DataFrame(rows)
    for c in REVIEW_COLS:
        df[c] = ""
    df.to_csv(os.path.join(args.out, "pairs.csv"), index=False)
    build_html(rows, args.out)
    print(f"Open {os.path.join(args.out, 'review.html')} and fill in {os.path.join(args.out, 'pairs.csv')}")
    print("Review columns: " + "; ".join(f"{k} = {v}" for k, v in REVIEW_COLS.items()))


if __name__ == "__main__":
    main()
