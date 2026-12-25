# Why there are two frozen rule files

- `frozen_rules.json` (2026-12-25 01:47:13 UTC): the first version, written from PRD C1 to C11. Kept unchanged. Its code is in commit `b580bfe`.
- `frozen_rules_c12.json`: the version in force. It follows PRD C12.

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

**What was known about the test set at the second freeze:** the fire outlines, the hotspot end dates and the cloud cover of the image dates. No test label grid, feature file or prediction existed. `frozen_rules_c12.json` records the number of test label grids found at that moment.

The hash of `labels.py` and of the new `composite.py` is now part of the frozen state, because both decide which pixels are scored.
