# Mapping burnt land from space: one-page summary

*A data science portfolio project by Philip Matthew. [Full README](../README.md) · [Interactive map](https://matthewphilip-quantlab.github.io/victoria-burnt-area-mapping/)*

*The map also opens from a downloaded copy of the repo: open `docs/map/index.html` in a browser.*

**Problem.** After a bushfire, people need to know what burnt and how much. The standard method compares two satellite images with one index, dNBR, and one threshold. Does a trained model do better on fires it has never seen?

**Data.** Sentinel-2 images from Digital Earth Australia and official fire outlines from the Victorian Government. 45 bushfires (232,952 ha) for training. The test area is East Gippsland in Black Summer 2019–20. Every image was checked by eye for cloud and smoke.

**Method.** A LightGBM model labels each 20 m pixel as burnt or unburnt from 39 values: bands and indices before the fire, after it, and the change. Validation is split by fire, never by pixel. The rules, the model and the scoring code were frozen first, and the test was then scored once.

**Result.** The model beats the baseline on the official test, and loses on the largest fire.

| | Model | dNBR baseline |
| --- | ---: | ---: |
| **Official:** mean IoU over five fires, 41.7% of the evaluated hectares | **0.894** | 0.828 |
| **Official:** area error | -3.4% | +14.7% |
| **Supplementary:** IoU on the Snowy Complex, the largest fire | 0.819 | **0.865** |

IoU is the overlap between the mapped and the official burnt area: 1 is perfect.

**Weaknesses.**

- Five test fires are too few to claim statistical significance.
- Two large fires are not in the official score, because smoke, cloud or a wrong recorded date left no usable image pair.
- The model is weak on private land (IoU 0.387) and misses light burns under a living canopy (72% found on the Snowy Complex, against 92% for the baseline).
- The official outlines include farmland and unburnt patches, so the "truth" is noisy too.
- The process had a flaw: the test lock was opened before the code was committed. No test prediction existed then.
- The map is not fit for insurance, emergency or legal use.

**What I would do next.** *These are ideas. None of them has been tested.*

1. Add training fires with light burns under a living canopy, the clearest gap on the Snowy Complex.
2. Find or draw better labels for farmland, then measure how much of the private-land error is label noise.
3. Combine the model with dNBR, because dNBR finds light burns that the model misses.
4. Test on more fires from other seasons, with new rules fixed in advance. East Gippsland 2019–20 is used up as a test set.

**How it was made.** Claude Code wrote the code, Claude chat planned and audited each phase, and Philip ran the work and made the decisions.
