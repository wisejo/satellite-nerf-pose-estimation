#!/usr/bin/env python3
"""Build a thin image-set -> 3D map -> PnP loop for the satellite NeRF dataset.

The primary path uses COLMAP:

    RGBA images -> RGB preprocessing -> COLMAP sparse map -> 2D/3D tracks
        -> OpenCV solvePnPRansac -> reprojection/inlier diagnostics

If COLMAP cannot create enough usable tracks, the script falls back to a
transforms.json + alpha-mask visual-hull smoke path.  The fallback still builds
a coarse 3D point cloud from the image set and exercises the PnP layer with
projected landmark observations.
"""

from __future__ import annotations

import argparse
import json
import math
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

import cv2
import numpy as np
from PIL import Image


DEFAULT_OUTPUT = Path("runs/satellite_nerf_pnp_loop")


@dataclass
class Camera:
    camera_id: int
    model: str
    width: int
    height: int
    params: np.ndarray

    def matrix_and_distortion(self) -> Tuple[np.ndarray, np.ndarray]:
        model = self.model.upper()
        p = self.params.astype(np.float64)
        if model == "SIMPLE_PINHOLE":
            f, cx, cy = p[:3]
            k = np.array([[f, 0.0, cx], [0.0, f, cy], [0.0, 0.0, 1.0]], dtype=np.float64)
            return k, np.zeros(4, dtype=np.float64)
        if model == "PINHOLE":
            fx, fy, cx, cy = p[:4]
            k = np.array([[fx, 0.0, cx], [0.0, fy, cy], [0.0, 0.0, 1.0]], dtype=np.float64)
            return k, np.zeros(4, dtype=np.float64)
        if model == "SIMPLE_RADIAL":
            f, cx, cy, k1 = p[:4]
            k = np.array([[f, 0.0, cx], [0.0, f, cy], [0.0, 0.0, 1.0]], dtype=np.float64)
            return k, np.array([k1, 0.0, 0.0, 0.0], dtype=np.float64)
        if model == "RADIAL":
            f, cx, cy, k1, k2 = p[:5]
            k = np.array([[f, 0.0, cx], [0.0, f, cy], [0.0, 0.0, 1.0]], dtype=np.float64)
            return k, np.array([k1, k2, 0.0, 0.0], dtype=np.float64)
        raise ValueError(f"Unsupported COLMAP camera model for PnP: {self.model}")


@dataclass
class ImageTrack:
    image_id: int
    qvec: np.ndarray
    tvec: np.ndarray
    camera_id: int
    name: str
    points2d_xy: np.ndarray
    point3d_ids: np.ndarray


@dataclass
class PnPDiagnostics:
    source: str
    image_name: str
    success: bool
    num_points: int
    num_inliers: int
    mean_reprojection_error_px: Optional[float]
    median_reprojection_error_px: Optional[float]
    rotation_error_deg: Optional[float]
    translation_error: Optional[float]
    output_overlay: str


def run(cmd: Sequence[str], log_path: Path, cwd: Optional[Path] = None) -> None:
    print("+ " + " ".join(str(x) for x in cmd), flush=True)
    with log_path.open("a", encoding="utf-8") as log:
        log.write("\n$ " + " ".join(str(x) for x in cmd) + "\n")
        proc = subprocess.run(
            [str(x) for x in cmd],
            cwd=str(cwd) if cwd else None,
            stdout=log,
            stderr=subprocess.STDOUT,
            text=True,
            check=False,
        )
        if proc.returncode != 0:
            raise RuntimeError(f"Command failed with exit code {proc.returncode}: {' '.join(str(x) for x in cmd)}")


def load_nerf_intrinsics(dataset_root: Path) -> Tuple[int, int, float, float, float, float]:
    transforms_path = dataset_root / "transforms.json"
    if not transforms_path.exists():
        raise FileNotFoundError(f"Missing transforms.json at {transforms_path}")
    data = json.loads(transforms_path.read_text(encoding="utf-8"))
    width = int(data.get("w", 800))
    height = int(data.get("h", width))
    camera_angle_x = float(data["camera_angle_x"])
    fx = 0.5 * width / math.tan(0.5 * camera_angle_x)
    fy = fx
    cx = 0.5 * width
    cy = 0.5 * height
    return width, height, fx, fy, cx, cy


