# Soil grain size from photos — Kaggle notebook

Notebook: `soil_grain_size_scale_aware.ipynb`

## Run it on Kaggle
1. Create a new notebook in the competition and upload this `.ipynb` (File → Import Notebook).
2. Add the competition data (it is attached automatically for a competition notebook).
3. Accelerator: **CPU is enough** (no GPU, no internet, no extra datasets needed).
4. Run all. Runtime ≈ 10–15 min (feature extraction on the large iPhone photos + leave-one-soil-out validation).
   Set `RUN_CV = False` in the first code cell to skip validation and save ~3–5 min.
5. Submit `submission.csv`.

The notebook also writes two alternatives, so you can compare them on the public leaderboard:
- `submission_no_prior.csv` — Stage A measurements + curve library only (no appearance prior).
- `submission_appearance_knn.csv` — appearance k-NN only (the "classic" approach; it treats the test sands as silts).

The public LB uses only 3 of the 10 test soils; the prize ranking is the **private** LB (other 7). Don't over-tune to public.

## Why this approach
- Training photos were downsampled to ~4.6 px/mm (JPEG q75); iPhone test photos are 13.9–19.5 px/mm.
  At a common mm-scale, clean test sands look like the training silts, so mm-scale models predict ~50 % fines for them.
- **Stage A (scale-conditional measurement):** for each sieve size *d* the photo is resampled so *d* spans 8 px and a
  pixel-scale texture descriptor is regressed to "% passing d". Trained where training photos resolve grains (2–20 mm),
  applied on iPhone photos down to ~0.5 mm. Coarser measurements cap finer ones (big stones look smooth at small scales).
- **Stage B (completion):** unresolvable sizes (silt/clay, cobbles) are filled by matching the measured points to a library of
  training grading curves shifted along log-size, lightly guided by an appearance k-NN prior.

## Validation (leave-one-soil-out on the 24 training soils)
| Model | LOO EMD (mean) |
|---|---|
| Uniform baseline | ≈ 102 |
| Constant median curve | ≈ 97 |
| Appearance k-NN (mm-scale granulometry) | ≈ 31 |
| **This pipeline** | ≈ 34 (median ≈ 20) |

Training CV is dominated by silty soils, which the test set barely contains (visually: Airbus/Kleinkummerfeld = sands,
Audorfring = sandy gravel, Lidl = crushed gravel, Münster = cobbly gravel). On those, the scale-aware pipeline gives far more
plausible curves than the appearance model, which is why it is the main submission.
