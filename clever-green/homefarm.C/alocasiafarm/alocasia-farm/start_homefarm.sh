#!/usr/bin/env bash
# homefarm.C 안에서 이 앱을 켜는 스크립트 (맥/리눅스/Git Bash).
# start.sh 와 다른 점: 기록을 homefarm.C/app_data/ 에 두고, 키 없이(데모 엔진),
# 포트 8456 으로 켠다 - start.sh(8123)와 동시에 켤 수 있다.
cd "$(dirname "$0")" || exit 1

# 이 폴더에서 두 단계 위가 homefarm.C 다.
HOMEFARM_C_ROOT="$(cd ../.. && pwd)"
export HOMEFARM_C_ROOT
APP_DATA="$HOMEFARM_C_ROOT/app_data"
mkdir -p "$APP_DATA"

export FARM_DB="$APP_DATA/farm.db"
export PHOTO_DIR="$APP_DATA/photos"
# 복원 직전 상태(farm-backup-이전.json)도 app_data 에 남긴다.
export FARM_SNAPSHOT_DIR="$APP_DATA"

# 키 없이 켠다. 셸에 키가 이미 잡혀 있어도 여기서 비운다.
unset ROBOFLOW_API_KEY
# 앱 폴더에 __pycache__ 를 만들지 않는다.
export PYTHONDONTWRITEBYTECODE=1

# 파이썬: fastapi 가 설치된 것. 다른 것을 쓰려면 HOMEFARM_PYTHON 으로 지정.
PY="${HOMEFARM_PYTHON:-python3}"
# 포트: 기본 8456. 바꾸려면 HOMEFARM_PORT 로 지정.
PORT="${HOMEFARM_PORT:-8456}"

echo "주소 - http://127.0.0.1:$PORT"
echo "기록 - $APP_DATA"
echo "끄려면 Ctrl+C."
exec "$PY" -m uvicorn main:app --port "$PORT"
