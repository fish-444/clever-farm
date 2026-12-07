# Step 1 실행 순서 (runbook)

작성 2026-11-21. 결정: `docs/decisions.md` D31–D45. 배선: `docs/wiring.md`. Pi 설정: `docs/pi_setup_hw.md`.
Step 1 = 재배 전에 캘리브레이션, 데이터 수집, 전처리를 끝내는 단계입니다. 식물 생장, α 적응 촬영,
LED 각도 최적화, 알림, 대시보드, 실제 식물 YOLO/SAM은 범위 밖입니다.

모든 명령은 JSON 한 줄을 출력합니다. 종료 코드 0 = 성공, 1 = 기준 미달, 4 = 설정값이 비어 있음(어떤 키인지 알려줌).
PC 명령은 PowerShell에서 `homefarm.A` 폴더에서, 먼저 `. scripts\activate.ps1` (앞에 점 하나).
Pi 명령은 Pi에서 `cd ~/homefarm/app` 후 실행합니다 (Claude Code는 Pi에 접속하지 않습니다).
Pi 설치와 배포: `pi/deploy/DEPLOY.md`.

## 1. 프롬프트 순서

| 순서 | 프롬프트 | 상태 |
|---|---|---|
| 1 | `CLI_PROMPT_HOMEFARM_A_B_HW_DRIVERS_CONFIRMED_WIRING_2026-11-21.md` (하드웨어 드라이버) | 완료 (2026-11-21) |
| 2 | 01 config, 결정, 문서 (이 문서) | 완료 (2026-11-21) |
| 3 | 02 Pi 배포, 카메라, PC 가져오기 | 완료 (2026-11-22) |
| 4 | 05 캘리브레이션 자동 도구, 기하, 색 | 완료 (2026-11-22) |
| 5 | 06 | 아직 |
| 6 | 07 | 아직 |

프롬프트 03, 04는 하드웨어 드라이버 프롬프트로 대체되었습니다 (실행하지 않음).

## 2. 손으로 할 일 (순서대로)

