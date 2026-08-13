# Spacecraft Reconstruction Benchmark (Sanitized Summary)

This directory publishes aggregate-only results from a controlled synthetic benchmark of five reconstruction implementations:

- Instant-NGP
- original 3D Gaussian Splatting (3DGS)
- 2D Gaussian Splatting (2DGS)
- Gaussian Opacity Fields (GOF)
- a mask-assisted NVDiffRec variant (`NVDiffRec-RGBA-mask`)

The benchmark used three camera trajectories, four controlled lighting proxies, one training seed, 175 training views, and 25 held-out views per cell. All 60 registered cells reached a terminal outcome: 51 produced validated numerical results and 9 were sealed as scientific training failures. Failed cells remain in the denominator and are never replaced with zero-valued metrics.

## Main findings

- Eight of the nine scientific failures occurred under the penumbra proxy.
- Original 3DGS had the strongest RGB-only appearance metrics for the complete solar, active-light, and glare macros, but it had no native surface output and failed in two penumbra cells.
- 2DGS and GOF provided native surface outputs when training completed, but both were sensitive to primitive collapse; all three penumbra cells failed for each method.
- Instant-NGP completed all 12 cells numerically, but its opacity saturated across almost the full image and every common visual-hull extraction was unbounded. Numerical completion is therefore not treated as geometric validity.
- `NVDiffRec-RGBA-mask` completed all 12 cells and produced the strongest silhouette/native-geometry results, but it used 175 ground-truth training masks. It is a mask-assisted input variant, not a like-for-like RGB-only comparison.
- Across the seven numerically valid penumbra cells, mean full-frame PSNR was 1.2843 dB below an exact all-black prediction. High PSNR on a mostly black image is not sufficient evidence of successful reconstruction.

See [MODEL_EXPERIMENTS_KO.md](MODEL_EXPERIMENTS_KO.md) for the model-by-model Korean report and [REPRODUCIBILITY.md](REPRODUCIBILITY.md) for the frozen protocol.

## Files

- `results/method_summary.csv`: one sanitized row per method
- `results/lighting_macros.csv`: 20 method-by-lighting macro outcomes; unavailable metrics are blank, never zero-filled
- `results/outcomes.csv`: all 60 terminal cell outcomes without paths, hashes, timestamps, logs, or artifact locations
- `results/black_baseline_by_lighting.csv`: exact-black baseline audit aggregated by lighting
- `scripts/validate_public_bundle.py`: fail-closed structural and privacy scan for this public bundle

## Publication boundary

This is a numerical and methodological summary, not a redistributable dataset or model release. The following are intentionally excluded:

- source or held-out images, masks, meshes, and rendered predictions
- Blender scenes and any dataset-derived visualizations
- checkpoints, point clouds, textures, logs, commands, environment snapshots, and hardware fingerprints
- local file paths, usernames, email addresses, hostnames, IP addresses, access tokens, and private repository metadata
- third-party source code or model files

The lighting conditions are controlled proxies rather than calibrated flight optics. The penumbra condition is a global 10% irradiance proxy, active light is a Blender spot-light proxy, and glare is a fixed bloom effect. Results do not establish performance on real orbital imagery.

Read [PRIVACY.md](PRIVACY.md) and [THIRD_PARTY_METHODS.md](THIRD_PARTY_METHODS.md) before reusing the summary.
