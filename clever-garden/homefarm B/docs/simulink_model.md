# 홈팜 B Simulink 가상 목업 — 모델 설명

작성 2026-11-20. 근거 프롬프트: `CLI_PROMPT_HOMEFARM_B_SIMULINK_CAMERA_SPACING_AND_RIG_DESIGN_2026-11-19.md`.
시뮬레이션 결과는 실측이 아니라 **추정값**입니다.

## 1. 툴박스와 대체 경로

| 필요 기능 | 이 PC (R2026b) | 사용한 방법 |
|---|---|---|
| Simscape Multibody | 작업 중 설치됨 (2026-11-20) | 동역학은 그대로 일반 Simulink 1자유도 질량–스프링–댐퍼(테스트 S4 기준). Multibody는 3D 재생 모델 `homefarm_b_3d.slx`에만 사용. MATLAB 그림 버전 `hfb_view3d.m`도 있음 |
| Stateflow | 없음 | MATLAB Function 블록 상태기계 (`hfb_sequencer.m`) |
| Simulink Design Optimization | 없음 | 격자 탐색 |
| Parallel Computing Toolbox | 없음 | 순차 `sim` |

## 2. 파일

| 파일 | 내용 |
|---|---|
| `simulink/hfb_params.json` | 모든 파라미터. 각 값에 단위, 상태(confirmed / assumed / to_measure / from_A), 범위, 출처가 있음 |
| `simulink/hfb_params.m` | JSON → 숫자 구조체 `P` (모델의 파라미터 버스), 메타 표, 탐색 격자 |
| `simulink/hfb_geometry.m` | 공유 기하 공식. Python `tier1.py`의 거울 구현 |
| `simulink/hfb_plan.m`, `hfb_run_struct.m` | β 촬영 계획(베드 중앙 기준, dx 간격), 실행 변수 `R` |
| `simulink/hfb_sequencer.m` | 촬영 순서 상태기계 |
| `simulink/hfb_grade_tilt.m`, `hfb_led_interlock.m`, `hfb_led_monitor.m` | LED 등급 규칙, 인터록, 위반 카운터 |
| `simulink/build_homefarm_b_mockup.m` → `homefarm_b_mockup.slx` | 모델을 스크립트로 생성 (직접 편집하지 말고 스크립트를 고친 뒤 다시 생성) |
| `simulink/hfb_run_once.m` | 1회 시뮬레이션과 세션 요약 |
| `simulink/run_spacing_search.m`, `purpose_presets.m` | 탐색과 점수 가중치 |
| `simulink/hfb_view3d.m` | 최적 후보의 3D 그림과 캐리지 이동 GIF (MATLAB 그림) |
| `simulink/build_homefarm_b_3d.m` → `homefarm_b_3d.slx` | Simscape Multibody 3D 재생 모델. 캐리지는 직동 관절, LED ①③은 회전 관절이고, 입력은 탐색 최적 후보의 Simulink 로그 x(t)와 기울기(t)입니다. 열고 Run을 누르면 Mechanics Explorer에 표시됩니다 (시뮬레이션 5 s에 실제 약 26 s 소요) |
| `simulink/tests/` | S1–S6, `run_all_tests.m` → `test_results.csv` |
| `simulink/results/<run_id>/` | `candidates.csv`, `timing.csv`, `sensitivity.csv`, `best_run_signals.csv`, `best.md`, `meta.json`, `figures/` |

## 3. 좌표와 단위

x는 50 cm 변(레일 방향), y는 30 cm 변, z는 위쪽이고 화분 레일이 z = 0입니다. 단위는 cm, s, deg입니다.
카메라는 LED ② (y = 15) 기준으로 y = 15 ∓ s_y/2에 있고 바로 아래를 봅니다.
렌즈 높이는 화분 레일 기준으로 H + h_plant이고, 레일 처짐이 있으면 그만큼(최악값인 중앙 기준) 낮아집니다.
이미지 긴 변은 **y 방향**입니다 (`long_side_along_x` = 0, 오너 확정 2026-11-21). LED 바는 y = 5, 15, 25 cm (오너 2026-11-20).

## 4. 서브시스템