1. XL4015 두 개의 출력 전압을 아무것도 연결하지 않고 멀티미터로 맞춤 (#1 5.0 V, #2 5.1 V).
2. 배선 (`docs/wiring.md`), Pi 설정과 재부팅 (`docs/pi_setup_hw.md`).
3. 측정값 채우기 (`config/config.json`에 직접): 릴레이 `active_low` → 서보 펄스·각도 한계·`home_deg`·`move_time_s`
   → 레일 `home_end`·`dc.duty`·`dc.speed_mm_s`·`dc.home_drive_s`·`x_travel_mm`·`park_x_mm` → 초음파
   `echo_timeout_ms`·`mount_height_mm`·`min_range_mm`.
4. 자로 재기: `rig.camera_gap_spacing_mm`, `rig.lens_height_above_z0_mm`, `rig.bridge_above_led_mm`,
   `rig.frame_height_cm`, 보드 칸 크기 `calibration.board.square_mm_measured`, 마커 크기와 위치 (`docs/frames.md`).
5. 렌즈 초점을 손으로 맞추고 테이프로 고정.
6. ChArUco 보드와 마커 스트립 인쇄, 스트립을 베드 긴 변 두 곳에 z = 0 높이로 부착.
7. 보드 받침 쐐기 제작, 각도를 각도기로 재서 `calibration.rail_sweep.wedge_deg`.
8. 색 기준(`color_ref`) 정하기, 촬영 중에는 LED 외 빛 차단 (`ambient`).

## 3. 명령 (한 줄씩)

### Pi: 하드웨어 점검

| 할 일 | 명령 (Pi) |
|---|---|
| 핀 점검 | `~/homefarm/venv/bin/python -m pi.hw_check pins` |
| 전체 점검 (움직이지 않음) | `~/homefarm/venv/bin/python -m pi.hw_check all` |
| 릴레이 | `~/homefarm/venv/bin/python -m pi.hw_check relay` |
| 서보 한 펄스 | `~/homefarm/venv/bin/python -m pi.hw_check servo --bar led1 --pulse-us 1500` |
| 서보 풀기 | `~/homefarm/venv/bin/python -m pi.hw_check servo --bar led1 --release` |
| 서보 왕복 (값 채운 뒤) | `~/homefarm/venv/bin/python -m pi.hw_check servo --bar led1 --sweep` |
| 레일 조금 밀기 | `~/homefarm/venv/bin/python -m pi.hw_check rail --jog + --seconds 1 --duty 0.4` |
| 레일 속도 측정 | `~/homefarm/venv/bin/python -m pi.hw_check rail --measure-speed --dir + --seconds 2 --duty 0.4` |
| 초음파 | `~/homefarm/venv/bin/python -m pi.hw_check ultrasonic --n 7` |
| 온습도 | `~/homefarm/venv/bin/python -m pi.hw_check aht` |
| 센서 1회 | `~/homefarm/venv/bin/python -m pi.main --sensor-only` |
| 조명 스케줄 1회 | `~/homefarm/venv/bin/python -m pi.led_switch` |
| 설정 검사 + 빠진 키 추가 | `~/homefarm/venv/bin/python -m pi.config_loader --merge-from config/config.example.json --write` |

### PC: 캘리브레이션 (`docs/calibration.md`의 7단계)

| 단계 | 명령 (PC) |
|---|---|
| 인쇄물 | `python -m calib.make_board --config config/config.json` |
| 마커 스트립 | `python -m calib.make_marker_strips --config config/config.json` |
| 카메라 찾기 | `python -m calib.find_cameras --config config/config.json` |
| 카메라 경로 저장 | `python -m calib.find_cameras --config config/config.json --set cam01=<path> --set cam02=<path> --confirm` |
| Pi 촬영 스크립트 배포 | `python -m calib.deploy_capture --config config/config.json` |
| 1 설정 잠금 | `python -m calib.check_lock --config config/config.json --cam cam01` (cam02도) |
| 2 내부 파라미터 세션 | `python -m calib.new_session --config config/config.json --mode intrinsics --mount-state unmounted --square-mm <mm>` |
| 2 촬영 | `python -m calib.remote_capture --config config/config.json --session <id> --cams cam01` |
| 2 계산 | `python -m calib.solve --config config/config.json --session <id> --mode intrinsics --cam cam01` |
| 2b 장착 후 확인 | `python -m calib.report_event --config config/config.json --event mounted` → `new_session --mode intrinsics --mount-state mounted` → `python -m calib.verify --config config/config.json --session <id>` |
| 3 스테레오 | `new_session --mode stereo --mount-state mounted` → `remote_capture --cams cam01,cam02` → `solve --mode stereo` → `verify` |
| 4 레일 (Pi에서) | `new_session --mode rail` → `~/homefarm/venv/bin/python -m calib.rail_capture --config config/config.json --session <id>` → PC `solve --mode rail` → `verify` |
| 활성화 (오너 확인 후) | `python -m calib.activate --config config/config.json --session <id> --confirm` |
| 상태 | `python -m calib.status --config config/config.json` |
| 5 마커 측량 | `python -m calib.survey_markers --config config/config.json --scan <id> --square-mm <mm>` |
| 7 단차 블록 | `python -m calib.step_block_check --config config/config.json --depth <file.npz> --placements <file.json>` |

### 스캔과 데이터

| 할 일 | 명령 |
|---|---|
| 촬영 위치 계획 (PC) | `python -m scan.plan --config config/config.json --scan <id>` |
| 스캔 실행 (Pi) | `~/homefarm/venv/bin/python -m scan.run --config config/config.json --scan <id>` (카메라 제어는 아직 미구현) |
| 사진·스캔·로그 가져오기 (PC) | `python -m pc.pull_photos --config config/config.json` |
| 촬영별 자세 (PC) | `python -m scan.poses --config config/config.json --scan <id>` |
| 번들 조정, 높이 0 (PC) | `python -m scan.bundle_adjust --config config/config.json --scan <id>` |

### 나중 프롬프트가 추가할 도구 (자리만 잡아 둠)

| 프롬프트 | 명령 |
|---|---|
| 02 | Pi 배포: `pi/deploy/DEPLOY.md`; 카메라 형식 확인: `python -m calib.find_cameras --config config/config.json` (결과 `mjpg_1280x800`); cron 줄: `~/homefarm/venv/bin/python pi/deploy/crontab_lines.py --config config/config.json` (Pi); 자동 가져오기 등록: `powershell -NoProfile -ExecutionPolicy Bypass -File scripts\register_pull_task.ps1` (PC) |
| 05 | 다음 할 일: `python -m calib.next --config config/config.json`; 단계 실행: `python -m calib.run <단계> --config config/config.json` (lock, intrinsics --manual / --rail-sweep, stereo, rail, markers make/survey, photometric, color flat-field/reference/ambient); 설명: `docs/calibration.md` |
| 06 | (프롬프트 06 실행 후 여기에 기록) |
| 07 | (프롬프트 07 실행 후 여기에 기록) |

깊이(`depth`)와 모자이크(`mosaic`) 도구는 아직 없습니다 (프롬프트 06, 07). 평탄 보정·색 보정·쐐기 배치는 05에서 `calib.run`으로 추가됨.

## 4. 아직 정해지지 않은 것

- 촬영 시각: config `capture.times`는 12:00/15:00/18:00/21:00 (D13)이고 09:30/17:30도 언급됨. 도구는 config 값을 읽기만 합니다.
- D41, D42, D44, D45는 오너가 확정 (2026-11-21/22). D40이 D26의 측광 부분을 대체: `photometric` 값을 채우면 `check_lock`이 강제합니다.
- 서보 인터록: B 시뮬레이션을 A 규칙(주차 중에만 기울이기, 바가 원위치일 때만 이동)에 맞춤 (오너 2026-11-22).
