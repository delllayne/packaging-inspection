FROM python:3.12-slim-bookworm

WORKDIR /app
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 YOLO_CONFIG_DIR=/tmp/ultralytics OMP_NUM_THREADS=2 PORT=8000

RUN apt-get update && apt-get install -y --no-install-recommends libgl1 libglib2.0-0 \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt ./
RUN pip install --no-cache-dir --index-url https://download.pytorch.org/whl/cpu torch torchvision \
    && pip install --no-cache-dir -r requirements.txt

COPY main.py wall_detection.py ./
COPY static ./static
COPY models/best.pt models/best.json ./models/

ENV PUNCTURE_WEIGHTS=/app/models/best.pt
USER 10001:10001
EXPOSE 8000
HEALTHCHECK --start-period=45s --interval=30s --timeout=5s CMD python -c "import json, os, urllib.request; r = urllib.request.urlopen('http://127.0.0.1:' + os.environ['PORT'] + '/api/status', timeout=3); raise SystemExit(not json.load(r)['automatic_available'])"
CMD ["sh", "-c", "exec python -m uvicorn main:app --host 0.0.0.0 --port \"$PORT\""]
