# Pi 배포 순서 (오너가 직접 실행)

Claude Code는 Pi에 접속하지 않고 `sudo`도 실행하지 않습니다. 아래 명령을 순서대로 복사해 붙여 넣으세요.
Pi: `cleverfarm.local`, 사용자 `gusdn`. 코드는 `/home/gusdn/homefarm/app`, 데이터는 `/home/gusdn/homefarm/data`,
로그는 `/home/gusdn/homefarm/logs`에 둡니다. 다시 실행해도 안전합니다 (지우는 것이 없습니다).

## 1. PC에서 Pi로 복사 (PC의 PowerShell, `homefarm.A` 폴더에서)

```powershell
ssh gusdn@cleverfarm.local "mkdir -p ~/homefarm_src/config"
scp -r pi calib scan requirements-pi.txt gusdn@cleverfarm.local:~/homefarm_src/
scp config/config.example.json config/config.schema.json gusdn@cleverfarm.local:~/homefarm_src/config/
```

PC의 `config/config.json`은 복사하지 않습니다 (PC 전용 경로가 들어 있음). Pi에는 Pi 전용 설정이 따로 만들어집니다.

## 2. 설치 (Pi에서)

```bash
sudo apt install -y $(grep -v '^#' ~/homefarm_src/pi/deploy/apt-packages.txt)
bash ~/homefarm_src/pi/deploy/setup.sh
```

`setup.sh`가 빠진 apt 패키지를 알려주면 그 명령을 먼저 실행하고 다시 실행합니다.
처음 실행하면 Pi 전용 `app/config/config.json`이 만들어지고 (`runtime.mode = "pi"`), 이미 있으면 빠진 키만 추가됩니다.

## 3. `/boot/firmware/config.txt`에 줄 추가, 재부팅 (Pi에서)

```bash
ls /boot/firmware/overlays | grep -E "pwm-2chan|i2c-gpio"
sudo cp /boot/firmware/config.txt /boot/firmware/config.txt.bak_homefarm
grep -v '^#' ~/homefarm_src/pi/deploy/config_txt_lines.txt | sudo tee -a /boot/firmware/config.txt
sudo reboot
```

넣는 줄은 `pi/deploy/config_txt_lines.txt` 한 곳에만 있습니다. 같은 줄이 이미 있으면 두 번 넣지 마세요
(`sudo nano /boot/firmware/config.txt`로 확인).

## 4. 하드웨어 점검 (Pi에서)

```bash
cd ~/homefarm/app
~/homefarm/venv/bin/python -m pi.hw_check all
```

측정값 채우는 순서는 `docs/pi_setup_hw.md` 5절.

## 5. 카메라 찾기와 경로 설정 (PC에서)

```powershell
python -m calib.find_cameras --config config/config.json
```

한쪽 렌즈를 손으로 가리고 한 번 더 실행합니다. 밝기가 떨어진 경로가 가린 카메라입니다. 확인한 뒤:

```powershell
python -m calib.find_cameras --config config/config.json --set cam01=<경로> --set cam02=<경로> --confirm
```

결과의 `mjpg_1280x800`이 `true`인지 보고 알려주세요 (`camera_lock`은 바뀌지 않습니다). 같은 경로를 Pi의
`app/config/config.json`의 `calibration.cameras.<cam>.path`에도 넣습니다.

## 6. cron 등록 (Pi에서)

```bash
~/homefarm/venv/bin/python ~/homefarm/app/pi/deploy/crontab_lines.py --config ~/homefarm/app/config/config.json
crontab -e
```

첫 명령이 출력한 줄을 `crontab -e` 편집기에 붙여 넣고 저장합니다. 예전 임시 작업 `shoot.sh` 줄이 있으면 맨 앞에 `#`을 붙여 끕니다.

## 7. SSH 키 로그인 확인 (PC에서)

```powershell
ssh -o BatchMode=yes gusdn@cleverfarm.local "echo ok"
```

`ok`가 나와야 합니다. 비밀번호를 물으면 키 등록이 안 된 것입니다. 키 파일 경로는 PC의 `config/config.json`
`transfer.ssh_key_path`에만 있습니다.

## 그 다음

- PC 자동 가져오기: `docs/step1_runbook.md`의 "사진 가져오기", 등록은 `scripts\register_pull_task.ps1`.
- SD 카드 정리는 정해지지 않았습니다. 어디서도 사진을 지우지 않습니다.