| 블록 | 하는 일 | 가정 |
|---|---|---|
| Scene | 식물 상단 h_plant(t) (상수 + 램프)와 H(t) = 렌즈 높이 − h_plant | 한 세션 안에서는 렌즈 높이가 고정 |
| Rail motion | x'' = ωn²(x_ref − x) + 2ζωn(v_ref − v) | f_n, ζ는 to_measure (3–20 Hz, 0.02–0.2) |
| (레일 모드) | `motion.mode` 2 = 시간 제어 DC (3 V 모터, L9110S, 듀티 상한 0.6, 리밋 스위치·엔코더 없음): 일정 속도 `v_dc_cm_s`, 정지 위치 오차 `geo.pos_err_sd_mm`(고정 시드), 정착은 고정 대기 `settle_fixed_s` (위치 센서 없음). 1 = 예전 사다리꼴 + 정착 판정 | 2026-11-21 기본값 2 |
| Capture sequencer | 이동(사다리꼴 속도) → 정착 → LED 정지 대기 → cam01 → 간격 → cam02 → 다음 촬영 → 원점 복귀 | 정착 기준: \|오차\| ≤ 0.2 mm 그리고 \|v\| ≤ 2 mm/s 가 0.1 s 유지 |
| Camera geometry | `hfb_geometry` 호출: 겹침, 시차, 축소배율, σz, 커버, LED 바 가림, 교차 레인 시차 | 핀홀 모델, 평행 카메라 |
| LED tilt | MG90S 서보(각도 명령만, 피드백 없음). **인터록은 homefarm.A `pi/hw/interlock.py` 규칙을 따름 (오너 2026-11-22):** 각도 범위 밖 요청은 거부(잘라내지 않음), 기울이기는 브리지가 주차(x_home ± `park_tol_mm`)해 있고 세션이 끝났을 때만, 브리지 이동은 바가 모두 원위치일 때만 (시퀀서 phase 0이 대기). 그래서 세션 중 촬영은 항상 바 원위치 | 등급 규칙 기울기는 세션이 끝난 뒤 주차 위치에서만 적용 |
| Water level | HC-SR04+, 재배면 높이에 고정, 아래를 봄. 수위 + 잡음 + 맥동, 샘플 0.1 s, 낮음/높음 경보 | 캐리지와 독립 |
| Light | 만들지 않음 (phase 2) | — |

α 규칙(가시성 표 기반)은 v3 프롬프트를 찾지 못해 넣지 않았습니다. β 고정 계획만 있습니다.

## 5. 기하 공식 (`hfb_geometry.m`)

- f = (W/2) / tan(hfov/2). FOV는 대각 70° 핀홀(62.8 × 37.9°)과 제작설명서 60 × 47° 두 가지 프리셋이 있고, ±10 % 배율을 적용할 수 있습니다.
- 발자국 wx = 2Z tan(hfov/2), wy = 2Z tan(vfov/2).
- 레일 방향 겹침 ov = 1 − dx/wx. 시차 d = f·dx/Z이고, 축소배율은 d·s ≤ 128 px를 만족하는 가장 큰 s입니다.
- σz = Z²·σd / (f·s·dx), σd = 0.5 px (미검증).
- 시간 제어 레일의 위치 오차: σdx = √2·pos_err_sd. 최악 겹침 `overlap_top_min` = 1 − (dx + 2σdx)/wx, 시차 퍼짐 `disp_pos_sd_px` = f·σdx/Z, 기준선 오차를 넣은 `sigma_z_top_timed`. 탐색의 겹침 조건은 `overlap_top_min`을 씁니다 (실제 촬영 자세는 마커에서 구하므로 보수적인 값).
- LED 바 가림: 바 단면(폭 × 두께, 기울기 회전)의 네 모서리를 v = y/z로 투영한 구간이 이미지 높이에서 차지하는 비율. 기울기 0, 두께 0이면 프롬프트 식 \|e\| − b < h_bar·tan(vfov/2)과 같습니다.
- y 커버: 두 카메라의 시야 구간에서 바 그림자를 빼고 합집합을 구한 뒤, 0–30 cm 중 남는 폭을 계산합니다.
- x 스테레오 커버: 연속한 두 촬영의 겹침 구간 합집합이 50 cm 중 차지하는 비율.

## 6. 탐색 (`run_spacing_search.m`)

- 격자: s_y 8–22 (1), dx 3–15 (1), H 25–60 (5), 촬영 횟수 2–6. 식물 높이 2, 5, 10, 15 cm 중 최악값을 씁니다.
- 기하는 전 격자를 계산합니다. 세션 시간, 잔류진동, 인터록 위반은 (dx, 횟수, LED 기울기) 조합마다 Simulink를 한 번 돌려서 얻습니다.
- 필수 조건: 레일 이동범위 안, 어느 축소배율에서든 d ≤ D_max, 바 가림 ≤ 10 %, 식물 상단에서 베드 폭 전부 커버, 겹침 ≥ 0.3, 인터록 위반 0, 촬영 중 잔류진동 ≤ 0.2 mm.
- 점수: `purpose_presets`의 가중치. 각 항목을 통과 후보 안에서 0–1로 정규화합니다. 결과는 "탐색 범위 안 최적"이라고만 부릅니다.
- 민감도: FOV ±10 %, 60 × 47 프리셋, 처짐 3 mm, h_bar 0/5/10 cm, 바 폭 4 cm.

## 7. 테스트

