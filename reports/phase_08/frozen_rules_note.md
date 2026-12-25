# Why there are three frozen rule files

- `frozen_rules.json` (2026-12-25 01:47:13 UTC): the first version, written from PRD C1 to C11. Kept unchanged. Its code is in commit `b580bfe`.
- `frozen_rules_c12.json` (2026-12-25 02:43:07 UTC): follows PRD C12. Its code is in commit `e0f7cf4`.
- `frozen_rules_c12_v2.json`: the version in force. Same rules, one bug fixed in `imagery.py`.

**Why it changed.** Philip approved C12 before the test lock was opened, but the text reached the coder afterwards. The first version therefore broke C12.

| Rule | First version | C12 version |
| --- | --- | --- |
| Other 2019–20 bushfires in a grid | Burnt | Ignored, whatever their date |
| Fire polygon | Clipped to the Test AOI | Clipped to the Test AOI and to Victoria |
| Land outside the Test AOI | No explicit mask | Ignored, with its own reason code |
| Per-fire scores | Pixels owned by the fire | The fire's whole grid |
| Pooled scores and area error | Owned pixels, ties to the larger fire | Owned pixels, ties to the first fire ID |
| Image without a qualifying date | Fire dropped | Tier 2 composite; tier 3 when that fails C6 |
| Error analysis classes | Own choice | Those of C12, with recall by severity class |
| Extra result without burns outside the image pair | Yes | Removed, C12 does not have it |
| Scoring step | Two locks, single run | Two locks, single run, `--final-run` |

**Not changed:** the model file, its threshold 0.60, the 5x5 filter, the baseline 0.07, the reference 0.10 and the BurnCube rules.

**Why the second C12 file.** The visual check of the test images found a bug. On 2020-01-28 the satellite recorded two overlapping scenes per tile. The contiguity flag 0 ("no data in this scene") of the first scene hid the data of the second. The log then said 0% of `2020-W202044043` was clear, while every pixel had data. C6 and C7 ask whether a pixel has data on that date, so the code was wrong and the rule was not. Now a pixel has data when any scene of the date has. No threshold or rule changed.

- Found and fixed **after** the test images of the first selection were seen. No test label grid, feature file or prediction existed.
- Test area: 4 of 156 dates have doubled scenes. Every scene statistic of the seven fires was computed again.
- Training data: 9 of 829 dates have doubled scenes. All nine give the same clear shares as in Phase 3, so no training fire changes.
- The rehearsal still equals Phases 4 to 6 exactly.

**What was known about the test set at the second freeze:** the fire outlines, the hotspot end dates and the cloud cover of the image dates. No test label grid, feature file or prediction existed. Both C12 files record the number of test label grids found at that moment (0).

The hash of `labels.py` and of the new `composite.py` is now part of the frozen state, because both decide which pixels are scored.