def selected_image_paths(images_dir: Path, max_images: int) -> List[Path]:
    images = sorted([p for p in images_dir.iterdir() if p.suffix.lower() in {".png", ".jpg", ".jpeg"}])
    if not images:
        raise FileNotFoundError(f"No image files found in {images_dir}")
    if max_images <= 0 or max_images >= len(images):
        return images
    indices = np.linspace(0, len(images) - 1, max_images).round().astype(int)
    unique_indices = sorted(set(int(i) for i in indices))
    return [images[i] for i in unique_indices]


def preprocess_images(images_dir: Path, out_dir: Path, max_images: int, alpha_threshold: int) -> List[str]:
    rgb_dir = out_dir / "images_rgb"
    mask_dir = out_dir / "masks"
    rgb_dir.mkdir(parents=True, exist_ok=True)
    mask_dir.mkdir(parents=True, exist_ok=True)

    names: List[str] = []
    for src in selected_image_paths(images_dir, max_images):
        image = Image.open(src).convert("RGBA")
        arr = np.asarray(image)
        alpha = arr[..., 3:4].astype(np.float32) / 255.0
        rgb = arr[..., :3].astype(np.float32)
        composited = (rgb * alpha).clip(0, 255).astype(np.uint8)
        mask = (arr[..., 3] >= alpha_threshold).astype(np.uint8) * 255

        name = src.name
        Image.fromarray(composited).save(rgb_dir / name)
        Image.fromarray(mask).save(mask_dir / name)
        names.append(name)

    list_path = out_dir / "image_list.txt"
    list_path.write_text("\n".join(names) + "\n", encoding="utf-8")
    return names


def run_colmap(images_dir: Path, out_dir: Path, max_images: int, alpha_threshold: int, force: bool) -> Path:
    colmap = shutil.which("colmap")
    if colmap is None:
        raise RuntimeError("COLMAP executable not found on PATH")

    colmap_dir = out_dir / "colmap"
    database_path = colmap_dir / "database.db"
    sparse_dir = colmap_dir / "sparse"
    sparse_model = sparse_dir / "0"
    sparse_txt = colmap_dir / "sparse_txt"
    log_path = out_dir / "colmap.log"
    colmap_dir.mkdir(parents=True, exist_ok=True)

    if force and colmap_dir.exists():
        shutil.rmtree(colmap_dir)
        colmap_dir.mkdir(parents=True, exist_ok=True)
    if sparse_txt.exists() and (sparse_txt / "images.txt").exists():
        return sparse_txt

    names = preprocess_images(images_dir, colmap_dir, max_images=max_images, alpha_threshold=alpha_threshold)
    width, height, fx, fy, cx, cy = load_nerf_intrinsics(images_dir.parent)
    image_list_path = colmap_dir / "image_list.txt"
    image_path = colmap_dir / "images_rgb"

    if database_path.exists():
        database_path.unlink()
    if sparse_dir.exists():
        shutil.rmtree(sparse_dir)
    if sparse_txt.exists():
        shutil.rmtree(sparse_txt)
    sparse_dir.mkdir(parents=True, exist_ok=True)
    sparse_txt.mkdir(parents=True, exist_ok=True)
    log_path.write_text(f"Selected {len(names)} images from {images_dir}\n", encoding="utf-8")

    camera_params = f"{fx:.12f},{fy:.12f},{cx:.12f},{cy:.12f}"
    run(
        [
            colmap,
            "feature_extractor",
            "--database_path",
            database_path,
            "--image_path",
            image_path,
            "--image_list_path",
            image_list_path,
            "--ImageReader.single_camera",
            "1",
            "--ImageReader.camera_model",
            "PINHOLE",
            "--ImageReader.camera_params",
            camera_params,
            "--SiftExtraction.use_gpu",
            "0",
            "--SiftExtraction.max_image_size",
            str(max(width, height)),
            "--SiftExtraction.peak_threshold",
            "0.004",
            "--SiftExtraction.edge_threshold",
            "20",
        ],
        log_path,
    )
    run(
        [
            colmap,
            "exhaustive_matcher",
            "--database_path",
            database_path,
            "--SiftMatching.use_gpu",
            "0",
            "--SiftMatching.guided_matching",
            "1",
        ],
        log_path,
    )
    run(
        [
            colmap,
            "mapper",
            "--database_path",
            database_path,
            "--image_path",
            image_path,
            "--output_path",
            sparse_dir,
            "--Mapper.ba_refine_focal_length",
            "0",
            "--Mapper.ba_refine_principal_point",
            "0",
            "--Mapper.ba_refine_extra_params",
            "0",
            "--Mapper.min_num_matches",
            "8",
            "--Mapper.init_min_num_inliers",
            "20",
            "--Mapper.abs_pose_min_num_inliers",
            "8",
        ],
        log_path,
    )

    if not sparse_model.exists():
        candidates = sorted([p for p in sparse_dir.iterdir() if p.is_dir()])
        if not candidates:
            raise RuntimeError("COLMAP mapper did not create a sparse model")
        sparse_model = candidates[0]

    run(
        [
            colmap,
            "model_converter",
            "--input_path",
            sparse_model,
            "--output_path",
            sparse_txt,
            "--output_type",
            "TXT",
        ],
        log_path,
    )
    return sparse_txt


