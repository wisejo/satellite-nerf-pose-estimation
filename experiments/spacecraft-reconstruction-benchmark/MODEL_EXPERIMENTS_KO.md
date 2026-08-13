# 우주 표적 3차원 재구성 모델별 실험 정리

## 1. 실험 목적과 공통 계약

이 실험은 하나의 모델을 튜닝해 최고 점수를 찾는 것이 아니라, 카메라 궤도와 조명 조건이 달라질 때 각 표현의 영상 품질·전경 점유·기하 출력·학습 실패 양상이 어떻게 달라지는지 비교하기 위해 수행했다.

- 방법 5종 × 궤도 3종 × 조명 4종 × seed 0 = 60셀
- 셀마다 train 175장, held-out test 25장
- 해상도 800×800, 검정 배경, 동일한 pose/frame split
- 각 궤도×조명 셀에서 모델을 별도로 학습
- 결과: 51셀 `numeric_complete`, 9셀 `scientific_failure`
- 세 궤도가 모두 수치 완료된 경우에만 조명별 macro를 계산
- 학습 실패 셀은 0점으로 대체하거나 완료 셀 평균에서 삭제하지 않음

네 조명은 실제 비행 광학계를 완전히 재현한 것이 아니라 통제된 합성 proxy다.

| 조건 | 실험 정의 | 해석 한계 |
|---|---|---|
| Solar nominal | 고정 방향 명목 태양광 | 합성 명목 조명 |
| Penumbra/shadow | 명목 irradiance의 10% | 실제 차폐 경계가 아닌 전역 감쇠 proxy |
| Active light | 태양 차폐 + camera-mounted Blender spot | 실제 비행 조명기의 등가 출력이 아님 |
| Strong glare | 명목 태양광 + 고정 bloom | 보정된 lens flare 모델이 아님 |

## 2. 모델별 설정과 결과

### Instant-NGP

- 고정 구현: NVLabs Instant-NGP, 35,000 steps
- 학습 입력: opaque black-composited RGB only
- terminal outcome: 12/12 수치 완료
- native geometry: density-field marching cubes
- 공통 visual hull: 12/12 `invalid_unbounded`

네 조명 macro를 모두 계산할 수 있었지만, framewise occupancy ratio가 약 65.7×였고 300개 held-out frame 중 297개에서 predicted occupancy가 정확히 1.0이었다. 즉, 영상 수치가 존재한다는 사실과 유한한 물체 표면이 복원됐다는 사실이 일치하지 않았다. 이 결과는 Instant-NGP를 조명 강건성 승자로 해석하기보다 full-screen-opacity failure diagnostic으로 해석해야 한다.

### Original 3DGS

- 고정 구현: Graphdeco-INRIA original 3DGS, 30,000 iterations
- 학습 입력: RGB only
- terminal outcome: 10/12 수치 완료, penumbra 2셀 과학적 실패
- native geometry: 원 구현에 surface extractor가 없어 `N/A`
- 공통 visual hull: 7 available, 3 invalid-unbounded

세 궤도가 모두 완료된 solar, active-light, glare 조건에서 RGB-only 방법 중 가장 높은 Full/Crop PSNR을 기록했다. 반면 penumbra에서는 case2와 case4가 primitive collapse로 종료돼 완전 macro가 정의되지 않았다. 또한 glare macro에서 occupancy ratio가 5.86×까지 증가했다. 따라서 외관 복원에는 강했지만, 극단 저조도에서의 학습 생존성과 native surface 정확도는 별도 문제로 남는다.

### 2DGS

- 고정 구현: official 2DGS, 30,000 iterations
- 최종 profile: `depth_ratio=0`, `lambda_dist=0`, `lambda_normal=0`
- 학습 입력: RGB only
- terminal outcome: 9/12 수치 완료, penumbra 3/3 과학적 실패
- native geometry: bounded TSDF surface 9개
- 공통 visual hull: 8 available, 1 invalid-unbounded

초기 DTU-oriented profile은 대표 셀에서 25개 prediction 중 24개가 정확히 검정이고 alpha가 전 화면으로 팽창하는 실패를 보였다. 배경 전체에 적용된 normal regularizer가 작은 photometric signal을 압도한 것이 확인돼, development cell에서 regularizer를 끈 profile을 동결했다. 이후 다른 셀에는 같은 profile을 변경 없이 적용했다. 완료된 조건에서는 유효한 surface를 제공했지만, 세 penumbra 셀은 모두 first-prune/near-empty primitive collapse로 실패했다.

