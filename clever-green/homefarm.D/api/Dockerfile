# Registration-release scan server (plant finder + shape step). Build from the STAGING folder made by
# deploy/cloudrun/stage.py, not from the repo:   docker build -t clever-green-scan:reg <staging>
# The staging folder holds only: app/ (api code + two phone_analysis modules), models/ (weights + manifest), this file.
# No keys, no .env files, no data. Python 3.13.3 = the version the server was tested with.
FROM python:3.13.3-slim

# libgl1 / libglib2.0-0: opencv-python (the tested wheel, pulled in by ultralytics) needs them on a slim image.
RUN apt-get update && apt-get install -y --no-install-recommends libgl1 libglib2.0-0 \
    && rm -rf /var/lib/apt/lists/* && useradd --create-home --uid 10001 scan

WORKDIR /app
COPY app/api/requirements-reg.txt /app/api/requirements-reg.txt
RUN pip install --no-cache-dir -r /app/api/requirements-reg.txt --extra-index-url https://download.pytorch.org/whl/cpu

# Weights before code: a code change rebuilds only the small last layer. A new finder = a new folder + manifest here.
COPY models/ /models/
COPY app/ /app/

# Load from the files in the image only: no model hub, no font / settings download at start.
ENV CG_MODELS_DIR=/models HOMEFARM_C_PATH=/app/c CG_SCAN_ENGINE=real CG_RELEASE=registration \
    SCAN_FINDER=plant_finder SCAN_LEAF_COUNT=off CG_SHAPES_PRELOAD=block CG_HOST=0.0.0.0 PORT=8080 \
    HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 YOLO_OFFLINE=1 YOLO_CONFIG_DIR=/tmp/ultralytics \
    PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
USER scan
EXPOSE 8080
CMD ["python", "api/run_server.py"]
