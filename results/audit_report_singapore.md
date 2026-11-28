# Longitudinal coverage audit — Singapore

- Images in GS for city: 22,579; usable after snapping/filters: 16,013
- Street segments with >=1 image: 951
- Settings: min gap 1.0 yr, heading tolerance ±45.0°, snap <= 10.0 m, tropical=True, quality=None, exclude_footway=True, min_year=2013, max_pos_dist=25.0 m, allow_opposite=False, max_hour_diff=None, unit_length=None

## Segments by longitudinal tier

| tier                                                                    |   n_segments |   share |
|:------------------------------------------------------------------------|-------------:|--------:|
| A: 3 pairwise-comparable periods (persistence candidate, metadata only) |           83 |   0.087 |
| B: >=1 comparable pair (2-period, needs corroboration)                  |          198 |   0.208 |
| C: repeated but not comparable                                          |          224 |   0.236 |
| D: single campaign                                                      |          446 |   0.469 |

## Tier by OSM highway type

| highway                    |   A: 3 pairwise-comparable periods (persistence candidate, metadata only) |   B: >=1 comparable pair (2-period, needs corroboration) |   C: repeated but not comparable |   D: single campaign |   All |
|:---------------------------|--------------------------------------------------------------------------:|---------------------------------------------------------:|---------------------------------:|---------------------:|------:|
| ['service', 'residential'] |                                                                         0 |                                                        0 |                                1 |                    0 |     1 |
| primary                    |                                                                        26 |                                                       41 |                               34 |                   24 |   125 |
| primary_link               |                                                                         0 |                                                        7 |                                0 |                    7 |    14 |
| residential                |                                                                         9 |                                                       62 |                               93 |                  201 |   365 |
| service                    |                                                                         3 |                                                       25 |                               46 |                  157 |   231 |
| tertiary                   |                                                                         5 |                                                       14 |                               19 |                   33 |    71 |
| tertiary_link              |                                                                         0 |                                                        0 |                                0 |                    3 |     3 |
| trunk                      |                                                                        29 |                                                       33 |                               11 |                    7 |    80 |
| trunk_link                 |                                                                         2 |                                                        6 |                                8 |                    3 |    19 |
| unclassified               |                                                                         9 |                                                       10 |                               12 |                   11 |    42 |
| All                        |                                                                        83 |                                                      198 |                              224 |                  446 |   951 |

## Tier by segment length

| length_bin   |   A: 3 pairwise-comparable periods (persistence candidate, metadata only) |   B: >=1 comparable pair (2-period, needs corroboration) |   C: repeated but not comparable |   D: single campaign |   All |
|:-------------|--------------------------------------------------------------------------:|---------------------------------------------------------:|---------------------------------:|---------------------:|------:|
| <=25m        |                                                                        15 |                                                       49 |                               78 |                  169 |   311 |
| 25-50m       |                                                                        24 |                                                       52 |                               55 |                  115 |   246 |
| 50-100m      |                                                                        20 |                                                       53 |                               44 |                  103 |   220 |
| 100-200m     |                                                                        17 |                                                       34 |                               37 |                   45 |   133 |
| >200m        |                                                                         7 |                                                       10 |                               10 |                   14 |    41 |
| All          |                                                                        83 |                                                      198 |                              224 |                  446 |   951 |

## Distinct capture campaigns per year

|   date |   n_campaigns |
|-------:|--------------:|
|   2015 |            52 |
|   2017 |            36 |
|   2018 |             3 |
|   2019 |            28 |
|   2020 |             5 |
|   2021 |             5 |
|   2022 |             2 |
|   2023 |             2 |

## Pilot sample: 100 segments from tiers A/B, stratified by highway type

See pilot_sample_segments.csv and pilot_sample_images.csv.

## Caveats
- Denominator = segments with at least one GS image, not all streets in the city.
- Global Streetscapes may not contain every Mapillary/KartaView image of the city;
  absence here is not proof of absence on the source platforms.
- Spatial extent of the imaged area: lat 1.2963-1.3182, lon 103.7988-103.8208 (check whether this is the whole city or a sub-area before generalising).
- Season matching does not control lighting, weather or phenology within a season.
- Comparability is a metadata screen only. Pairs still need visual review
  (occlusion, construction hoarding, camera height, image quality).