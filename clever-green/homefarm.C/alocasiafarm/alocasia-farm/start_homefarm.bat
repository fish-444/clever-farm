@echo off
chcp 65001 >nul
title homefarm.C 식물 기록 앱
cd /d "%~dp0"

rem homefarm.C 안에서 이 앱을 켜는 스크립트. start.bat 과 다른 점은 세 가지다.
rem   1) 기록을 앱 폴더가 아니라 homefarm.C\app_data\ 에 둔다 (farm.db, photos\)
rem   2) 로보플로우 키를 쓰지 않는다 - 분석 엔진은 데모로 뜬다
rem   3) 포트가 8456 이다 - start.bat(8123, 8234, 8345)과 동시에 켤 수 있다
rem install.bat / install.ps1 은 쓰지 않는다 (GitHub main 을 받아 와서 이 폴더의 변경이 없다).

rem 이 폴더에서 두 단계 위가 homefarm.C 다.
for %%I in ("%~dp0..\..") do set "HOMEFARM_C_ROOT=%%~fI"
set "APP_DATA=%HOMEFARM_C_ROOT%\app_data"
if not exist "%APP_DATA%" mkdir "%APP_DATA%"

set "FARM_DB=%APP_DATA%\farm.db"
set "PHOTO_DIR=%APP_DATA%\photos"
rem 복원 직전 상태(farm-backup-이전.json)도 app_data 에 남긴다.
set "FARM_SNAPSHOT_DIR=%APP_DATA%"

rem 키 없이 켠다. 이 창에 키가 이미 잡혀 있어도 여기서 비운다.
set ROBOFLOW_API_KEY=
rem 앱 폴더에 __pycache__ 를 만들지 않는다.
set PYTHONDONTWRITEBYTECODE=1

rem 파이썬: fastapi 를 설치해 둔 가상환경. 다른 것을 쓰려면 HOMEFARM_PYTHON 으로 지정.
if not defined HOMEFARM_PYTHON set "HOMEFARM_PYTHON=%USERPROFILE%\.venvs\homefarm_c\Scripts\python.exe"
if not exist "%HOMEFARM_PYTHON%" set "HOMEFARM_PYTHON=python"

rem 포트: 기본 8456. 바꾸려면 HOMEFARM_PORT 로 지정.
set PORT=8456
if defined HOMEFARM_PORT set PORT=%HOMEFARM_PORT%

if /i "%~1"=="/nobrowser" set FARM_NOBROWSER=1

echo 주소 - http://127.0.0.1:%PORT%
echo 기록 - %APP_DATA%
echo 끄려면 이 창에서 Ctrl+C 를 누르거나 창을 닫으세요.
echo.

if not defined FARM_NOBROWSER start "" /b cmd /c "timeout /t 3 >nul & start http://127.0.0.1:%PORT%"

"%HOMEFARM_PYTHON%" -m uvicorn main:app --port %PORT%

echo.
echo 서버가 멈췄습니다. 기록은 %APP_DATA% 에 남아 있습니다.
if not defined FARM_NOBROWSER pause
