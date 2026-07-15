# Satellite NeRF Dataset 기반 Pose Prediction Pipeline 결과 보고서

작성 기준:

- 데이터셋: `<dataset-root>/images` (저장소에 포함하지 않음)
- 실행 스크립트: `satellite_nerf_pnp_loop.py`
- 결과 디렉터리: `runs/satellite_nerf_pnp_loop`
- 목적: 이미지 셋 기반 3D reconstruction 결과를 이용해 2D-3D correspondence를 만들고, PnP/RANSAC으로 query image의 pose를 추정하는 end-to-end MVP 검증

> 공개 범위 안내: 데이터셋의 재배포 권한을 이 저장소에서 확인할 수 없어 원본 이미지, 모델 snapshot, 원본 픽셀이 포함된 시각화, point cloud 및 COLMAP 중간 산출물은 공개 대상에서 제외했다. 이 문서에는 방법과 수치 결과만 포함한다.

---

## 1. 실험 목표

이번 실험의 목표는 발표에서 제안한 포즈 추정 파이프라인을 실제 데이터셋에 대해 최소 기능 형태로 검증하는 것이다.

검증하고자 한 전체 흐름은 다음과 같다.

```text
Reference Image Set
  -> Image Preprocessing
  -> COLMAP Sparse 3D Reconstruction
  -> 3D Point Map + 2D-3D Tracks
  -> Query Image 2D-3D Correspondence
  -> OpenCV solvePnPRansac
  -> Pose + Reprojection Error
```

핵심은 학습 모델의 성능을 평가하는 것이 아니라, **3D reconstruction 산출물에서 PnP pose estimation까지 이어지는 얇은 end-to-end 루프가 실제로 동작하는지** 확인하는 것이다.

---

## 2. 사용 데이터

사용한 입력 데이터는 instant-ngp 형식의 satellite NeRF dataset이다.

```text
<dataset-root>/
  images/
    r_0000.png
    r_0001.png
    ...
  transforms.json
  model_snapshot.msgpack
```

데이터 특성:

- 총 이미지 수: 174장
- 이미지 크기: 800 x 800
- 이미지 포맷: RGBA
- alpha channel이 위성 foreground mask 역할을 함
- `transforms.json`에 camera field of view와 reference camera pose가 포함됨

이번 COLMAP reconstruction에는 전체 174장 중 균일하게 샘플링한 90장을 사용했다.

---

## 3. 구현한 파이프라인

구현 파일:

```text
satellite_nerf_pnp_loop.py
```

실행 명령:

```bash
python satellite_nerf_pnp_loop.py \
  --images-dir <dataset-root>/images \
  --output-dir runs/satellite_nerf_pnp_loop \
  --max-images 90 \
  --min-correspondences 30
```

구현 단계:

1. RGBA 이미지에서 alpha channel을 이용해 RGB foreground image 생성
2. `transforms.json`의 camera angle로 intrinsic matrix 계산
3. COLMAP feature extraction 및 exhaustive matching 수행
4. COLMAP mapper로 sparse 3D point cloud 생성
5. sparse model을 text format으로 변환
6. COLMAP의 2D observation과 3D point track을 읽어 2D-3D correspondence 구성
7. query image `r_0154.png`에 대해 `cv2.solvePnPRansac` 실행
8. PnP pose로 3D point를 다시 투영하여 reprojection error 계산
9. 관측점, 재투영점, pose axis를 overlay image로 저장

---

## 4. 주요 산출물

아래 `runs/` 경로는 로컬 실험 기록이다. 공개 저장소에는 개인 경로를 제거한 `results/pnp_result.json`만 포함하며, 이미지·point cloud·NPZ·로그는 라이선스 및 정보 노출 위험을 줄이기 위해 제외한다.

| 산출물 | 파일 경로 | 설명 |
|---|---|---|
| PnP 결과 JSON | `results/pnp_result.json` | 공개용으로 정리한 수치 결과 요약 |
| PnP overlay | `runs/satellite_nerf_pnp_loop/colmap_pnp_query_overlay.png` | 관측 2D point와 PnP 재투영점 비교 |
| Sparse point cloud | `runs/satellite_nerf_pnp_loop/colmap_sparse_points.ply` | COLMAP으로 생성한 3D point map |
| Map/PnP 데이터 | `runs/satellite_nerf_pnp_loop/colmap_satellite_map.npz` | 3D point, 2D point, camera matrix, PnP 결과 저장 |
| COLMAP log | `runs/satellite_nerf_pnp_loop/colmap.log` | COLMAP 실행 로그 |

발표용 추가 시각화:

| 그림 | 파일 경로 | 용도 |
|---|---|---|
| 입력 이미지 contact sheet | `runs/satellite_nerf_pnp_loop/report_figures/input_reference_contact_sheet.png` | reference image set 예시 |
| Sparse point cloud views | `runs/satellite_nerf_pnp_loop/report_figures/colmap_sparse_pointcloud_views.png` | 3D reconstruction 결과 설명 |
| Metric card | `runs/satellite_nerf_pnp_loop/report_figures/pnp_result_metric_card.png` | 최종 수치 요약 |