def parse_cameras(path: Path) -> Dict[int, Camera]:
    cameras: Dict[int, Camera] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        parts = line.split()
        camera_id = int(parts[0])
        model = parts[1]
        width = int(parts[2])
        height = int(parts[3])
        params = np.asarray([float(x) for x in parts[4:]], dtype=np.float64)
        cameras[camera_id] = Camera(camera_id, model, width, height, params)
    return cameras


def parse_images(path: Path) -> Dict[int, ImageTrack]:
    lines = [line.strip() for line in path.read_text(encoding="utf-8").splitlines() if line.strip() and not line.startswith("#")]
    tracks: Dict[int, ImageTrack] = {}
    for i in range(0, len(lines), 2):
        header = lines[i].split()
        image_id = int(header[0])
        qvec = np.asarray([float(x) for x in header[1:5]], dtype=np.float64)
        tvec = np.asarray([float(x) for x in header[5:8]], dtype=np.float64)
        camera_id = int(header[8])
        name = " ".join(header[9:])

        pts = lines[i + 1].split()
        xy: List[Tuple[float, float]] = []
        ids: List[int] = []
        for j in range(0, len(pts), 3):
            xy.append((float(pts[j]), float(pts[j + 1])))
            ids.append(int(pts[j + 2]))
        tracks[image_id] = ImageTrack(
            image_id=image_id,
            qvec=qvec,
            tvec=tvec,
            camera_id=camera_id,
            name=name,
            points2d_xy=np.asarray(xy, dtype=np.float32),
            point3d_ids=np.asarray(ids, dtype=np.int64),
        )
    return tracks


def parse_points3d(path: Path) -> Dict[int, np.ndarray]:
    points: Dict[int, np.ndarray] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        parts = line.split()
        point_id = int(parts[0])
        xyz = np.asarray([float(parts[1]), float(parts[2]), float(parts[3])], dtype=np.float32)
        points[point_id] = xyz
    return points


def qvec_to_rotmat(qvec: np.ndarray) -> np.ndarray:
    qw, qx, qy, qz = qvec.astype(np.float64)
    return np.array(
        [
            [1 - 2 * qy * qy - 2 * qz * qz, 2 * qx * qy - 2 * qz * qw, 2 * qz * qx + 2 * qy * qw],
            [2 * qx * qy + 2 * qz * qw, 1 - 2 * qx * qx - 2 * qz * qz, 2 * qy * qz - 2 * qx * qw],
            [2 * qz * qx - 2 * qy * qw, 2 * qy * qz + 2 * qx * qw, 1 - 2 * qx * qx - 2 * qy * qy],
        ],
        dtype=np.float64,
    )


def rotation_error_deg(r_a: np.ndarray, r_b: np.ndarray) -> float:
    rel = r_a @ r_b.T
    cos_theta = (np.trace(rel) - 1.0) * 0.5
    cos_theta = float(np.clip(cos_theta, -1.0, 1.0))
    return math.degrees(math.acos(cos_theta))


