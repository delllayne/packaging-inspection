import zipfile
from pathlib import Path


ROOT = Path(__file__).resolve().parent
OUTPUT = ROOT / "deliverables"
FILES = (
    "main.py", "wall_detection.py", "test_inspection.py", "Start.ps1", "Dockerfile",
    ".dockerignore", ".gitignore", "requirements.txt", "README.md", "package_release.py",
    "models/best.pt", "models/best.json", "static/index.html", "static/style.css", "static/app.js",
    "static/parcel-demo.webp",
)


def build():
    paths = [ROOT / name for name in FILES]
    for path in paths:
        if not path.is_file():
            raise FileNotFoundError(path)

    OUTPUT.mkdir(exist_ok=True)
    target = OUTPUT / "packaging-inspection.zip"
    temporary = target.with_suffix(".zip.tmp")
    with zipfile.ZipFile(temporary, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=5) as archive:
        for path in paths:
            archive.write(path, "packaging-inspection/" + path.relative_to(ROOT).as_posix())
    with zipfile.ZipFile(temporary) as archive:
        if archive.testzip() is not None or len(archive.namelist()) != len(paths):
            raise RuntimeError("Архив не прошёл проверку целостности.")
    temporary.replace(target)
    print(f"{target.name}: {target.stat().st_size / 2**20:.1f} МБ, {len(paths)} файлов")


if __name__ == "__main__":
    build()
