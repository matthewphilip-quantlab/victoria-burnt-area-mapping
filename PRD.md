# PRD: Victoria Burnt Area Mapping from Satellite Imagery

Dec 21, 2026 · @Philip Setiawan

## Summary

This project maps burnt areas in Victoria from Sentinel-2 imagery and measures them in hectares. The model trains on other Victorian bushfires from the Sentinel-2 era and is tested once on East Gippsland during Black Summer 2019–20.

Its function is post-fire assessment, not early detection or prevention. Model output is compared with Victoria’s official fire history labels and Digital Earth Australia (DEA) burnt area products.

This is a Data Science portfolio project for the Australian job market, published as the GitHub repo `victoria-burnt-area-mapping`. It shows the full DS cycle: multi-source data, a split by fire event, a classical baseline, ML models, and honest error analysis.

## Goals and non-goals

The main goal is an ML model that beats the dNBR baseline at mapping burnt area in East Gippsland, with a defensible hectare estimate.

**Goals**

1. Build a Sentinel-2 pre- and post-fire imagery pipeline for selected Victorian bushfires.
2. Set a dNBR threshold baseline, then train an ML model that beats it on the test set.
3. Measure burnt area in East Gippsland and compare it with the official labels and the DEA product.
4. Document label limitations honestly in the README.
5. Deliver an interactive map and a README ready for a portfolio.

**Non-goals**

- Active fire detection or early warning.
- Fire risk or prevention modelling (a candidate Part 2).
- An operational or real-time system.
- A severity model for East Gippsland, because it is out of scope.
- Replacing official DEA or government products.

## Users and use cases

The primary readers are recruiters and interviewers for Data Scientist roles in Australia. The stakeholders below are simulated to frame the project’s outputs.

| Stakeholder | Their question | Project output that answers it |
| --- | --- | --- |
| DS recruiter / interviewer | Can this candidate do DS on messy real-world data? | README, evaluation protocol, error analysis |
| Insurance claims team | Which properties sit inside the burnt area? | Burnt area map + area per region |
| Disaster recovery agency | How large is the damage, and where? | Total hectares and a map per fire |
| Fire prevention planner | Which areas burnt recently, and which have not burnt for years? | Burnt area map as input to fire history |
| Ecology researcher | Which areas need recovery monitoring? | Post-fire burnt area map |

## Scope and constraints

The whole project stays in Victoria. Its single test set is East Gippsland during Black Summer 2019–20.

| Component | Decision |
| --- | --- |
| Region | Victoria only |
| Task | Burnt area mapping: binary burnt / unburnt classification per pixel |
| Test set (locked) | East Gippsland, Black Summer 2019–20 |
| Train and validation set | Other Victorian bushfires of at least 500 ha in the Sentinel-2 era (fire seasons 2016–17 to 2023–24, see C3), across different regions and seasons |
| Labels | Fire History Records of Fires across Victoria (DataVic) |
| Imagery | Sentinel-2 from DEA via STAC/API: one pre-fire and one post-fire image per fire, each within 30 days of the fire |
| Working resolution | 20 m, matching the Sentinel-2 SWIR band used by NBR |
| Benchmark | Geoscience Australia burnt area product (BurnCube, interim) over the same area |
| Optional | Severity model, only on Victorian fires that have severity labels |

Fires whose polygons overlap the East Gippsland test area are excluded from training. This prevents spatial leakage.

## Data sources

All data sources are free. Victorian labels are licensed CC BY 4.0 and must be attributed.

