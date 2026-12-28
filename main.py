import base64
import hashlib
import logging
import os
from contextlib import asynccontextmanager
from io import BytesIO
from pathlib import Path
from threading import Lock
from typing import Annotated, Literal

import cv2
import numpy as np
from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from PIL import Image, ImageOps, UnidentifiedImageError
from pydantic import BaseModel, Field, ValidationError

from wall_detection import suggest_wall


ROOT = Path(__file__).resolve().parent
MAX_UPLOAD_BYTES = 16 * 1024 * 1024
MAX_IMAGE_PIXELS = 24_000_000
logger = logging.getLogger(__name__)
Coordinate = Annotated[float, Field(ge=0, le=1, allow_inf_nan=False)]
Point = tuple[Coordinate, Coordinate]
Polygon = Annotated[list[Point], Field(min_length=3, max_length=400)]


class Inspection(BaseModel):
    corners: Annotated[list[Point], Field(min_length=4, max_length=4)]
    mode: Literal["manual", "auto", "review"] = "manual"
    contours: Annotated[list[Polygon], Field(max_length=100)] = Field(default_factory=list)
    excluded_detections: Annotated[list[Annotated[int, Field(ge=0, lt=100)]], Field(max_length=100)] = Field(default_factory=list)
    detection_key: Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")] | None = None


class InspectionResult(BaseModel):
    mode: Literal["manual", "auto", "review"]
    puncture_count: int
    damaged_percent: float
    preview: str
    detections: list[list[Point]] = Field(default_factory=list)
    detection_key: str | None = None


class WallSuggestion(BaseModel):
    corners: list[Point] | None


class PunctureSettings(BaseModel):
    imgsz: Annotated[int, Field(ge=320, le=1280)]
    conf: Annotated[float, Field(gt=0, lt=1)]


def apply_puncture_settings(model, weights: Path) -> None:
    config = weights.with_suffix(".json")
    if config.is_file():
        settings = PunctureSettings.model_validate_json(config.read_text(encoding="utf-8-sig"))
        model.overrides.update(settings.model_dump())


def load_puncture_model():
    configured = os.environ.get("PUNCTURE_WEIGHTS")
    weights = Path(configured) if configured else ROOT / "models" / "best.pt"
    if not weights.is_file():
        if configured:
            raise FileNotFoundError(weights)
        return None
    os.environ.setdefault("YOLO_CONFIG_DIR", str(ROOT / ".cache" / "ultralytics"))
    from ultralytics import YOLO

    model = YOLO(str(weights))
    if model.task != "segment" or len(model.names) != 1:
        raise RuntimeError("Укажите веса сегментации YOLO с одним классом пробоин.")
    apply_puncture_settings(model, weights)
    return model


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.model_lock = Lock()
    app.state.model = load_puncture_model()
    if app.state.model is None:
        logger.info("Веса для пробоин отсутствуют. Доступна ручная разметка пробоин.")
    yield


app = FastAPI(title="Осмотр упаковки", lifespan=lifespan)
app.mount("/static", StaticFiles(directory=ROOT / "static"), name="static")


@app.get("/", include_in_schema=False)
def home():
    return FileResponse(ROOT / "static" / "index.html")


@app.get("/api/status")
def status(request: Request):
    return {"automatic_available": request.app.state.model is not None}


def decode_image(data: bytes) -> np.ndarray:
    try:
        with Image.open(BytesIO(data), formats=["JPEG", "PNG", "WEBP"]) as image:
            if image.width * image.height > MAX_IMAGE_PIXELS:
                raise HTTPException(413, "Разрешение снимка превышает 24 мегапикселя.")
            if "A" in image.getbands() or "transparency" in image.info:
                alpha = image.convert("RGBA").getchannel("A")
                if alpha.getextrema()[1] == 0:
                    raise HTTPException(415, "Изображение полностью прозрачное. Скопируйте само фото ещё раз.")
            image = ImageOps.exif_transpose(image).convert("RGB")
            return cv2.cvtColor(np.asarray(image), cv2.COLOR_RGB2BGR)
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as error:
        raise HTTPException(415, "Загрузите корректное изображение JPEG, PNG или WebP.") from error


def read_photo(upload: UploadFile) -> np.ndarray:
    data = upload.file.read(MAX_UPLOAD_BYTES + 1)
    if len(data) > MAX_UPLOAD_BYTES:
        raise HTTPException(413, "Размер файла превышает 16 МБ.")
    return decode_image(data)


@app.post("/api/wall-suggestion")
def wall_suggestion(
    file: Annotated[UploadFile, File(description="JPEG, PNG или WebP")],
) -> WallSuggestion:
    return WallSuggestion(corners=suggest_wall(read_photo(file)))


def wall_transform(corners: np.ndarray) -> tuple[np.ndarray, tuple[int, int]]:
    if not cv2.isContourConvex(corners) or cv2.contourArea(corners, oriented=True) < 64:
        raise HTTPException(422, "Отметьте четыре угла стенки по часовой стрелке.")

    top, right, bottom, left = np.linalg.norm(corners - np.roll(corners, -1, axis=0), axis=1)
    width, height = (top + bottom) / 2, (left + right) / 2
    scale = 1024 / max(width, height)
    size = (max(128, round(width * scale)), max(128, round(height * scale)))
    w, h = size
    target = np.float32([[0, 0], [w - 1, 0], [w - 1, h - 1], [0, h - 1]])
    return cv2.getPerspectiveTransform(corners, target), size


