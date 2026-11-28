# Longitudinal Street-View Coverage Audit — Singapore

How many streets actually have **repeated, comparable** street-level observations — not just "some images"?

This repository contains a small, reproducible workflow for auditing the longitudinal coverage of the
[Global Streetscapes](https://github.com/ualsg/global-streetscapes) dataset (Hou et al., 2024), developed as a
feasibility study for research on reliability-aware detection of street-level urban change.

It is a **metadata screen**. Candidate pairs still require visual verification.

---

## Approach

| Step | Rule |
|---|---|
| Analysis unit | OpenStreetMap street segment (edge `u–v–key`, both directions merged), using the network snapping provided by Global Streetscapes. Optional fixed-length along-track units (`--unit-length 25/50/100/200`). |
| Filters | Images ≤ 10 m from the street centreline; footway / steps / path edges excluded (sidewalks are often mapped separately and would double-count streets); dates before 2013 removed (camera-clock errors). |
| Independent observation | A **capture campaign** = one `sequence_id` on one date. Images from the same campaign share camera and conditions, so they are not counted as independent observations. |
| Comparable pair | Two campaigns ≥ 1 year apart, same season (all months pooled for tropical cities), median positions ≤ 25 m apart, and the **same viewing direction** (heading difference ≤ 45°). Opposite-direction perspective images are *not* treated as comparable. |
| Tiers | **A** — three campaigns from three different years that are *pairwise* comparable (persistence candidate). **B** — at least one comparable pair (two periods; needs independent corroboration). **C** — repeated but not comparable. **D** — single campaign. |

`scripts/gs_pair_review.py` then selects a small set of same-direction pairs, downloads the images from
Mapillary / KartaView, and builds a side-by-side review page and a CSV template for manual verification
(visual comparability, main artefact, observed change, change category).

---

## Preliminary results — Singapore

Full report: [`results/audit_report_singapore.md`](results/audit_report_singapore.md)

- 22,579 Global Streetscapes images for Singapore; **16,013** usable after snapping, road-type and date filters
- **951** vehicular street segments with at least one image
- **281 (29.5%)** with at least one candidate comparable pair
- **83 (8.7%)** with three pairwise-comparable periods (18 named streets, ≈ 8 km)

Two findings matter more than the totals:

1. **Spatial concentration.** The Singapore subset covers a compact area of roughly 2.4 × 2.4 km
   (lat 1.296–1.318, lon 103.799–103.821), not the whole city.
2. **Road-type bias.** 36.3% of imaged trunk-road segments (29/80) reached three comparable periods,
   versus 2.5% of residential segments (9/365). Repeated, comparable observations are concentrated along
   arterial corridors, so results from these data should not be generalised to residential streets
   without additional sources.

Observations are concentrated in 2015–2019, are almost entirely non-panoramic perspective images, and cluster
in a small number of capture campaigns — which is why campaign, not image count, is treated as the unit of
independent observation.

---

## Usage

```bash
pip install pandas pyarrow tabulate huggingface_hub
```

Download only the tables needed (≈ 7 GB as Parquet + `simplemaps.csv`):

```python
from huggingface_hub import snapshot_download, hf_hub_download
snapshot_download("NUS-UAL/global-streetscapes", repo_type="dataset", local_dir="./gs",
                  allow_patterns=["data/parquet/*metadata_common_attributes*",
                                  "data/parquet/*osm*", "data/parquet/*contextual*"])
hf_hub_download("NUS-UAL/global-streetscapes", "data/simplemaps.csv",
                repo_type="dataset", local_dir="./gs")
```

Run the audit:

```bash
python scripts/gs_longitudinal_audit.py --data-dir ./gs --list-cities
python scripts/gs_longitudinal_audit.py --data-dir ./gs --city Singapore --tropical \
       --exclude-footway --out ./audit_sg
# scale experiments
python scripts/gs_longitudinal_audit.py --data-dir ./gs --city Singapore --tropical \
       --exclude-footway --unit-length 50 --out ./audit_sg_50m
```

Visual review of selected pairs (Mapillary requires a free client token; never commit it):

```bash
export MAPILLARY_TOKEN='MLY|...'
python scripts/gs_pair_review.py --audit-dir ./audit_sg --out ./review_sg --n-pairs 8 --tiers AB
```

Outputs: `audit_report.md`, `segment_longitudinal_summary.csv`, `pilot_sample_segments.csv`,
`pilot_sample_images.csv`; and for the review, `review.html` + `pairs.csv`.

---

## Limitations

- The denominator is segments with at least one Global Streetscapes image, not the full street network.
- Global Streetscapes may not include every Mapillary / KartaView image; absence here is not absence on the source platforms.
- Comparability is assessed from metadata only (time, season, position, heading). Occlusion, construction hoarding, camera height and image quality require visual review.
- Pooling all months for tropical cities does not control lighting, weather or vegetation state.
- Fixed-length units are approximated by projecting image positions onto each edge's main axis.

Raw data and downloaded images are not redistributed in this repository.

---

## References

Hou, Y., et al. (2024). Global Streetscapes — A comprehensive dataset of 10 million street-level images across 688 cities for urban science and analytics. *ISPRS Journal of Photogrammetry and Remote Sensing*, 215, 216–238.

Fan, Z., Feng, C.-C., & Biljecki, F. (2025). Coverage and bias of street view imagery in mapping the urban environment. *Computers, Environment and Urban Systems*, 117, 102253.

Tan, K. (2026). You cannot photograph the same street twice: Reliability limits in vision-language measurement of urban change. *arXiv:2609.00649*.

---

*Yumeng Zhang · Carnegie Mellon University · November 2026 · Work in progress*