def choose_query_track(
    tracks: Dict[int, ImageTrack],
    points3d: Dict[int, np.ndarray],
    min_correspondences: int,
) -> Tuple[ImageTrack, np.ndarray, np.ndarray]:
    best: Optional[Tuple[int, ImageTrack, np.ndarray, np.ndarray]] = None
    for track in tracks.values():
        valid = track.point3d_ids >= 0
        valid &= np.asarray([int(pid) in points3d for pid in track.point3d_ids], dtype=bool)
        if int(valid.sum()) < min_correspondences:
            continue
        object_points = np.asarray([points3d[int(pid)] for pid in track.point3d_ids[valid]], dtype=np.float32)
        image_points = track.points2d_xy[valid].astype(np.float32)
        count = len(object_points)
        if best is None or count > best[0]:
            best = (count, track, object_points, image_points)
    if best is None:
        raise RuntimeError(f"No registered COLMAP image has >= {min_correspondences} valid 2D-3D correspondences")
    return best[1], best[2], best[3]


def solve_pnp(
    object_points: np.ndarray,
    image_points: np.ndarray,
    camera_matrix: np.ndarray,
    dist_coeffs: np.ndarray,
    reproj_error: float,
    confidence: float,
) -> Tuple[bool, np.ndarray, np.ndarray, np.ndarray]:
    success, rvec, tvec, inliers = cv2.solvePnPRansac(
        object_points.astype(np.float32),
        image_points.astype(np.float32),
        camera_matrix.astype(np.float64),
        dist_coeffs.astype(np.float64),
        iterationsCount=4000,
        reprojectionError=float(reproj_error),
        confidence=float(confidence),
        flags=cv2.SOLVEPNP_EPNP,
    )
    if not success or inliers is None or len(inliers) < 4:
        return False, np.zeros((3, 1), dtype=np.float64), np.zeros((3, 1), dtype=np.float64), np.empty((0,), dtype=np.int32)
    inlier_indices = inliers.reshape(-1).astype(np.int32)
    if len(inlier_indices) >= 6 and hasattr(cv2, "solvePnPRefineLM"):
        rvec, tvec = cv2.solvePnPRefineLM(
            object_points[inlier_indices].astype(np.float32),
            image_points[inlier_indices].astype(np.float32),
            camera_matrix.astype(np.float64),
            dist_coeffs.astype(np.float64),
            rvec,
            tvec,
        )
    return True, rvec, tvec, inlier_indices


def reprojection_errors(
    object_points: np.ndarray,
    image_points: np.ndarray,
    rvec: np.ndarray,
    tvec: np.ndarray,
    camera_matrix: np.ndarray,
    dist_coeffs: np.ndarray,
) -> np.ndarray:
    projected, _ = cv2.projectPoints(object_points.astype(np.float32), rvec, tvec, camera_matrix, dist_coeffs)
    projected = projected.reshape(-1, 2)
    return np.linalg.norm(projected - image_points.reshape(-1, 2), axis=1)


def write_ply(path: Path, points: np.ndarray, colors: Optional[np.ndarray] = None) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if colors is None:
        colors = np.full((len(points), 3), 220, dtype=np.uint8)
    with path.open("w", encoding="utf-8") as f:
        f.write("ply\n")
        f.write("format ascii 1.0\n")
        f.write(f"element vertex {len(points)}\n")
        f.write("property float x\nproperty float y\nproperty float z\n")
        f.write("property uchar red\nproperty uchar green\nproperty uchar blue\n")
        f.write("end_header\n")
        for p, c in zip(points, colors):
            f.write(f"{p[0]:.8f} {p[1]:.8f} {p[2]:.8f} {int(c[0])} {int(c[1])} {int(c[2])}\n")