| Data | Contents | Used for |
| --- | --- | --- |
| [Fire History Records of Fires across Victoria](https://discover.data.vic.gov.au/en_AU/dataset/fire-history-records-of-fires-across-victoria) | Fire polygons since 1903, including planned burns; severity data for wildfires | Train, validation and test labels |
| [Fire history overlay of most recent fires](https://discover.data.vic.gov.au/dataset/fire-history-overlay-of-most-recent-fires) | The last fire per location, a lighter version | Quick checks and EDA |
| [Vicmap Admin – Local Government Area (LGA) Polygon Aligned to Property](https://discover.data.vic.gov.au/dataset/vicmap-admin-local-government-area-lga-polygon-aligned-to-property) | Victorian local government area boundaries, CC BY 4.0 | East Gippsland Shire boundary for the C1 test area; LGA name per fire |
| [DEA data and products](https://ga.gov.au/scientific-topics/dea/dea-data-and-products) | Landsat and Sentinel-2 imagery calibrated for Australian conditions | Pre- and post-fire imagery |
| [DEA BurnCube, Sentinel-2, 2020 financial year](https://ecat.ga.gov.au/geonetwork/srv/api/records/0303294e-02d1-43bf-a43c-36519c2e4b49) (`ga_s2_ard_bc_fyear_3`, Geoscience Australia, CC BY 4.0) | Burnt area from 1 July 2019 to 30 June 2020 at 30 m. **Interim:** a proof of concept of September 2023, not an endorsed or quality-assured product | Model benchmark in Phase 8 |
| [Sen2Fire](https://zenodo.org/records/10881058) (optional) | 2,466 Sentinel-2 13-band patches, active fire in NSW 2019–20, 6.3 GB | Warm-up only, not a project label |
| [DEA Hotspots](https://knowledge.dea.ga.gov.au/data/product/dea-hotspots/) (Geoscience Australia, CC BY 4.0) | Satellite active-fire detections since 2002 | Estimating fire end dates for the post-fire image window (C2) |
| [Public Land Management (PLM25)](https://discover.data.vic.gov.au/dataset/public-land-management-plm25) (DEECA, CC BY 4.0) | Public land in Victoria at 1:25,000 | Public vs private land in the Phase 8 error analysis. Land outside PLM25 counts as private |
| [Fire severity map of the major fires in Gippsland and north east Victoria in 2019/20](https://discover.data.vic.gov.au/dataset/089eb4d7-9a41-4c46-aba1-d0da98863c7c) (DataVic, CC BY 4.0) | Severity classes modelled from Sentinel-2, about 85% accurate, not checked on the ground | Phase 8 error analysis only, never as a label |

**Key notes on the Victorian labels**

- Coverage is mainly public land. CFA data for private land is included only from 2009.
- A modelled severity map exists for the 2019–20 Gippsland fires. It comes from the same satellite, so it is not independent ground truth.
- Planned burns are mixed in with bushfires and must be filtered by fire type.

## Functional and non-functional requirements

The system must run from scratch and reproduce the same numbers.

**Functional**

1. **FR-1** Filter Victorian fires: bushfire type, Sentinel-2 era, and at least 500 ha.
2. **FR-2** Fetch pre- and post-fire imagery from DEA via STAC/API, each within 30 days of the fire, with cloud masking.
3. **FR-3** Compute spectral indices: NBR, dNBR, NDVI, and NDMI (optional).
4. **FR-4** Rasterise label polygons onto the 20 m image grid, with a 40 m (2-pixel) grey-zone mask along polygon edges.
5. **FR-5** Run the dNBR threshold baseline.
6. **FR-6** Train a per-pixel ML model (random forest or LightGBM); U-Net is decided after Phase 6.
7. **FR-7** Evaluate per fire and in total, including area in hectares.
8. **FR-8** Compare the model with the DEA product over the same area.
9. **FR-9** Show an interactive map: pre- and post-fire imagery, predictions, labels, and an error map.

**Non-functional**

- **NFR-1 Reproducible:** fixed seeds, all parameters in a config file, pinned library versions, raw data not committed.
- **NFR-2 Hardware:** runs on a MacBook Air M5 32 GB. U-Net may use a Kaggle GPU.
- **NFR-3 Storage:** the area per fire is bounded so the data fits on local disk.
- **NFR-4 Locked test set:** East Gippsland is used once, in Phase 8.
- **NFR-5 Licensing:** CC BY 4.0 attribution for Victorian data appears in the README.
- **NFR-6 Code structure:** logic in `src/`, exploration in `notebooks/`. Each phase produces auditable artefacts.
- **NFR-7 Language:** README, PRD and code comments are in English.

## Methodology and evaluation protocol

Data is split by fire event, never by pixel. Each fire sits entirely on one side of the split.

**Data split**

- **Train and validation:** Victorian bushfires of at least 500 ha in the Sentinel-2 era, with cross-validation grouped by fire.
- **Test:** East Gippsland 2019–20, locked until Phase 8.
- Fires whose polygons touch the test area are excluded from training.

**Labels**

- Positive: pixels inside a bushfire polygon.
- Negative: pixels outside the polygon, inside that fire’s bounding box.
- Grey zone: a 40 m (2-pixel) band along polygon edges is ignored in training and evaluation.
- Planned burns are not used as positive labels.

**Imagery**

Pre-fire image = the last cloud-free image before ignition. Post-fire image = the first cloud-free image after containment. Each must fall within 30 days of the fire; fires without a qualifying image are dropped and logged.

**dNBR baseline**

```latex
\mathrm{NBR} = \frac{\mathrm{NIR} - \mathrm{SWIR_2}}{\mathrm{NIR} + \mathrm{SWIR_2}} \qquad \mathrm{dNBR} = \mathrm{NBR}_{\text{pre}} - \mathrm{NBR}_{\text{post}}
```

Pixels with dNBR above the threshold count as burnt. The threshold is tuned on train and validation data; common thresholds from the literature serve as a reference.

**Models**

1. Per-pixel random forest or LightGBM. Features are pre- and post-fire bands, spectral indices, and their differences.
2. U-Net on image tiles, to use spatial context. Go or no-go is decided after Phase 6.

**Metrics and analysis**

- IoU and F1 for the burnt class, plus precision and recall.
- Area error in hectares and as a percentage of the label.
- Breakdown per fire, and separately for public vs private land.
- Error analysis: polygon edges, cloud and smoke, pre-fire NDVI, fire severity class (C12).
- Three-way comparison in East Gippsland: model vs label, DEA vs label, model vs DEA.

## Success metrics

The project succeeds if the ML model beats the dNBR baseline in East Gippsland and every result can be reproduced. The targets below are initial and get reviewed once the baseline is done in Phase 5.

| Metric | Initial target | Measured in |
| --- | --- | --- |
| IoU of ML model vs dNBR baseline (primary) | Validation: mean per-fire IoU above 0.823, and a higher IoU than the baseline on at least 30 of the 45 fires. Test: IoU higher than the frozen baseline | Phase 6–8 |
| Pooled validation IoU (secondary) | Above 0.775, the better of the two dNBR rules. Reported, not a pass condition, because one fire holds 45% of the burnt pixels | Phase 6–7 |
| Mean validation IoU without the five traced labels | Always reported next to the primary score (baseline: 0.802) | Phase 6–7 |
| East Gippsland area error | Within ±15% of the label area, always reported with IoU | Phase 8 |
| Number of training fires | At least 10 fires of 500 ha or more pass the filter | Phase 2 |
| Reproducibility | A clean clone reproduces the same metrics | Phase 9 |
| Portfolio completeness | README, interactive map, one-page summary | Phase 9 |

## Assumptions, risks and limitations

The biggest risk lies in the labels, not the model. Victoria’s official polygons are assumed accurate enough to serve as ground truth, and cloud-free Sentinel-2 imagery is assumed available within 30 days of each fire.

| Risk | Impact | Mitigation |
| --- | --- | --- |
| Private land labels are incomplete | Correct predictions count as false positives | Evaluate public and private land separately |
| Planned burns mixed into the data | Noisy positive labels | Filter by fire type |
| Imprecise polygon edges | Spurious errors along boundaries | 40 m grey zone along polygon edges |
| Cloud and smoke | No qualifying image within 30 days; vegetation regrowth | Cloud mask, 30-day window, visual checks, dropped fires logged |
| Domain shift to East Gippsland | Test score well below validation | Diverse training fires; report the gap |
| Spatial leakage across splits | Overly optimistic scores | Split by fire; exclude fires touching the test area |
| DEA access changes or proves difficult | Imagery pipeline stalls | Fallback: Google Earth Engine or Microsoft Planetary Computer |
| Limited storage and compute | Slow processing on the Mac | Bounded areas, 20 m resolution, tiled processing |

## Phases

The project runs in 9 phases. A phase starts only after the previous phase passes its audit gate.

| Phase | DS purpose | Deliverables | Audit gate |
| --- | --- | --- | --- |
| 1/9 Repo and environment setup | Reproducibility from day one | Repo `victoria-burnt-area-mapping`, environment file, `PRD.md`, `CLAUDE.md`, folder structure | Environment rebuilds from scratch |
| 2/9 Label EDA | Understand the ground truth before touching imagery | EDA notebook; stats on size, year, type, public/private; candidate fire list (≥ 500 ha) | Filter rules written down; test set locked |
| 3/9 Imagery access and areas | Data acquisition | STAC/API download script for pre- and post-fire imagery (≤ 30 days); table of dates and cloud cover | Imagery checked visually; consistent CRS; dropped fires logged |
| 4/9 Features and label rasterisation | Feature engineering | Per-fire dataset: features, label mask, 40 m grey-zone mask | Labels overlay imagery correctly; no test fire in training |
| 5/9 dNBR baseline | Benchmark before ML | Chosen threshold; validation metrics per fire | Baseline numbers recorded before any ML training |
| 6/9 Per-pixel ML model | Main model with grouped CV | RF/LightGBM model, metrics per fold, feature importance | CV grouped by fire; beats baseline on validation; U-Net go/no-go decided |
| 7/9 U-Net (if go) | Spatial context | Skipped (C11) | Skipped (C11) |
| 8/9 Final evaluation | Honest test in East Gippsland | Metrics report, DEA comparison, error map, public/private analysis | Test set used once; all numbers from one run |
| 9/9 Visualisation and documentation | Communicating results | Interactive map, README, one-page summary | Limitations explained; repo runs for someone else |

## AI workflow: auditor and coder

Claude chat plans and audits, Claude Code writes the code, and Philip runs it and decides.

*Diagram: Every phase passes a chat audit before moving on (workflow · 3 roles, 1 audit gate per phase)*

**Working rules**

- Claude Code reads `PRD.md` and `CLAUDE.md` at the start of every session.
- One prompt covers one phase. Each report opens with “Phase x/9” and a short note on what that DS step is for; bug-fix-only reports skip the header.
- Each phase hands over auditable artefacts: code, notebooks, metrics in files (e.g. JSON), and figures.
- The chat audit checklist: data leakage, split by fire, baseline recorded, test set untouched, numbers match the artefacts.
- Decisions that change scope go into the PRD first, then into code.
- A new Claude Code session starts at the beginning of every phase, and mid-phase before context reaches about 300K tokens (below the 400K autocompact threshold), after progress is written to the phase report.

## Clarifications (v1.1)

Four clarifications were added on 21 Dec 2026 to remove ambiguity before Phase 2.

### C1. Test area definition

- Test fires: all bushfire polygons from the DataVic Fire History dataset for the 2019–20 fire season whose geometry intersects the East Gippsland Shire boundary, including fires only partly inside it. Evaluation is clipped to the Test AOI.
- Test AOI: the bounding box of these test polygons, expanded by a 5 km buffer.
- Leakage rule: any training fire whose polygon intersects the Test AOI is excluded from training and validation. Excluded fires are listed in the phase report with their IDs and the reason.
- Evaluation labels: test fires are identified at record level. In Phase 8, the positive label inside the Test AOI is the union of all 2019–20 bushfire records that intersect the AOI, clipped to it, including pieces that do not touch the shire. Other fires are not counted as unburnt by mistake. Changed by C12: other fires inside a test fire's grid are ignored instead of counted as burnt.

### C2. Imagery date windows (30-day rule)

- Pre-fire image: acquired no more than 30 days before the fire start date.
- Post-fire image: the first qualifying image after the fire end date, and no more than 30 days after it. Fire History has no end date for in-scope bushfires, so the end date is estimated as the date of the last MODIS or VIIRS detection in DEA Hotspots inside the fire polygon plus a 1 km buffer, counting from the start date and stopping at the first gap of more than 14 days. If a fire has no detections, the start date is the anchor and the fire is flagged. The same rule applies to the test fires in Phase 8.
- The available date columns in Fire History (start, end, and their completeness) are verified in Phase 2, and the result is recorded in the Decision log.

### C3. Sentinel-2 temporal range

- In-scope fire seasons: 2016–17 through 2023–24 (inclusive).
- This range is confirmed against actual Sentinel-2 availability in the DEA STAC catalogue during Phase 3. Any season dropped for missing imagery is recorded in the Decision log.

### C4. Coordinate reference system for area

- All area calculations (hectares) use EPSG:3577 (GDA94 / Australian Albers, equal-area).
- Data may be processed in other CRSs, but geometries and rasters are reprojected to EPSG:3577 before any area is computed. Reports state the CRS used for every area figure.

### C5. Victoria-only rule
- A candidate fire must have at least 50% of its area (EPSG:3577) inside Victoria, defined as the union of the Vicmap LGA polygons. Other fires are dropped and logged.

### C6. Qualifying image rule
- One image is one acquisition date, with all Sentinel-2 tiles from that date mosaicked. It qualifies when at least 90% of pixels inside the fire polygon and at least 80% of pixels inside its bounding box are clear. Missing pixels, cloud and cloud shadow count as not clear, using the DEA cloud mask.
- Pre-fire: the latest qualifying date before the start date. Post-fire: the earliest qualifying date after the C2 end date. Both stay within the 30-day windows.
- A date that fails the visual check (for example smoke the mask missed) is rejected with a reason, and the next qualifying date is used. If none is left, the fire is dropped and logged.

### C7. Valid pixels and ignore mask
- A pixel is used only if it has data and is clear in both images. Cloud, cloud shadow and snow in the DEA mask are excluded, and cloud and shadow are grown by 100 m because the mask misses their edges. Water in the pre-fire image is excluded.
- The 40 m grey zone applies on each side of every polygon edge, including holes.
- Land outside the fire polygon that another fire or planned burn covered, starting from 30 days before the pre-fire image up to the post-fire image, is ignored, not labelled unburnt. Records of the same season with no start date are treated the same way.
- Leakage-excluded records may be read for this purpose only, and only outside the Test AOI. The code returns just an ignore mask, never polygons or attributes. Test fire records are never read for this.
- The same valid-pixel, grey-zone and ignore rules apply in Phase 8, with the changes in C12.

### C8. Validation folds
- Five folds, grouped by fire. Fires whose bounding boxes lie within 5 km of each other share a fold, whatever their season. Folds are balanced by number of fires, then area, and fixed before any threshold or model is tuned.

### C9. Baseline and validation protocol
- Rule: a valid pixel is burnt when dNBR is above the threshold. No smoothing or other clean-up.
- Threshold search: -0.20 to 0.80 in steps of 0.01. The chosen threshold has the highest mean per-fire IoU of the burnt class over the training fires. Ties take the lowest threshold.
- Validation: for each fold, the threshold is tuned on the other four folds and scored on the held-out fold. Every fire is scored exactly once.
- Primary score: the mean of the 45 per-fire validation IoUs, so that one very large fire does not dominate. Pooled scores are also reported.
- Final baseline threshold: tuned with the same rule on all 45 fires, then frozen for Phase 8. Its score on those 45 fires is not a validation score.
- Phase 6 and Phase 7 models use the same folds, valid pixels and primary score.
- Phase 8 also reports dNBR above 0.10 as an untuned reference. The official baseline stays the frozen 0.07. If the model beats 0.07 but not 0.10, the report says so plainly.

### C10. Per-pixel model protocol
- Features: the 39 bands of features.tif. Location, date, fire ID and fold are never features.
- Training sample: 5,000 burnt and 5,000 unburnt valid pixels per fire, drawn at random with the config seed, so every fire has equal weight.
- Candidates: a short list of random forest and LightGBM settings, fixed in the config before any score is seen.
- Selection: for each outer fold, the candidate and its probability threshold are chosen by cross-validation inside the other four folds, using the mean per-fire IoU. The held-out fold plays no part in any choice.
- Scoring: every valid pixel of the held-out fires, with the C9 metrics. No smoothing or other clean-up in the primary score.
- Final model: the same selection run on all 45 fires, then refitted on all 45 and frozen for Phase 8. Its score on those fires is not a validation score.

### C11. U-Net decision and Phase 8 outputs
- U-Net: no-go. The per-pixel model met both primary targets (mean per-fire validation IoU 0.933, better than the baseline on 40 of 45 fires), and many of the remaining large errors look like label errors. Phase 7 is skipped.
- The official Phase 8 result is the frozen Phase 6 model at probability above 0.60, without clean-up.
- A 5x5 majority filter, as implemented in Phase 6, is applied to the same predictions and reported next to it as a secondary result. It never replaces the official result, whichever scores higher.
- The model, its threshold, the filter and the baseline are not changed after the test set is opened.
- External benchmark: BurnCube Sentinel-2, 2020 financial year (Geoscience Australia, interim). The benchmark layer is `wofsmoderate` above 0. `wofssevere` above 0 is always reported next to it. A pixel with `count` 0 has no data. Both rules were fixed before the test set was opened, and neither is dropped or swapped afterwards.
- BurnCube covers 1 July 2019 to 30 June 2020, so it can include burns outside the dates of our image pair. The report states this.

### C12. Phase 8 test protocol
- Test fires: fire events (Phase 2 event ID) with at least one C1 test record. The polygon is the union of the event's 2019–20 bushfire records, clipped to the Test AOI and to Victoria (union of the LGA polygons). Fires of at least 500 ha after clipping are evaluated. Smaller ones are listed with their hectares, not scored.
- Each test fire has its own grid (bounding box of its polygon), its own image pair (C2, C6) and the C7 masks, exactly like a training fire. Land outside Victoria and outside the Test AOI is ignored.
- Every other 2019–20 bushfire record inside a grid is ignored there, whatever its date. This replaces the C1 rule that counts them as burnt: such a fire may have burnt before or after this grid's images. Each evaluated fire counts as burnt in its own grid.
- Images, tier 1: one date per image, as in C6. Tier 2, only for an image without a qualifying date: a composite inside the same 30-day window. Each pixel takes the clear date closest to the anchor (latest for pre-fire, earliest for post-fire), where clear means usable under C7, including the 100 m growth. The composite must meet the C6 percentages. Dates rejected by eye are left out. Tier 3: no image, so the fire is not scored; it is logged with its hectares.
- Official test score: the mean per-fire IoU of the frozen model against the frozen baseline, the same score as in validation. Each fire is scored on all valid pixels of its own grid. The test target is met when the model's mean is higher.
- Pooled scores and the area error (target within ±15%) use each pixel once: a pixel in several grids belongs to the fire whose polygon contains it, otherwise to the fire with the nearest polygon, and ties take the first fire ID. If the pooled result and the mean per-fire result disagree on who wins, the report says so plainly.
- Always reported: per-fire scores, tier 1 fires alone, and the share of the test fires' hectares that was scored.
- BurnCube comparisons use only the pixels where BurnCube has data. Model and baseline are scored again on those same pixels.
- Error analysis: public and private land; distance to the polygon edge (40-100, 100-500, over 500 m); within 500 m of masked cloud or shadow, or not; pre-fire NDVI (below 0.3, 0.3-0.6, above 0.6) as a stand-in for vegetation type; and recall by class of the DataVic 2019–20 fire severity map. Steep terrain is not analysed, because the project has no elevation source.
- All choices about fires, dates and masks are made before any prediction exists. Scoring then runs once. A bug found afterwards is fixed only if it breaks a written rule, and both results are reported.

### C13. Fires with a wrong recorded start date
- The official Phase 8 result follows C2, C6 and C12 as written for every test fire, including 2020-W202045016.
- Supplementary result: a test fire gets a second image pair when more than 10% of its detections lie before its recorded start date. The detections are those of C2 (MODIS and VIIRS, polygon plus 1 km), from the corrected start to the C2 end date.
- Corrected start: the first detection reached by counting back from the recorded start date and stopping at the first gap of more than 14 days. This mirrors the C2 rule for the end date.
- Corrected end: the first day by which at least 99% of the detections from the corrected start to the C2 end date have occurred.
- With these two dates as anchors, the windows of C2, the image rules of C6, the tiers of C12 and the masks of C7 and C12 apply unchanged.
- The supplementary result reports that fire alone, and the mean per-fire IoU, pooled IoU and area error of all scored fires with this version of the fire added, or put in place of its official version. It never replaces the official result and does not decide whether the test target is met, whichever is higher.
- Both results come from the same single run.
- An image is rejected by eye only for cloud, smoke, shadow or missing data. A burn scar that is already visible in a pre-fire image is reported, not rejected.
- Known when this rule was written: the weekly detection counts from the recorded start, the number of detections before it, and the cloud cover of the C2 dates. Not known: any image, label or score of this fire.

### C14. Phase 9 display and reproducibility
- The probabilities of the scoring run were not saved. The frozen model may predict the scored fires again, for the interactive map only. The TP, FP, FN and TN of every map must equal the committed `counts.csv` (scope `grid`, reference `label`, subset `all`). If one count differs, the map is not made and the difference is reported.
- No new score, threshold, subset or method is computed on the test set, and no committed result changes. `evaluation.scores_locked` stays true.
- Reproducibility is shown in a clean clone: the environment is built from the lock file, the tests pass, the Phase 8 scores are recomputed from the committed counts, and the Phase 5 and Phase 6 metrics are produced again from the saved data. Downloading all imagery again is not required. What was not tested is stated in the README.

## Decision log

Eleven decisions were settled on 21 Dec 2026, including clarifications C1–C4; two items stay open until their phase.

| Decision | Choice | Applies from |
| --- | --- | --- |
| DEA imagery access | Automated via STAC/API in Python | Phase 3 |
| Minimum fire size | 500 ha (about 12,500 pixels at 20 m) | Phase 2 |
| Imagery time window | Pre- and post-fire images each within 30 days of the fire | Phase 3 |
| Grey zone width | 40 m (2 pixels) along polygon edges | Phase 4 |
| U-Net | No-go. Phase 7 is skipped (C11) (2026-12-25) | Phase 6 |
| Language | README, PRD and code comments in English | Phase 1 |
| Repo name | `victoria-burnt-area-mapping` | Phase 1 |
| C1 Test area and leakage rule | 2019–20 bushfires intersecting East Gippsland Shire; AOI = bounding box + 5 km; training fires touching the AOI excluded and listed | Phase 2 |
| C1 Evaluation labels | All 2019–20 bushfire records inside the Test AOI count as burnt in Phase 8. Changed by C12 (2026-12-25): each test fire is burnt in its own grid; other fires in that grid are ignored. | Phase 8 |
| C2 30-day anchors | Pre: within 30 days before start date. Post: within 30 days after the end date estimated from DEA Hotspots (start date if no detections). Phase 2 found 0% end dates for in-scope bushfires | Phase 3 |
| C3 Sentinel-2 season range | Confirmed against DEA STAC in Phase 3: all fire seasons 2016–17 to 2023–24 have imagery and none is dropped. 2016–17 has Sentinel-2A only, so fewer acquisition dates | Phase 3 |
| C4 Area CRS | EPSG:3577 for every hectare figure | Phase 4 |
| C5 Victoria-only rule | At least 50% of the fire's area inside Victoria | Phase 2 |
| C6 Qualifying image | At least 90% clear inside the polygon and 80% inside the bounding box, one acquisition date per image | Phase 3 |
| C7 Valid pixels | Clear in both images, cloud and shadow grown by 100 m; 40 m grey zone on each side; other burnt land ignored | Phase 4 |
| C8 Validation folds | Five folds grouped by fire; fires within 5 km share a fold | Phase 4 |
| C9 Baseline and validation protocol | Burnt when dNBR is above the threshold with the highest mean per-fire IoU; tuned on four folds, scored on the fifth; primary score is the mean of the 45 per-fire validation IoUs (2026-12-23) | Phase 5 |
| Success targets after the baseline | Primary: mean per-fire validation IoU above 0.823 and a higher IoU on at least 30 of 45 fires. Pooled IoU above 0.775 is secondary. The mean without the five traced labels is always reported. East Gippsland area error stays within ±15%, reported with IoU (2026-12-24) | Phase 6 |
| C9 Untuned reference in Phase 8 | dNBR above 0.10 is reported next to the frozen baseline of 0.07, which stays official (2026-12-24) | Phase 8 |
| C10 Per-pixel model protocol | 39 bands; 5,000 burnt and 5,000 unburnt pixels per fire; candidates fixed in the config; candidate and threshold chosen inside the other four folds; scored on every valid held-out pixel; final model refitted on all 45 fires and frozen (2026-12-24) | Phase 6 |
| C11 Phase 8 outputs | Official result: the frozen Phase 6 model at probability above 0.60, without clean-up. The 5x5 majority filter is a secondary result and never replaces it. Nothing changes after the test set is opened (2026-12-25) | Phase 8 |
| Phase 8 benchmark | DEA BurnCube, Sentinel-2, 2020 financial year (interim) replaces DEA Bushfire Burnt Area NRT, which covers July 2021 to August 2023 and not the 2019–20 test (2026-12-25) | Phase 8 |
| C11 BurnCube layers | Benchmark: `wofsmoderate` above 0. `wofssevere` above 0 is always reported next to it. A pixel with `count` 0 has no data. Neither rule is dropped or swapped after the test set is opened (2026-12-25) | Phase 8 |
| C12 Phase 8 test protocol | One grid, image pair and mask set per test fire of at least 500 ha; other 2019–20 bushfires in a grid are ignored; composites only for an image without a qualifying date; official score is the mean per-fire IoU against the frozen baseline; pooled scores and area error use each pixel once; scoring runs once (2026-12-25) | Phase 8 |
| C12 Severity map | The DataVic 2019–20 fire severity map is used for recall by severity class only, never as a label (2026-12-25) | Phase 8 |
| C13 Fires with a wrong recorded start date | A test fire with more than 10% of its detections before its recorded start date gets a supplementary result with corrected dates. The official result follows C2, C6 and C12 and is never replaced by it (2026-12-25) | Phase 8 |
| C14 Phase 9 display | Test predictions may be made again for the map only, if their counts equal the committed ones; no new score, no change to any result (2026-12-25) | Phase 9 |

**Still open**

- [x] Final list of training and validation fires: 45 fires, 232,951.7 ha (reports/phase_03/image_pairs.csv)
- [x] U-Net go or no-go (end of Phase 6): no-go (C11)
