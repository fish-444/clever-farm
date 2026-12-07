# Pi 하드웨어 설정 (step 1 배선, 2026-11-21)

오너가 Pi에서 직접 실행합니다. Claude Code는 Pi에 접속하지 않고 `sudo`도 실행하지 않습니다.
배선: `docs/wiring.md`. 아래 명령은 그대로 복사해 붙여 넣으면 됩니다.

## 1. 오버레이가 있는지 먼저 확인

```bash
ls /boot/firmware/overlays | grep -E "pwm-2chan|i2c-gpio"
```

`pwm-2chan.dtbo`, `i2c-gpio.dtbo` 두 줄이 보여야 합니다.

## 2. `/boot/firmware/config.txt`, 패키지, 설치

배포 순서 전체는 [`pi/deploy/DEPLOY.md`](../pi/deploy/DEPLOY.md)에 있습니다 (2026-11-22부터 이 문서 대신).
- config.txt에 넣는 줄: **`pi/deploy/config_txt_lines.txt` 한 곳에만** 있습니다 (DEPLOY.md 3단계).
  - `audio=off`: 아날로그 오디오가 PWM 블록을 같이 쓰기 때문에 필요합니다.
  - `i2c_arm_baudrate=10000`: 케이블 체인을 지나는 긴 I2C 선 때문에 낮춘 **시작값**입니다 (`_validated: false`).
- apt 패키지: `pi/deploy/apt-packages.txt` (DEPLOY.md 2단계). Python 패키지는 `setup.sh`가 venv
  (`~/homefarm/venv`, `--system-site-packages`)에 설치합니다.

## 3. (2단계에 합쳐짐)

## 4. 재부팅 후 확인

```bash
i2cdetect -y 1        # 0x38 (AHT20 상부)
i2cdetect -y 3        # 0x38 (AHT20 하부)
ls /sys/class/pwm     # pwmchipN 이 보여야 함
timedatectl           # "System clock synchronized: yes" (NTP)
cd ~/homefarm/app && ~/homefarm/venv/bin/python -m pi.hw_check all
```

## 5. 측정값 채우기 (하드웨어 점검 순서)

아래 명령은 모두 `cd ~/homefarm/app` 한 뒤에 실행합니다.

모든 결과는 JSON 한 줄로 나오고, 자세한 내용은 `logs/hw_check_<날짜>.log`에 남습니다.
**점검 도구는 설정 파일을 고치지 않습니다.** 값은 `config/config.json`에 직접 넣습니다.

1. 릴레이 `led.relay.active_low`
   ```bash
   ~/homefarm/venv/bin/python -m pi.hw_check relay
   ```
2. 서보 (브리지를 먼저 손으로 주차 위치에): 펄스를 바꿔가며 각도를 보고,
   안전한 최소/최대 각도의 펄스를 찾습니다 (1000–2000 µs, 넓히려면 `--wide`).
   ```bash
   ~/homefarm/venv/bin/python -m pi.hw_check servo --bar led1 --pulse-us 1500
   ~/homefarm/venv/bin/python -m pi.hw_check servo --bar led1 --release
   ```
   → `led_tilt.servo.pulse_us_at_min_deg`, `pulse_us_at_max_deg`, `angle_min_deg`,
   `angle_max_deg`, `home_deg`, `servo.move_time_s`. 채운 뒤 `--sweep`으로 확인.
3. 레일: 짧게 밀어서 어느 입력이 원점 쪽인지 확인 → `motion.home_end` ("a" 또는 "b").
   ```bash
   ~/homefarm/venv/bin/python -m pi.hw_check rail --jog + --seconds 1 --duty 0.4
   ```
   속도 측정 (자로 이동 거리를 재서 입력, 방향마다 여러 번) → `logs/rail_speed_candidates.csv`
   의 중앙값을 `motion.dc.speed_mm_s`에. 그 다음 `dc.duty`, `dc.home_drive_s`,
   `x_travel_mm`, `park_x_mm`.
   ```bash
   ~/homefarm/venv/bin/python -m pi.hw_check rail --measure-speed --dir + --seconds 2 --duty 0.4
   ```
4. 초음파: `water_level.ultrasonic.echo_timeout_ms`를 먼저 정하고 측정 →
   `water_level.mount_height_mm`, `min_range_mm`.
   ```bash
   ~/homefarm/venv/bin/python -m pi.hw_check ultrasonic --n 7
   ```
5. AHT20 두 개
   ```bash
   ~/homefarm/venv/bin/python -m pi.hw_check aht
   ```
