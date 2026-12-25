# Phase 8 sources: PLM25 and BurnCube

Checked on 2026-12-25, before the test set is opened. Both sources can be read. Each was tested on one training fire.

| Source | Result | Open point |
| --- | --- | --- |
| Public Land Management (PLM25) | Works | Shows land status in December 2026, not in 2019–20 |
| DEA BurnCube, Sentinel-2, 2020 financial year | Works | The benchmark layer marks much more land as burnt than the label of the test fire ([Test](#test-on-2020-w202034041)) |

**Test set.** No PLM25 or BurnCube value inside the Test AOI was requested. The code refuses any area that touches it. The two BurnCube tiles used here lie outside it, and no PLM25 polygon that was downloaded reaches it.

Every measured number below comes from `reports/metrics/phase_08_sources.json`. URLs, layer names and the rule are in `configs/config.yaml` → `sources.plm25`, `burncube` and `source_check`. Areas are computed in EPSG:3577.

## 1. Public land: PLM25

| Item | Value |
| --- | --- |
| Service | DataVic WFS, `https://opendata.maps.vic.gov.au/geoserver/wfs`, the same as for the labels |
| Layer | `open-data-platform:plm25`, 90,536 polygons |
| CRS | EPSG:7844 (GDA2020). Reprojected to EPSG:3577 here |
| Date | Published 17 December 2026 (`vers_date`), updated quarterly |
| Licence | CC BY 4.0, State of Victoria (DEECA) |
| Scale | 1:25,000, horizontal accuracy 25 m |
| Catalogue | <https://discover.data.vic.gov.au/dataset/public-land-management-plm25> |

**Columns:** `gener_type`, `gener_desc`, `poly_sourc`, `name`, `label`, `labelshort`, `name_sourc`, `lu_code`, `mmgt_ongen`, `mmgt_ongrd`, `mmtgen`, `rec_cat`, `rec_sbcat`, `plu_code`, `study_area`, `area_code`, `rec_code`, `prims_id`, `mng_group`, `mng_spec`, `iucn_cat`, `date_lccap`, `date_est`, `impl_stat`, `res_date`, `stgame_res`, `act`, `addtl_acts`, `sched`, `pkarea_ty`, `lga_name`, `lga_code`, `plm_id`, `area_ha`, `perimeter`, `vers_date`, `geom`. `mmtgen` holds the general management type.

### Test on `2024-W202415104`

This fire burnt farmland and forest, 328 km from the Test AOI. **65.6% of its label area is public land** (13,987.1 of 21,311.6 ha).

| Management type (`mmtgen`) | Area inside the label (ha) |
| --- | --- |
| National parks and nature conservation reserves | 6,244.4 |
| State forest | 6,227.7 |
| Plantation | 1,419.7 |
| Other public land | 93.6 |
| Blank | 1.7 |

The polygons do not overlap inside this label.

### What to know before Phase 8

- **Limitation: PLM25 shows land status in 2026, not in 2019–20.** Only the current version is published, so land that changed status since then is counted by its status today. The Phase 8 report must state this with every public and private result.
- **Plantations on public land count as public,** although they are managed commercially.
- **The layer also covers the sea** up to 3 nautical miles. This does not matter for burnt land.
- **The server filter expects latitude first.** With longitude first it returns zero polygons and no error. The code handles this, and an empty answer raises an error.

## 2. DEA benchmark: BurnCube

| Item | Value |
| --- | --- |
| Product | `ga_s2_ard_bc_fyear_3`, version 3-0-0, Sentinel-2A and 2B, 2020 financial year |
| Files | `https://dea-public-data-dev.s3.ap-southeast-2.amazonaws.com/projects/burn_cube/derivative/ga_s2_ard_bc_fyear_3/3-0-0/x41/y13/2019-07-01--P1Y/…_final_<layer>.tif`, readable without an account |
| Period covered | 1 July 2019 to 30 June 2020 |
| Reference period | 1 July 2015 to 30 June 2019, from the GA task table |
| Resolution and CRS | 30 m, EPSG:3577, tiles of 96 x 96 km |
| Nodata | **None declared in the files.** 0 means both "not burnt" and "never observed". Only `count` tells them apart |
| Files made | June 2023, metadata July 2023 |
| Licence | CC BY 4.0, Geoscience Australia, <https://dx.doi.org/10.26186/149057> |
| Status | **Interim** |

GA says these outputs are developmental, a proof of concept, and should not be treated as endorsed, authoritative or quality assured ([catalogue record](https://ecat.ga.gov.au/geonetwork/srv/api/records/0303294e-02d1-43bf-a43c-36519c2e4b49)). Phase 8 should repeat this next to every BurnCube number.

### Layers

Meanings come from the GA report (Section 3) and the [processing code](https://github.com/GeoscienceAustralia/burn-mapping/tree/4e6eda732) of 30 June 2023, the last version before the files were made.

| Layer | Meaning | Values |
| --- | --- | --- |
| `severe` | Core of the burnt area: spectrum and NBR differ strongly from the four-year reference in at least two observations in a row | 0, 1 |
| `moderate` | `severe` plus connected pixels with a weaker drop, added by region growing. The code calls it the burn extent | 0, 1 |
| `cleaned` | `moderate`, kept only for patches near a satellite hotspot | 0, or month 1–12 |
| `corroborate` | Within 4 km of a hotspot. Not a burnt layer | 0, 1 |
| `severity` | Strength of the change added up over time | 0 and up |
| `duration` | Days for which the change lasted | 0 and up |
| `startdate` | First date of the change, in nanoseconds since 1970 | NaN where not burnt |
| `count` | Number of usable observations in the year | 0 and up |
| `wofs…` | The seven layers other than `count`, set to 0 where water was frequent | As above |

The names `severe` and `moderate` are not fire severity classes. GA states that severity was not mapped in this work.

GA's report says water is masked above 30% of observations. The code uses 20% or more.

### Rules

- **Benchmark:** a pixel is burnt when `wofsmoderate` is above 0.
- **Always reported next to it:** a pixel is burnt when `wofssevere` is above 0.
- In both, a pixel has no data when `count` is 0, and every other pixel is unburnt.

For the comparison, each 20 m pixel takes the BurnCube pixel under its centre.

The benchmark rule was committed in `810d2ef`, before any pixel value was read. Reasons, all from the documentation:

1. **It is the full extent.** The report says region growing is applied "so that more moderate burns are also recorded". The labels also cover the whole burnt area, not only its core.
2. **GA examined it.** The report names Severe and Moderate, with water removed, as the only two layers it examines. That rules out `cleaned`.
3. **Water is removed,** as in our own valid pixels (C7).

**The documentation also supports `wofssevere`,** so it is reported too. It was added after the test below, on a training fire, and before the test set was opened. GA's animation notebook uses it to find burnt pixels, and GA's validation notebook uses it as its example. The passages read do not say which of the two layers GA's published scores are based on.

### Test on `2020-W202034041`

A 2019–20 training fire that started on 31 December 2019. Its window is 4.57 km from the Test AOI and lies in tiles `x41y13` and `x41y14`. It has a median of 34 observations per pixel, and 11 pixels have none.

| Layer above 0 | Burnt in the window (ha) | Burnt share of the label's burnt pixels | Burnt share of the label's unburnt pixels |
| --- | --- | --- | --- |
| **`wofsmoderate` (benchmark)** | 184,793.4 | 98.2% | 45.6% |
| **`wofssevere` (reported next to it)** | 119,569.1 | 88.5% | 14.3% |
| `wofscleaned` | 182,935.8 | 98.2% | 44.4% |
| `moderate` | 184,829.8 | 98.2% | 45.6% |
| `severe` | 119,580.2 | 88.5% | 14.3% |
| `cleaned` | 182,972.2 | 98.2% | 44.4% |

The two shares use the valid pixels of our label. `severity` and `duration` are above 0 on the same share of pixels as `severe`, so they give no further option.

- **The layers are read in the right place:** nearly all of the label is found.
- **The benchmark layer overmaps this fire.** Almost half of the land our label calls unburnt is burnt in BurnCube.
- **41.9% of the pixels it calls burnt have a start date before the fire began.** *Guess:* drought in spring 2019 looks like a burn against a four-year reference. This was not tested.

The benchmark layer was not changed after seeing this, because that would be choosing by score.

### Documented limitations

From the catalogue record and Section 7.6 of the [GA report](https://d28rz98at9flks.cloudfront.net/149057/2.DRAFT-ARDC-WP5-HistoicBurntArea_149057_01_0.pdf):

- **Missed burns:** cloud and smoke, small or patchy fires, fast regrowth, and cool burns hidden under the canopy.
- **False burns:** missed cloud or shadow, cropping and clearing, and flooded land.
- **Reference image:** a four-year median can miss fires in vegetation that changes quickly.

For our comparison:

- **The period differs.** BurnCube covers a whole year, our model one image pair. It can include burns outside the dates of our image pair, such as planned burns and other fires of that year. The Phase 8 report must state this.
- **The pixels differ:** 30 m against 20 m.

## 3. Decision

**Decided (Philip, 2026-12-25): Phase 8 reports both BurnCube layers.** The rules are in PRD C11 and in `configs/config.yaml` → `burncube`. `wofsmoderate` is the benchmark, and `wofssevere` is always reported next to it. Neither is dropped or swapped after the test set is opened.

The Benchmark row in the PRD now says that BurnCube is interim.

## 4. Disclosure

GA's report gives validation results for a study site in Eastern Victoria. While looking for the method text, one summary paragraph with three of those figures was read, before the rule was written. They are not repeated here and were not a reason for the rule. The sections with that site's results and maps were not opened, nor were the tile thumbnails.

## How to reproduce

```bash
conda activate victoria-burnt
python scripts/check_phase_08_sources.py
python -m pytest
```