### Gaussian Opacity Fields (GOF)

- 고정 구현: official Gaussian Opacity Fields, 30,000 iterations
- 학습 입력: RGB only
- terminal outcome: 8/12 수치 완료
- 실패: penumbra 3셀 + case2 solar 1셀
- native geometry: opacity-field mesh 8개
- 공통 visual hull: 완료 셀 8/8 available

완료된 active-light와 glare 조건에서는 RGB-only 방법 중 silhouette/native geometry가 강한 편이었다. 그러나 first pruning 직후 모든 175 camera에서 유효한 primitive의 합집합이 비는 실패가 네 번 반복됐다. 사후에 0점을 대입하지 않았으며, post-prune model primitive count가 직접 관측되지 않은 경우에는 `zero primitives`라고 과장하지 않고 `all-camera-valid set empty`로 기록했다.

### NVDiffRec-RGBA-mask

- 고정 구현: NVLabs NVDiffRec
- budget: DMTet 5,000 + mesh/material 5,000 = 10,000 updates
- 학습 입력: RGB + 175 ground-truth train masks as native RGBA alpha
- terminal outcome: 12/12 수치 완료
- native geometry 및 visual hull: 각각 12/12 available

silhouette IoU는 네 조명 macro에서 약 0.968–0.970, occupancy ratio는 약 1.0으로 가장 안정적이었고 native geometry도 가장 낮은 Chamfer 범위를 보였다. 다만 다른 네 방법은 RGB-only이고 이 방법만 GT train mask를 사용하므로, 이 차이를 representation 자체의 우위라고 해석할 수 없다. 특히 penumbra 영상은 구조가 안정적인 것과 별개로 exact all-black baseline보다 Full/Foreground PSNR이 낮았다. 따라서 `mask-assisted geometry stability`와 `radiance reconstruction quality`를 분리해 해석했다.

## 3. 조건별 관찰

### Solar nominal

- 15셀 중 14셀 수치 완료; GOF case2가 과학적 실패
- RGB-only appearance는 original 3DGS가 가장 강함
- 2DGS solar macro에는 profile-selection development cell이 포함되므로 descriptive 결과
- NVDiffRec은 구조가 가장 안정적이지만 mask-assisted 입력

### Active light

- 15/15 수치 완료
- RGB-only appearance는 original 3DGS가 가장 강함
- RGB-only silhouette/native geometry는 GOF와 2DGS가 지표에 따라 나뉨
- NVDiffRec은 구조지표가 가장 높지만 cross-supervision 비교

### Strong glare

- 15/15 수치 완료
- original 3DGS의 appearance가 강했으며 GOF의 RGB-only geometry/silhouette가 상대적으로 강함
- 3DGS·2DGS·GOF 모두 nominal/active보다 occupancy 과대추정이 증가

### Penumbra/shadow

- 15셀 중 7셀만 수치 완료, 8셀 과학적 실패
- original 3DGS 2/3, 2DGS 3/3, GOF 3/3이 training collapse
- Instant-NGP는 수치 완료했지만 alpha가 거의 전 화면으로 포화
- NVDiffRec은 mask-assisted 구조를 유지했지만 radiance 결과는 all-black baseline보다 낮음
- 수치 완료 175 frame의 평균 Full margin은 exact all-black 대비 −1.2843 dB

따라서 이 조건에는 하나의 종합 승자가 없다. 가장 중요한 결과는 저조도가 단순한 PSNR 저하를 넘어 explicit primitive의 densification/pruning과 geometry survival을 파괴한다는 점이다.

## 4. 해석 원칙

1. `numeric_complete`는 과학적으로 유효한 geometry와 같은 뜻이 아니다.
2. Full-frame PSNR은 exact all-black baseline 및 object-focused 지표와 함께 본다.
3. Native surface와 silhouette visual hull은 같은 geometry 지표로 합치지 않는다.
4. Original 3DGS의 native geometry는 0점이 아니라 `N/A`다.
5. NVDiffRec-RGBA-mask는 RGB-only 방법과 별도의 supervision class다.
6. 본 결과는 조건별 별도 학습 결과이므로 unseen-light generalization을 입증하지 않는다.
7. 단일 seed와 서로 다른 nominal budget 때문에 보편적 순위를 주장하지 않는다.

정확한 공개 집계 행은 `results/`의 CSV를 참고한다. 개인정보, 원본 데이터, prediction 이미지, checkpoint 및 로컬 provenance는 포함하지 않았다.