def draw_pnp_overlay(
    image_path: Path,
    output_path: Path,
    object_points: np.ndarray,
    image_points: np.ndarray,
    rvec: np.ndarray,
    tvec: np.ndarray,
    camera_matrix: np.ndarray,
    dist_coeffs: np.ndarray,
    inlier_indices: np.ndarray,
    title: str,
) -> None:
    rgba = Image.open(image_path).convert("RGBA")
    white = Image.new("RGBA", rgba.size, (8, 10, 14, 255))
    image = Image.alpha_composite(white, rgba).convert("RGB")
    canvas = np.asarray(image).copy()

    projected, _ = cv2.projectPoints(object_points.astype(np.float32), rvec, tvec, camera_matrix, dist_coeffs)
    projected = projected.reshape(-1, 2)
    inlier_set = set(int(i) for i in inlier_indices)

    for idx, (uv, pr) in enumerate(zip(image_points, projected)):
        color = (80, 230, 120) if idx in inlier_set else (80, 120, 255)
        cv2.circle(canvas, tuple(np.round(uv).astype(int)), 3, color, -1, lineType=cv2.LINE_AA)
        cv2.circle(canvas, tuple(np.round(pr).astype(int)), 2, (255, 80, 80), -1, lineType=cv2.LINE_AA)

    centroid = object_points.mean(axis=0).astype(np.float32)
    scale = float(np.linalg.norm(np.percentile(object_points, 95, axis=0) - np.percentile(object_points, 5, axis=0)))
    axis_len = max(scale * 0.15, 0.05)
    axes = np.asarray(
        [
            centroid,
            centroid + np.array([axis_len, 0.0, 0.0], dtype=np.float32),
            centroid + np.array([0.0, axis_len, 0.0], dtype=np.float32),
            centroid + np.array([0.0, 0.0, axis_len], dtype=np.float32),
        ],
        dtype=np.float32,
    )
    axes_2d, _ = cv2.projectPoints(axes, rvec, tvec, camera_matrix, dist_coeffs)
    axes_2d = axes_2d.reshape(-1, 2).round().astype(int)
    origin = tuple(axes_2d[0])
    cv2.line(canvas, origin, tuple(axes_2d[1]), (255, 60, 60), 3, lineType=cv2.LINE_AA)
    cv2.line(canvas, origin, tuple(axes_2d[2]), (60, 255, 60), 3, lineType=cv2.LINE_AA)
    cv2.line(canvas, origin, tuple(axes_2d[3]), (60, 140, 255), 3, lineType=cv2.LINE_AA)
    cv2.putText(canvas, title, (20, 34), cv2.FONT_HERSHEY_SIMPLEX, 0.78, (245, 245, 245), 2, cv2.LINE_AA)
    cv2.putText(canvas, "green/blue: observed 2D, red: PnP reprojection", (20, 66), cv2.FONT_HERSHEY_SIMPLEX, 0.56, (235, 235, 235), 1, cv2.LINE_AA)

    output_path.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(canvas).save(output_path)


def colmap_pnp_loop(sparse_txt: Path, images_rgb_dir: Path, out_dir: Path, min_correspondences: int) -> PnPDiagnostics:
    cameras = parse_cameras(sparse_txt / "cameras.txt")
    tracks = parse_images(sparse_txt / "images.txt")
    points3d = parse_points3d(sparse_txt / "points3D.txt")
    if not cameras or not tracks or not points3d:
        raise RuntimeError("COLMAP sparse text model is empty")

    query, object_points, image_points = choose_query_track(tracks, points3d, min_correspondences)
    camera = cameras[query.camera_id]
    k, dist = camera.matrix_and_distortion()
    success, rvec, tvec, inliers = solve_pnp(object_points, image_points, k, dist, reproj_error=4.0, confidence=0.999)
    if not success:
        raise RuntimeError(f"solvePnPRansac failed for COLMAP query image {query.name}")

    errors = reprojection_errors(object_points[inliers], image_points[inliers], rvec, tvec, k, dist)
    r_est, _ = cv2.Rodrigues(rvec)
    r_ref = qvec_to_rotmat(query.qvec)
    rot_err = rotation_error_deg(r_est, r_ref)
    trans_err = float(np.linalg.norm(tvec.reshape(3) - query.tvec.reshape(3)))

    all_points = np.asarray(list(points3d.values()), dtype=np.float32)
    write_ply(out_dir / "colmap_sparse_points.ply", all_points)
    np.savez_compressed(
        out_dir / "colmap_satellite_map.npz",
        points3d=all_points,
        query_object_points=object_points,
        query_image_points=image_points,
        query_inliers=inliers,
        camera_matrix=k,
        dist_coeffs=dist,
        rvec=rvec,
        tvec=tvec,
    )

    overlay = out_dir / "colmap_pnp_query_overlay.png"
    draw_pnp_overlay(
        images_rgb_dir / query.name,
        overlay,
        object_points,
        image_points,
        rvec,
        tvec,
        k,
        dist,
        inliers,
        title=f"COLMAP map -> PnP: {query.name}",
    )

    return PnPDiagnostics(
        source="colmap_tracks",
        image_name=query.name,
        success=True,
        num_points=int(len(object_points)),
        num_inliers=int(len(inliers)),
        mean_reprojection_error_px=float(np.mean(errors)),
        median_reprojection_error_px=float(np.median(errors)),
        rotation_error_deg=rot_err,
        translation_error=trans_err,
        output_overlay=overlay.name,
    )


