#!/usr/bin/env bash
# homefarm.C 시연용 실행 스크립트 (맥/리눅스/Git Bash). start_homefarm.sh 와 같은 기록 폴더·포트를 쓰고
# 분석 엔진만 다르다: 알로카시아 = 이 PC 의 v14 탐지기 + 로보플로우 7월 모델(단계),
# 토마토 = 로보플로우 tomato_top_nonboard v4 (보이는 꽃 화방, 사진 전체).
# 키는 이 파일에 적지 않는다. 셸에서 먼저 지정한다:
#   export ROBOFLOW_API_KEY=...            (작업 공간 -ndul9, 토마토 v4)
#   export ROBOFLOW_API_KEY_ALOCASIA=...   (작업 공간 s-workspace-br86f, 7월 모델)
# 키가 없거나 네트워크가 안 되면 그 값만 "연결 안 됨" 으로 나오고 나머지는 그대로 돈다.
cd "$(dirname "$0")" || exit 1

HOMEFARM_C_ROOT="$(cd ../.. && pwd)"
export HOMEFARM_C_ROOT
APP_DATA="$HOMEFARM_C_ROOT/app_data"
mkdir -p "$APP_DATA"

export FARM_DB="$APP_DATA/farm.db"
export PHOTO_DIR="$APP_DATA/photos"
export FARM_SNAPSHOT_DIR="$APP_DATA"

# 분석 엔진 설정
export FARM_ENGINE=phone_analysis
# leaf masks (SAM 2.1, proposals) -> leaf self-deviation. off turns it off; a few seconds more per photo.
export FARM_LEAF_MASK="${FARM_LEAF_MASK:-sam}"
export ROBOFLOW_WORKSPACE=s-workspace-br86f
export ROBOFLOW_WORKFLOW_ID=find-old-leaf-and-others

# 키는 셸에 있는 것만 쓴다. 없는 키는 공백 한 칸으로 채워 farm_env 파일의 값을 대신 읽지 않게 한다.
# 키 값은 화면에 찍지 않는다.
KEY_TOMATO="있음"; KEY_ALOCASIA="있음"
if [ -z "${ROBOFLOW_API_KEY// /}" ]; then export ROBOFLOW_API_KEY=" "; KEY_TOMATO="없음 - 화방은 직접 입력"; fi
if [ -z "${ROBOFLOW_API_KEY_ALOCASIA// /}" ]; then export ROBOFLOW_API_KEY_ALOCASIA=" "; KEY_ALOCASIA="없음 - 단계 구분 없음"; fi

export PYTHONDONTWRITEBYTECODE=1

PY="${HOMEFARM_PYTHON:-python3}"
PORT="${HOMEFARM_PORT:-8456}"

echo "주소 - http://127.0.0.1:$PORT"
echo "기록 - $APP_DATA"
echo "토마토 v4 키 - $KEY_TOMATO"
echo "알로카시아 7월 모델 키 - $KEY_ALOCASIA"
echo "첫 사진 분석은 모델을 불러오느라 1분쯤 걸립니다. 끄려면 Ctrl+C."
exec "$PY" -m uvicorn main:app --port "$PORT"
