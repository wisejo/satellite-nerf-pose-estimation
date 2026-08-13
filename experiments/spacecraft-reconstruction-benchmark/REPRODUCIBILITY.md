# Reproducibility Contract

## Frozen implementations

| Method | Upstream commit | Nominal budget | Published profile note |
|---|---|---:|---|
| Instant-NGP | `e7631da9fca9d0f3467f826fccd7a5849b3f6309` | 35,000 steps | replicate 0; upstream internal RNG 1337 |
| original 3DGS | `b2ada78a779ba0455dfdc2b718bdf1726b05a1b6` | 30,000 iterations | common fixed 100k-point random initialization |
| 2DGS | `4a03331e8bea565c1bf24addb9c8b89cf8f9a3be` | 30,000 iterations | `depth_ratio=0`, `lambda_dist=0`, `lambda_normal=0` |
| GOF | `5245b20e5d11acd6d1ff5af4b890dc2bedd99693` | 30,000 iterations | official opacity-field extraction path |
| NVDiffRec-RGBA-mask | `a3e73909a01887c8a135235ff860dd23a045cc1b` | 5,000 + 5,000 updates | mask-assisted native-RGBA training; DMTet grid 128 |

The commits identify public upstream source states. No upstream code, submodule, compiled extension, or third-party model is copied into this repository.

## Common evaluation contract

- three trajectories: `case1`, `case2`, `case4`
- four lighting proxies: `solar_nominal`, `penumbra_shadow`, `active_light`, `strong_glare`
- one training replicate (`seed=0`)
- 175 training views and 25 held-out views per cell
- 800×800 resolution and black-composited sensor RGB
- identical camera/frame split across methods for a given dataset
- held-out RGB and masks excluded from training
- exception: NVDiffRec-RGBA-mask receives the 175 training masks as native RGBA alpha supervision; held-out masks remain evaluation-only

## Aggregation

The atomic unit is `method × trajectory × lighting × seed`. A lighting macro is emitted only when all three trajectories for that method and lighting have numerical results. The per-trajectory 25-frame mean is calculated first; the three trajectory means are then equally weighted. Partial macros are not published.

The public `lighting_macros.csv` has 20 rows. Metrics are present for 16 complete macros and left blank for 4 macros containing a scientific failure. Blank fields mean unavailable; they are not numerical zeros.

## Metrics and failure handling

- appearance: full, foreground, and fixed-crop PSNR; SSIM; LPIPS
- foreground: renderer-derived alpha occupancy, IoU, precision, recall, F1
- geometry: method-native surface metrics when defined
- proxy geometry: a separately labeled silhouette visual hull
- validity guardrail: exact all-black PSNR margin
- terminal outcome: numerical completion or a sealed scientific failure

Original 3DGS has no native surface extractor in the frozen upstream profile and is marked `not_applicable`, not zero. Visual-hull clipping produces `invalid_unbounded` and no metric row. Scientific failures remain in the 60-cell denominator and do not leak partial predictions into numerical tables.

## What is not reproducible from this public bundle

This summary cannot recreate the dataset or rerun training by itself. Images, masks, meshes, scene files, checkpoints, model outputs, initialization point clouds, and internal run records are withheld because redistribution rights are not established and because they may contain local provenance. Obtain each method from the upstream repository and use a separately licensed dataset.

Run the public structural/privacy validator with:

```bash
python experiments/spacecraft-reconstruction-benchmark/scripts/validate_public_bundle.py
```