def load_transforms(dataset_root: Path) -> Dict:
    return json.loads((dataset_root / "transforms.json").read_text(encoding="utf-8"))


def nerf_c2w_to_cv_w2c(c2w: np.ndarray) -> Tuple[np.ndarray, np.ndarray]:
    convert = np.diag([1.0, -1.0, -1.0, 1.0])
    c2w_cv = c2w.astype(np.float64) @ convert
    w2c = np.linalg.inv(c2w_cv)
    return w2c[:3, :3].copy(), w2c[:3, 3].copy()


def project_points_cv(points: np.ndarray, r: np.ndarray, t: np.ndarray, k: np.ndarray) -> Tuple[np.ndarray, np.ndarray]:
    cam = (r @ points.T).T + t.reshape(1, 3)
    z = cam[:, 2]
    uv = np.empty((len(points), 2), dtype=np.float32)
    uv[:, 0] = (k[0, 0] * cam[:, 0] / z) + k[0, 2]
    uv[:, 1] = (k[1, 1] * cam[:, 1] / z) + k[1, 2]
    return uv, z


def visual_hull_points(
    images_dir: Path,
    transforms: Dict,
    grid_resolution: int,
    max_frames: int,
    alpha_threshold: int,
) -> Tuple[np.ndarray, np.ndarray]:
    width = int(transforms.get("w", 800))
    height = int(transforms.get("h", 800))
    fx = 0.5 * width / math.tan(0.5 * float(transforms["camera_angle_x"]))
    k = np.array([[fx, 0.0, width * 0.5], [0.0, fx, height * 0.5], [0.0, 0.0, 1.0]], dtype=np.float64)

    frames = transforms["frames"]
    if max_frames > 0 and max_frames < len(frames):
        indices = np.linspace(0, len(frames) - 1, max_frames).round().astype(int)
        frames = [frames[int(i)] for i in sorted(set(indices))]

    # The cameras orbit an object near the origin.  A conservative cube keeps
    # this fast while still covering the satellite volume in this dataset.
    bounds = float(transforms.get("aabb_scale", 4)) * 0.35
    coords = np.linspace(-bounds, bounds, grid_resolution, dtype=np.float32)
    grid = np.stack(np.meshgrid(coords, coords, coords, indexing="xy"), axis=-1).reshape(-1, 3)
    keep = np.ones(len(grid), dtype=bool)

    for frame in frames:
        rel = frame["file_path"].replace("./", "")
        image_path = images_dir.parent / rel
        if not image_path.exists():
            image_path = images_dir / Path(rel).name
        alpha = np.asarray(Image.open(image_path).convert("RGBA"))[..., 3]
        c2w = np.asarray(frame["transform_matrix"], dtype=np.float64)
        r, t = nerf_c2w_to_cv_w2c(c2w)
        uv, z = project_points_cv(grid, r, t, k)
        u = np.rint(uv[:, 0]).astype(np.int32)
        v = np.rint(uv[:, 1]).astype(np.int32)
        inside = (z > 1.0e-6) & (u >= 0) & (u < width) & (v >= 0) & (v < height)
        fg = np.zeros(len(grid), dtype=bool)
        valid_indices = np.where(inside)[0]
        fg[valid_indices] = alpha[v[valid_indices], u[valid_indices]] >= alpha_threshold
        keep &= fg
        if keep.sum() < 16:
            break

    if keep.sum() < 16:
        # Relaxed fallback: count support instead of strict intersection.
        score = np.zeros(len(grid), dtype=np.int16)
        for frame in frames:
            rel = frame["file_path"].replace("./", "")
            image_path = images_dir.parent / rel
            if not image_path.exists():
                image_path = images_dir / Path(rel).name
            alpha = np.asarray(Image.open(image_path).convert("RGBA"))[..., 3]
            c2w = np.asarray(frame["transform_matrix"], dtype=np.float64)
            r, t = nerf_c2w_to_cv_w2c(c2w)
            uv, z = project_points_cv(grid, r, t, k)
            u = np.rint(uv[:, 0]).astype(np.int32)
            v = np.rint(uv[:, 1]).astype(np.int32)
            inside = (z > 1.0e-6) & (u >= 0) & (u < width) & (v >= 0) & (v < height)
            valid_indices = np.where(inside)[0]
            hit = alpha[v[valid_indices], u[valid_indices]] >= alpha_threshold
            score[valid_indices[hit]] += 1
        threshold = max(2, int(0.80 * len(frames)))
        keep = score >= threshold

    points = grid[keep]
    if len(points) < 8:
        raise RuntimeError("Visual hull fallback could not recover enough 3D points")
    return points.astype(np.float32), k


