# Satellite NeRF Pose Estimation MVP

Satellite multi-view images are converted into a COLMAP sparse map, 2D-3D tracks, and an OpenCV PnP/RANSAC pose estimate. This repository publishes the reproducible geometry pipeline and a sanitized numerical result from the MVP experiment.

## Additional experiments

- [Spacecraft reconstruction benchmark](experiments/spacecraft-reconstruction-benchmark/README.md): sanitized aggregate results for Instant-NGP, original 3DGS, 2DGS, Gaussian Opacity Fields, and a mask-assisted NVDiffRec variant under four controlled lighting proxies. Raw data, rendered images, model files, local paths, logs, and environment fingerprints are intentionally excluded.

## Published scope

Included:

- `satellite_nerf_pnp_loop.py`: RGBA preprocessing, COLMAP reconstruction, track extraction, PnP/RANSAC, reprojection diagnostics, and a visual-hull fallback
- `satellite_nerf_pose_pipeline_report.md`: experiment design, results, limitations, and next steps (Korean)
- `results/pnp_result.json`: numerical summary with local paths removed

Not included:

- SPEED or Satellite NeRF source images and annotations
- instant-ngp snapshots or third-party model files
- contact sheets, query overlays, point clouds, NPZ maps, COLMAP databases/logs, and other dataset-derived artifacts
- presentation exports, archives, caches, and local environment files

These exclusions are intentional because the local Satellite NeRF dataset has no dataset-specific redistribution notice, and the unrelated SPEED dataset in the working directory is distributed under CC BY-NC-SA 3.0. Obtain every dataset separately from its official source and comply with its terms.

## Requirements

- Python 3.10+
- COLMAP available on `PATH`
- Python packages from `requirements.txt`

## Run

```bash
python -m pip install -r requirements.txt
python satellite_nerf_pnp_loop.py \
  --images-dir /path/to/your/dataset/images \
  --output-dir runs/satellite_nerf_pnp_loop \
  --max-images 90 \
  --min-correspondences 30
```

The image directory must have a sibling `transforms.json` in its parent directory. Generated files remain ignored by Git.

## Reported MVP result

For one registered query image, 146 of 147 correspondences were RANSAC inliers. Mean and median reprojection errors were 0.9650 px and 0.7986 px. This validates the geometry loop only: the query was part of the COLMAP reconstruction and its 2D-3D observations came from COLMAP tracks, so this is not an unseen-image or learned-model benchmark.

## License and third-party material

No license is granted for this repository's original code or documentation unless the copyright holder adds one explicitly. Third-party datasets, software, and dependencies are not relicensed here; see `THIRD_PARTY_NOTICES.md`. This repository is a technical artifact, not legal advice.
