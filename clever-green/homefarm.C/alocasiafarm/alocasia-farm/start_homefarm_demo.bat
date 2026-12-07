@echo off
chcp 65001 >nul
title homefarm.C 식물 기록 앱 (시연)
cd /d "%~dp0"

rem homefarm.C 시연용 실행 스크립트. start_homefarm.bat 과 같은 기록 폴더(app_data)·같은 포트를 쓰고,
rem 다른 점은 분석 엔진뿐이다:
rem   알로카시아  포기·잎 수 = 이 PC 의 v14 탐지기(키 없음), 잎 단계 = 로보플로우 7월 모델
rem   토마토      보이는 꽃 화방 = 로보플로우 tomato_top_nonboard v4 (사진 전체)
rem 키는 이 파일에 적지 않는다. 이 창에서 먼저 지정하고 이 스크립트를 실행한다:
rem   set ROBOFLOW_API_KEY=...            (작업 공간 -ndul9, 토마토 v4)
rem   set ROBOFLOW_API_KEY_ALOCASIA=...   (작업 공간 s-workspace-br86f, 7월 모델)
rem 키가 없거나 네트워크가 안 되면 그 값만 "연결 안 됨" 으로 나오고 나머지는 그대로 돈다.

for %%I in ("%~dp0..\..") do set "HOMEFARM_C_ROOT=%%~fI"
set "APP_DATA=%HOMEFARM_C_ROOT%\app_data"
if not exist "%APP_DATA%" mkdir "%APP_DATA%"

set "FARM_DB=%APP_DATA%\farm.db"
set "PHOTO_DIR=%APP_DATA%\photos"
set "FARM_SNAPSHOT_DIR=%APP_DATA%"

rem 분석 엔진 설정
set FARM_ENGINE=phone_analysis
rem 잎 마스크(SAM 2.1, 제안) → 잎 자기 편차. 끄려면 off. 사진 한 장에 몇 초 더 걸린다.
if not defined FARM_LEAF_MASK set FARM_LEAF_MASK=sam
set ROBOFLOW_WORKSPACE=s-workspace-br86f
set ROBOFLOW_WORKFLOW_ID=find-old-leaf-and-others

rem 키는 이 창에 있는 것만 쓴다. 없는 키는 공백 한 칸으로 채워, 앱이 farm_env.bat 의 값을
rem 대신 읽지 않게 한다(공백은 '키 없음' 으로 처리된다). 키 값은 화면에 찍지 않는다.
set "KEY_TOMATO=있음"
set "KEY_ALOCASIA=있음"
if not defined ROBOFLOW_API_KEY set "ROBOFLOW_API_KEY= " & set "KEY_TOMATO=없음 - 화방은 직접 입력"
if not defined ROBOFLOW_API_KEY_ALOCASIA set "ROBOFLOW_API_KEY_ALOCASIA= " & set "KEY_ALOCASIA=없음 - 단계 구분 없음"

set PYTHONDONTWRITEBYTECODE=1

if not defined HOMEFARM_PYTHON set "HOMEFARM_PYTHON=%USERPROFILE%\.venvs\homefarm_c\Scripts\python.exe"
if not exist "%HOMEFARM_PYTHON%" set "HOMEFARM_PYTHON=python"

set PORT=8456
if defined HOMEFARM_PORT set PORT=%HOMEFARM_PORT%

if /i "%~1"=="/nobrowser" set FARM_NOBROWSER=1

echo 주소 - http://127.0.0.1:%PORT%
echo 기록 - %APP_DATA%
echo 토마토 v4 키 - %KEY_TOMATO%
echo 알로카시아 7월 모델 키 - %KEY_ALOCASIA%
echo 첫 사진 분석은 모델을 불러오느라 1분쯤 걸립니다.
echo 끄려면 이 창에서 Ctrl+C 를 누르거나 창을 닫으세요.
echo.

if not defined FARM_NOBROWSER start "" /b cmd /c "timeout /t 3 >nul & start http://127.0.0.1:%PORT%"

"%HOMEFARM_PYTHON%" -m uvicorn main:app --port %PORT%

echo.
echo 서버가 멈췄습니다. 기록은 %APP_DATA% 에 남아 있습니다.
if not defined FARM_NOBROWSER pause
