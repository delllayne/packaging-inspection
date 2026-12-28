"""Дообучение YOLO26n-seg с параметрами эксперимента v5."""

import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
os.environ.setdefault("YOLO_CONFIG_DIR", str(ROOT / "runs" / "ultralytics-config"))

from ultralytics import YOLO
from ultralytics.utils import YAML


def main():
    # Пересобираем список изображений с путями на текущем компьютере.
    subprocess.run([sys.executable, str(ROOT / "prepare_balanced_train.py")], check=True)
    settings = YAML.load(ROOT / "original/args.yaml")
    settings.pop("save_dir", None)
    settings["project"] = str(ROOT / "runs")
    settings["data"] = str(ROOT / "runs/punctures-balanced.yaml")
    model = YOLO(str(ROOT / settings.pop("model")))
    model.train(**settings)


if __name__ == "__main__":
    main()