def pca_landmarks(points: np.ndarray, num_per_axis_combo: int = 1) -> np.ndarray:
    centroid = points.mean(axis=0)
    centered = points - centroid
    _, _, vh = np.linalg.svd(centered, full_matrices=False)
    axes = vh.astype(np.float32)
    landmarks: List[np.ndarray] = []
    for sx in (-1.0, 1.0):
        for sy in (-1.0, 1.0):
            for sz in (-1.0, 1.0):
                direction = sx * axes[0] + sy * axes[1] + sz * axes[2]
                scores = centered @ direction
                order = np.argsort(scores)[-num_per_axis_combo:]
                landmarks.extend(points[order])
    unique = np.unique(np.round(np.asarray(landmarks), 5), axis=0).astype(np.float32)
    if len(unique) < 6:
        mins = points.min(axis=0)
        maxs = points.max(axis=0)
        corners = np.asarray(
            [[x, y, z] for x in (mins[0], maxs[0]) for y in (mins[1], maxs[1]) for z in (mins[2], maxs[2])],
            dtype=np.float32,
        )
        unique = corners
    return unique.astype(np.float32)


def fallback_visual_hull_pnp(
    images_dir: Path,
    out_dir: Path,
    grid_resolution: int,
    max_frames: int,
    alpha_threshold: int,
) -> PnPDiagnostics:
    transforms = load_transforms(images_dir.parent)
    hull_points, k = visual_hull_points(images_dir, transforms, grid_resolution, max_frames, alpha_threshold)
    landmarks = pca_landmarks(hull_points)

    query_frame = transforms["frames"][len(transforms["frames"]) // 3]
    query_name = Path(query_frame["file_path"]).name
    r_ref, t_ref = nerf_c2w_to_cv_w2c(np.asarray(query_frame["transform_matrix"], dtype=np.float64))
    image_points, z = project_points_cv(landmarks, r_ref, t_ref, k)
    valid = (z > 1.0e-6) & (image_points[:, 0] >= 0) & (image_points[:, 0] < transforms["w"]) & (image_points[:, 1] >= 0) & (image_points[:, 1] < transforms["h"])
    object_points = landmarks[valid]
    image_points = image_points[valid]
    if len(object_points) < 6:
        object_points = landmarks
        image_points, _ = project_points_cv(landmarks, r_ref, t_ref, k)

    success, rvec, tvec, inliers = solve_pnp(
        object_points,
        image_points.astype(np.float32),
        k,
        np.zeros(4, dtype=np.float64),
        reproj_error=2.0,
        confidence=0.999,
    )
    if not success:
        raise RuntimeError("Fallback visual-hull PnP failed")

    errors = reprojection_errors(object_points[inliers], image_points[inliers], rvec, tvec, k, np.zeros(4, dtype=np.float64))
    r_est, _ = cv2.Rodrigues(rvec)
    rot_err = rotation_error_deg(r_est, r_ref)
    trans_err = float(np.linalg.norm(tvec.reshape(3) - t_ref.reshape(3)))

    write_ply(out_dir / "visual_hull_points.ply", hull_points)
    np.savez_compressed(
        out_dir / "visual_hull_satellite_map.npz",
        points3d=hull_points,
        landmarks3d=landmarks,
        query_object_points=object_points,
        query_image_points=image_points,
        query_inliers=inliers,
        camera_matrix=k,
        rvec=rvec,
        tvec=tvec,
    )

    overlay = out_dir / "visual_hull_pnp_query_overlay.png"
    draw_pnp_overlay(
        images_dir / query_name,
        overlay,
        object_points,
        image_points,
        rvec,
        tvec,
        k,
        np.zeros(4, dtype=np.float64),
        inliers,
        title=f"Visual hull map -> PnP: {query_name}",
    )

    return PnPDiagnostics(
        source="visual_hull_oracle_observations",
        image_name=query_name,
        success=True,
        num_points=int(len(object_points)),
        num_inliers=int(len(inliers)),
        mean_reprojection_error_px=float(np.mean(errors)),
        median_reprojection_error_px=float(np.median(errors)),
        rotation_error_deg=rot_err,
        translation_error=trans_err,
        output_overlay=overlay.name,
    )


def save_diagnostics(out_dir: Path, diagnostics: PnPDiagnostics, extra: Dict[str, object]) -> None:
    payload = {
        "source": diagnostics.source,
        "image_name": diagnostics.image_name,
        "success": diagnostics.success,
        "num_points": diagnostics.num_points,
        "num_inliers": diagnostics.num_inliers,
        "mean_reprojection_error_px": diagnostics.mean_reprojection_error_px,
        "median_reprojection_error_px": diagnostics.median_reprojection_error_px,
        "rotation_error_deg": diagnostics.rotation_error_deg,
        "translation_error": diagnostics.translation_error,
        "output_overlay": diagnostics.output_overlay,
        **extra,
    }
    (out_dir / "pnp_result.json").write_text(json.dumps(payload, indent=2), encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--images-dir",
        type=Path,
        required=True,
        help="Path to the locally obtained dataset image directory (the dataset is not bundled).",
    )
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--max-images", type=int, default=90, help="Number of images to use for COLMAP. Use <=0 for all.")
    parser.add_argument("--min-correspondences", type=int, default=30)
    parser.add_argument("--alpha-threshold", type=int, default=24)
    parser.add_argument("--force-colmap", action="store_true")
    parser.add_argument("--skip-colmap", action="store_true")
    parser.add_argument("--fallback-grid-resolution", type=int, default=72)
    parser.add_argument("--fallback-max-frames", type=int, default=72)
    args = parser.parse_args()

    images_dir = args.images_dir.expanduser().resolve()
    out_dir = args.output_dir.resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    print(f"Images: {images_dir}", flush=True)
    print(f"Output: {out_dir}", flush=True)

    diagnostics: Optional[PnPDiagnostics] = None
    colmap_error: Optional[str] = None
    if not args.skip_colmap:
        try:
            sparse_txt = run_colmap(
                images_dir,
                out_dir,
                max_images=args.max_images,
                alpha_threshold=args.alpha_threshold,
                force=args.force_colmap,
            )
            diagnostics = colmap_pnp_loop(
                sparse_txt=sparse_txt,
                images_rgb_dir=out_dir / "colmap" / "images_rgb",
                out_dir=out_dir,
                min_correspondences=args.min_correspondences,
            )
        except Exception as exc:
            colmap_error = repr(exc)
            print(f"COLMAP path failed; continuing with visual-hull fallback. Reason: {colmap_error}", flush=True)

    fallback_used = False
    if diagnostics is None:
        fallback_used = True
        diagnostics = fallback_visual_hull_pnp(
            images_dir=images_dir,
            out_dir=out_dir,
            grid_resolution=args.fallback_grid_resolution,
            max_frames=args.fallback_max_frames,
            alpha_threshold=args.alpha_threshold,
        )

    save_diagnostics(
        out_dir,
        diagnostics,
        extra={
            "images_dir_name": images_dir.name,
            "fallback_used": fallback_used,
            "colmap_error": colmap_error,
        },
    )

    print("\n=== PnP loop result ===", flush=True)
    print(f"source: {diagnostics.source}", flush=True)
    print(f"query image: {diagnostics.image_name}", flush=True)
    print(f"inliers: {diagnostics.num_inliers}/{diagnostics.num_points}", flush=True)
    print(f"mean reprojection error: {diagnostics.mean_reprojection_error_px:.4f} px", flush=True)
    print(f"median reprojection error: {diagnostics.median_reprojection_error_px:.4f} px", flush=True)
    if diagnostics.rotation_error_deg is not None:
        print(f"rotation error vs reference: {diagnostics.rotation_error_deg:.6f} deg", flush=True)
    if diagnostics.translation_error is not None:
        print(f"translation error vs reference: {diagnostics.translation_error:.6e}", flush=True)
    print(f"overlay: {diagnostics.output_overlay}", flush=True)
    print(f"result json: {out_dir / 'pnp_result.json'}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
