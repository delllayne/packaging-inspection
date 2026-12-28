import argparse
import csv
import json
from pathlib import Path


ROOT = Path(__file__).resolve().parent


def main():
    parser = argparse.ArgumentParser(description="Подготовить список train с повтором фото с пробоинами")
    parser.add_argument("--dataset", type=Path, default=ROOT / "dataset" / "punctures")
    parser.add_argument("--output", type=Path, default=ROOT / "runs" / "punctures-balanced.yaml")
    args = parser.parse_args()
    data = args.dataset.resolve()
    output = args.output.resolve()
    train_list = output.with_name(f"{output.stem}-train.txt")
    with (data / "manifest.csv").open(newline="", encoding="utf-8-sig") as file:
        rows = [row for row in csv.DictReader(file) if row["split"] == "train"]
    training = [data / row["image"] for row in rows]
    additional = [data / row["image"] for row in rows if int(row["instances"]) > 0]
    if not training or not additional or not all(path.is_file() for path in training):
        raise ValueError("Проверьте изображения и файлы разбиения train")
    output.parent.mkdir(parents=True, exist_ok=True)
    train_list.write_text("\n".join(path.as_posix() for path in training + additional) + "\n",
                          encoding="utf-8")
    config = {
        "path": data.as_posix(),
        "train": train_list.as_posix(),
        "val": "images/val",
        "test": "images/test",
        "names": {0: "puncture"},
    }
    output.write_text(json.dumps(config, indent=2) + "\n", encoding="utf-8")
    print(f"{len(training)} unique training photos, {len(training) + len(additional)} views per epoch")


if __name__ == "__main__":
    main()