| # | 내용 | 결과 (2026-11-20) |
|---|---|---|
| S1 | 손계산 대비 f, 발자국, 시차, σz, 바 가림 | 통과 (최대 상대오차 2e-5) |
| S2 | 제작설명서 겹침표 30/40/50/60 cm → 16/43/76/~100 % | 통과 (15.7/43.3/75.5/98.6 %) |
| S3 | Python `tier1.py`와 20개 케이스 교차검증 | 보류: `tier1.py`가 없음. `tests/shared_cases_in.csv`, `shared_cases_matlab_out.csv` 작성. Python이 같은 열로 `shared_cases_python_out.csv`를 쓰면 자동 비교 |
| S4 | 정착 후 촬영, 잔류진동 ≤ 0.2 mm | 통과 (기본 0.013 mm, 가혹 조건 3 Hz/ζ 0.02/20 cm/s²에서 0.116 mm, 정착 4–5 s) |
| S5 | (2026-11-22부터) A 규칙 인터록 5가지 경우 (아래 참고). 예전: 촬영 중 들어온 기울기 명령 보류 | 통과 (위반 0, 300 step 보류, 촬영이 끝난 뒤 30°에 도달) |
| S6 | 수위 일정 + 잡음 | 통과 (n 413, 평균 7.999, 표준편차 0.099) |

2026-11-21 재실행 (run_id `20261121_205332`, `tests/test_results_20261121_205332.csv`): S1 (긴 변 y, 바 5/15/25 손계산 추가), S2, S4 (모드 1 기본·가혹, 모드 2 기본), S5, S6 통과, S3 보류. 모드 2 가혹 조건(3 Hz, ζ 0.02)은 고정 1.5 s 대기로 잔류진동 0.69 mm (기준 0.2 mm 초과, 참고용). 시퀀서가 촬영 단계를 떠나는 한 스텝에서 x_ref가 이전 위치로 튀던 결함을 고쳤습니다 (그 전 실행 `20261121_205115`의 S4 실패는 이 결함을 측정한 것이고 기록으로 남겨둠). 예전 결과는 `test_results.csv` = `test_results_20261120.csv`.

## 8. 실행 방법

```matlab
cd 'homefarm B/simulink'
build_homefarm_b_mockup          % hfb_* 파일이나 빌드 스크립트를 고친 뒤에만
cd tests; run_all_tests; cd ..
run_spacing_search('top_height') % 또는 'leaf_detail'
hfb_view3d([], true)             % 최근 결과의 3D 그림 (회전 가능)
build_homefarm_b_3d              % 최근 결과로 Multibody 3D 모델 재생성
open_system('homefarm_b_3d')     % Run -> Mechanics Explorer
```

## 9. 첫 탐색 결과 (run `20261120_122014_top_height`, 추정값)

- 후보 7800개 중 5556개가 통과했습니다. 탐색 범위 안에서 최고점 조합은 s_y 22 cm, dx 5 cm, H 45 cm, 2회 촬영입니다. σz 0.19 cm, 시차 117 px(축소 없음), 세션 28.3 s, 인터록 위반 0입니다.
- s_y 22 cm와 2회 촬영은 탐색 범위의 끝값입니다. s_y는 커버 여유 항목 때문에 넓은 쪽으로 쏠립니다. 캐리지 실제 한계(질문 2)가 정해지면 범위를 다시 잡아야 합니다.
- FOV ±10 %에서는 최적 H가 40 cm로 바뀌지만, 공칭 최적 조합은 모든 민감도 경우에 여전히 통과합니다.
- 상세: `simulink/results/20261120_122014_top_height/best.md`

측정값이 생기면 `hfb_params.json`에서 해당 항목의 `value`와 `status`만 바꾸고 다시 실행하면 됩니다. 코드에는 하드웨어 값이 들어 있지 않습니다.


## 10. 인터록을 A 규칙에 맞춤 (2026-11-22)

| 규칙 | 예전 B | 지금 B = A |
|---|---|---|
| 각도 범위 밖 | 잘라냄 | 거부 (`refused`) |
| 기울이기 | 촬영 중만 아니면 언제든 | 주차 중이고 세션이 끝났을 때만 |
| 브리지 이동 | 각도 무관 | 바가 원위치일 때만 (phase 0 대기) |
| 세션 중 촬영 각도 | 등급 규칙 각도 | 원위치 (`photometric.lamp_state_for_capture`와 같은 조건) |

새 파라미터: `led.park_tol_mm`, `home_tol_deg`, `safe_while_moving_deg`(-1000 = 없음), `tilt_init_deg`(테스트용), `motion.post_done_s`(테스트용). 탐색(`run_spacing_search`)은 촬영 시 바 각도를 원위치로 계산합니다. 결과 run `20261122_155117`: S1 S2 S4 S5 S6 통과, S3 보류.