def manual_masks(contours, corners, image_scale, transform, size):
    for outline in contours:
        polygon = np.asarray(outline, dtype=np.float32) * image_scale
        if any(cv2.pointPolygonTest(corners, tuple(map(float, p)), True) < -0.5 for p in polygon):
            raise HTTPException(422, "Контур пробоины должен находиться внутри стенки.")
        rectified = cv2.perspectiveTransform(polygon[None], transform)[0]
        if cv2.contourArea(rectified) < 1:
            raise HTTPException(422, "Обведите пробоину точками по её контуру.")
        mask = np.zeros(size[::-1], dtype=np.uint8)
        cv2.fillPoly(mask, [np.rint(rectified * 16).astype(np.int32)], 1, shift=4)
        yield mask


def automatic_masks(image, model, model_lock, corners, transform, size):
    height, width = image.shape[:2]
    x, y, w, h = cv2.boundingRect(corners)
    padding = round(0.08 * max(w, h))
    left, top = max(x - padding, 0), max(y - padding, 0)
    right, bottom = min(x + w + padding, width), min(y + h + padding, height)
    crop = image[top:bottom, left:right]
    wall = np.zeros(crop.shape[:2], dtype=np.uint8)
    cv2.fillConvexPoly(wall, np.rint(corners - [left, top]).astype(np.int32), 1)
    crop_transform = transform @ np.float64([[1, 0, left], [0, 1, top], [0, 0, 1]])
    with model_lock:
        result = model.predict(
            crop, retina_masks=True, imgsz=model.overrides.get("imgsz", 640),
            conf=model.overrides.get("conf", 0.25), max_det=100, verbose=False,
        )[0]
        if result.masks is None:
            return
        masks = result.masks.data.cpu().numpy()
    for mask in masks:
        mask = mask.astype(np.uint8)
        clipped = np.bitwise_and(mask, wall)
        if clipped.sum() * 2 >= mask.sum():
            yield cv2.warpPerspective(clipped, crop_transform, size, flags=cv2.INTER_NEAREST)


def display_outline(mask, inverse_transform, image_scale):
    borders, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    largest = max(borders, key=cv2.contourArea)
    outline = cv2.approxPolyDP(largest, 2, closed=True)
    points = cv2.perspectiveTransform(outline.astype(np.float32), inverse_transform)
    return np.clip(points[:, 0] / image_scale, 0, 1).tolist()


@app.post("/api/inspections")
def inspect_wall(
    request: Request,
    file: Annotated[UploadFile, File(description="JPEG, PNG или WebP")],
    inspection: Annotated[str, Form(description="JSON: corners, mode, contours. Координаты от 0 до 1.")],
) -> InspectionResult:
    try:
        details = Inspection.model_validate_json(inspection)
    except ValidationError as error:
        raise HTTPException(422, "Проверьте координаты углов и контуров.") from error
    model = request.app.state.model
    if details.mode != "manual" and model is None:
        raise HTTPException(503, "Модель сегментации пока не подключена.")

    image = read_photo(file)
    image_scale = np.float32([image.shape[1] - 1, image.shape[0] - 1])
    corners = np.asarray(details.corners, dtype=np.float32) * image_scale
    transform, size = wall_transform(corners)
    preview = cv2.warpPerspective(image, transform, size)

    combined = np.zeros(size[::-1], dtype=np.uint8)
    puncture_count = 0
    detections = []
    detection_key = None
    if details.mode != "manual":
        inverse_transform = np.linalg.inv(transform)
        excluded = set(details.excluded_detections) if details.mode == "review" else set()
        checksum = hashlib.sha256(corners.tobytes())
        for mask in automatic_masks(image, model, request.app.state.model_lock, corners, transform, size):
            if not mask.any():
                continue
            index = len(detections)
            detections.append(display_outline(mask, inverse_transform, image_scale))
            checksum.update(mask.tobytes())
            if index not in excluded:
                np.bitwise_or(combined, mask, out=combined)
                puncture_count += 1
        detection_key = checksum.hexdigest()
        if details.mode == "review" and (detection_key != details.detection_key
                                         or excluded.difference(range(len(detections)))):
            raise HTTPException(422, "Разметка изменилась. Выполните автоматический расчёт ещё раз.")
    if details.mode != "auto":
        for mask in manual_masks(details.contours, corners, image_scale, transform, size):
            np.bitwise_or(combined, mask, out=combined)
            puncture_count += 1

    marked = combined.astype(bool)
    preview[marked] = np.rint(preview[marked] * 0.48 + np.array([56, 95, 250]) * 0.52)
    outlines, _ = cv2.findContours(combined, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)
    cv2.drawContours(preview, outlines, -1, (46, 71, 255), 2)
    _, jpeg = cv2.imencode(".jpg", preview)
    return InspectionResult(
        mode=details.mode,
        puncture_count=puncture_count,
        damaged_percent=round(100 * combined.mean(), 4),
        preview="data:image/jpeg;base64," + base64.b64encode(jpeg).decode("ascii"),
        detections=detections,
        detection_key=detection_key,
    )