---

## 5. 정량 결과

COLMAP reconstruction 결과:

| 항목 | 결과 |
|---|---:|
| 입력 이미지 수 | 90 |
| COLMAP 등록 이미지 수 | 28 |
| 생성된 sparse 3D point 수 | 508 |
| camera model 수 | 1 |

PnP/RANSAC 결과:

| 항목 | 결과 |
|---|---:|
| Query image | `r_0154.png` |
| 2D-3D correspondence 수 | 147 |
| RANSAC inlier 수 | 146 |
| Inlier ratio | 99.32% |
| Mean reprojection error | 0.9650 px |
| Median reprojection error | 0.7986 px |
| Rotation difference vs COLMAP pose | 0.007565 deg |
| Translation difference vs COLMAP pose | 4.815e-04 |
| Fallback 사용 여부 | False |

해석:

- COLMAP이 모든 이미지를 등록하지는 못했지만, 28장의 이미지와 508개의 3D point로 sparse map을 생성했다.
- query image에서는 147개의 2D-3D correspondence 중 146개가 RANSAC inlier로 선택되었다.
- 평균 reprojection error가 약 1 px 이하이므로, 해당 query image에 대해서는 3D map과 2D observation의 정합이 매우 안정적으로 수행되었다.
- 이번 결과는 실제 학습 모델의 일반화 성능이 아니라, **COLMAP track 기반 2D-3D correspondence가 주어진 조건에서 PnP geometry layer가 정상 동작함을 보여주는 MVP 결과**이다.

---

## 6. 시각화 결과 해석

### 6.1 Reference Image Set

추천 그림:

```text
runs/satellite_nerf_pnp_loop/report_figures/input_reference_contact_sheet.png
```

보여줄 메시지:

- 다양한 view에서 위성을 관측한 reference image set을 사용했다.
- alpha channel을 이용해 foreground 위성 영역을 안정적으로 분리할 수 있다.
- 이 이미지 셋이 3D reconstruction의 입력이 된다.

슬라이드 캡션 예시:

> Satellite NeRF dataset의 multi-view reference images. Alpha channel을 이용해 foreground 중심으로 전처리한 뒤 COLMAP reconstruction에 사용했다.

### 6.2 Sparse 3D Reconstruction

추천 그림:

```text
runs/satellite_nerf_pnp_loop/report_figures/colmap_sparse_pointcloud_views.png
```

보여줄 메시지:

- COLMAP이 이미지 간 feature matching을 통해 sparse 3D point cloud를 생성했다.
- sparse point만으로도 태양전지판과 본체 주변의 3D feature track을 확보할 수 있었다.
- 이 3D point들이 이후 PnP의 `X_i`에 해당한다.

슬라이드 캡션 예시:

> COLMAP sparse reconstruction result. 90장의 입력 이미지 중 28장이 등록되었고, 508개의 sparse 3D point가 생성되었다.

### 6.3 PnP Overlay

추천 그림:

```text
runs/satellite_nerf_pnp_loop/colmap_pnp_query_overlay.png
```

보여줄 메시지:

- 초록/파랑 점: COLMAP track에서 얻은 관측 2D point
- 빨간 점: PnP로 추정한 pose에서 3D point를 다시 투영한 위치
- 두 점이 거의 겹치면 pose와 2D-3D correspondence가 기하학적으로 일관됨을 의미한다.
- RGB axis는 추정 pose의 orientation을 직관적으로 보여준다.

슬라이드 캡션 예시:

> Query image `r_0154.png`에 대한 PnP 결과. 147개 correspondence 중 146개가 RANSAC inlier였으며, 평균 reprojection error는 0.965 px이다.

### 6.4 Metric Summary

추천 그림:

```text
runs/satellite_nerf_pnp_loop/report_figures/pnp_result_metric_card.png
```

보여줄 메시지:

- end-to-end MVP가 성공적으로 수행되었음을 한 장에 요약한다.
- 발표에서 수치 설명을 길게 하지 않고, 핵심 결과를 빠르게 전달할 수 있다.

슬라이드 캡션 예시:

> End-to-end pose pipeline MVP result. Sparse reconstruction에서 생성된 2D-3D track을 이용해 PnP/RANSAC pose estimation까지 완료했다.

---

## 7. 발표 슬라이드 구성 제안

### Slide A. 실험 목표

제목:

**Satellite NeRF Dataset 기반 Pose Pipeline MVP 검증**

넣을 내용:

```text
Image Set -> COLMAP 3D Map -> 2D-3D Track -> PnP/RANSAC -> Pose
```

핵심 문장:

> 목표는 학습 모델의 최종 성능 평가가 아니라, 3D reconstruction 산출물이 PnP pose estimation까지 이어질 수 있는지 검증하는 것이다.

추천 그림:

- 간단한 pipeline diagram

### Slide B. 데이터셋 및 전처리

넣을 내용:

- Satellite NeRF dataset
- 174 RGBA images
- 800 x 800 resolution
- alpha channel 기반 foreground extraction
- COLMAP 입력은 90장 샘플링

추천 그림:

- `input_reference_contact_sheet.png`

### Slide C. 3D Reconstruction 결과

넣을 내용:

- COLMAP feature extraction/matching
- 등록 이미지 28장
- sparse 3D point 508개
- single camera intrinsic 사용

추천 그림:

- `colmap_sparse_pointcloud_views.png`

### Slide D. PnP/RANSAC Pose Estimation

넣을 내용:

```text
x_i ~ K [R | t] X_i
```

- `X_i`: COLMAP sparse 3D point
- `x_i`: query image의 COLMAP 2D observation
- solver: `cv2.solvePnPRansac`

추천 그림:

- `colmap_pnp_query_overlay.png`

### Slide E. 정량 결과

넣을 표:

| 항목 | 결과 |
|---|---:|
| Query image | `r_0154.png` |
| Correspondences | 147 |
| RANSAC inliers | 146 |
| Mean reprojection error | 0.9650 px |
| Median reprojection error | 0.7986 px |
| Rotation diff vs COLMAP | 0.007565 deg |

추천 그림:

- `pnp_result_metric_card.png`

### Slide F. 의미와 한계

의미:

- 3D reconstruction 결과를 이용한 PnP pose estimation 루프가 실제 데이터셋에서 동작함
- geometry layer의 end-to-end 검증 완료
- 후속 단계에서 학습 기반 2D observation model을 붙일 수 있는 기반 확보

한계:

- 현재 2D-3D correspondence는 학습 모델이 아니라 COLMAP track에서 가져옴
- query image가 COLMAP 등록 이미지 중 하나이므로, 완전한 unseen inference 검증은 아님
- sparse point cloud는 canonical semantic map이 아니라 raw SfM point map임
- 실제 online 단계에는 feature matching 또는 keypoint/edge detector가 추가로 필요함

---

## 8. 후속 작업 제안

다음 단계는 COLMAP track을 학습 기반 또는 online matching 기반 observation으로 교체하는 것이다.

우선순위:

1. COLMAP map을 reference map으로 고정
2. query image를 reconstruction에 사용하지 않은 holdout image로 분리
3. 2D feature matching으로 3D point와 query 2D feature를 대응
4. PnP/RANSAC으로 unseen query pose 평가
5. 이후 learned keypoint / edge / silhouette detector로 확장

확장 방향:

```text
현재 MVP:
COLMAP registered image track -> PnP

다음 단계:
Holdout query image -> feature matching -> 2D-3D correspondence -> PnP

최종 목표:
Query image -> learned 2D observations -> canonical 3D map matching -> PnP + refinement
```

---

## 9. 발표용 요약 문장

30초 요약:

> Satellite NeRF dataset의 multi-view image를 입력으로 사용해 COLMAP sparse reconstruction을 수행했고, 생성된 3D point map과 2D track을 이용해 OpenCV PnP/RANSAC까지 이어지는 end-to-end MVP를 구현했다. 90장의 입력 이미지 중 28장이 등록되었고 508개의 sparse 3D point가 생성되었다. Query image `r_0154.png`에서는 147개 correspondence 중 146개가 inlier였으며, 평균 reprojection error는 0.965 px로 나타났다. 따라서 3D reconstruction 산출물을 pose estimation geometry layer로 연결하는 기본 루프가 정상 동작함을 확인했다.

1분 요약:

> 이번 실험은 제안한 이미지 셋 기반 spacecraft pose estimation pipeline의 최소 기능 검증이다. 먼저 satellite NeRF dataset의 RGBA 이미지에서 alpha channel을 이용해 foreground 중심 RGB 이미지를 만들고, `transforms.json`의 camera field of view로 intrinsic matrix를 설정했다. 이후 COLMAP을 이용해 feature extraction, exhaustive matching, sparse reconstruction을 수행했다. 그 결과 90장의 입력 이미지 중 28장이 등록되었고, 508개의 sparse 3D point가 생성되었다. 이 sparse model에서 query image `r_0154.png`의 2D observation과 대응되는 3D point를 추출해 OpenCV `solvePnPRansac`에 입력했다. PnP 결과 147개 대응점 중 146개가 inlier였고, 평균 reprojection error는 0.965 px였다. 이는 3D reconstruction 결과가 PnP 기반 pose estimation으로 자연스럽게 연결될 수 있음을 보여준다. 다만 현재 correspondence는 COLMAP track 기반이므로, 다음 단계에서는 holdout query image에 대한 feature matching 또는 학습 기반 2D observation model을 추가해야 한다.
