import cv2
import numpy as np


def order_corners(points: np.ndarray) -> np.ndarray:
    center = points.mean(axis=0)
    offsets = points - center
    order = np.argsort(np.arctan2(offsets[:, 1], offsets[:, 0]))
    ordered = points[order]
    return np.roll(ordered, -int(np.argmin(ordered.sum(axis=1))), axis=0)


def plausible_wall(points, height, width):
    border = max(3, round(min(height, width) * 0.008))
    upper_bound = np.array([width - 1 - border, height - 1 - border])
    if ((points < border) | (points > upper_bound)).any():
        return False
    if cv2.pointPolygonTest(points, (width / 2, height / 2), False) < 0:
        return False
    sides = np.linalg.norm(points - np.roll(points, 1, axis=0), axis=1)
    return sides.min() >= 0.13 * min(height, width) and sides.max() / sides.min() <= 5


def wall_by_color(lab):
    height, width = lab.shape[:2]
    chroma = lab[:, :, 1:].astype(np.float32)
    center = chroma[height*44//100:height*56//100, width*44//100:width*56//100]
    reference = np.median(center, axis=(0, 1))
    distances = np.linalg.norm(chroma - reference, axis=2)
    sample_distances = distances[height*44//100:height*56//100, width*44//100:width*56//100]
    spread = float(np.percentile(sample_distances, 90))
    if spread > 8:
        return None
    threshold = np.clip(2.5 * spread, 8, 17)
    foreground = (distances <= threshold).astype(np.uint8)
    kernel_size = 2 * max(2, round(min(height, width) * .01)) + 1
    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (kernel_size, kernel_size))
    foreground = cv2.morphologyEx(foreground, cv2.MORPH_CLOSE, kernel)
    contours, _ = cv2.findContours(foreground, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    for contour in contours:
        area = cv2.contourArea(contour)
        if not .16 * height * width <= area <= .92 * height * width:
            continue
        if cv2.pointPolygonTest(contour, (width / 2, height / 2), False) < 0:
            continue
        hull = cv2.convexHull(contour)
        if area < .86 * cv2.contourArea(hull):
            continue
        polygon = cv2.approxPolyDP(hull, .015 * cv2.arcLength(hull, True), True)
        if len(polygon) != 4:
            continue
        points = polygon.reshape(4, 2).astype(np.float32)
        if not plausible_wall(points, height, width):
            continue
        # Require a narrow, mostly dissimilar band outside the whole rectangle.
        region = cv2.fillConvexPoly(np.zeros_like(foreground), polygon, 1)
        outside = (cv2.dilate(region, kernel) > 0) & (region == 0)
        if outside.any() and np.mean(distances[outside] > threshold) > .62:
            return points
    return None


def suggest_wall(image: np.ndarray) -> list[list[float]] | None:
    """Find a dominant quadrilateral on a photo of one unobstructed wall."""
    height, width = image.shape[:2]
    if min(height, width) < 32:
        return None

    scale = min(1.0, 900 / max(height, width))
    size = (round(width * scale), round(height * scale))
    if min(size) < 32:
        return None
    resized = cv2.resize(image, size, interpolation=cv2.INTER_AREA)
    height, width = resized.shape[:2]
    lab = cv2.cvtColor(resized, cv2.COLOR_BGR2LAB)
    edges = np.zeros((height, width), dtype=np.uint8)
    for channel in cv2.split(lab):
        smoothed = cv2.GaussianBlur(channel, (5, 5), 0)
        edges |= cv2.Canny(smoothed, 25, 70)

    kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (5, 5))
    closed_edges = cv2.morphologyEx(edges, cv2.MORPH_CLOSE, kernel)
    contours, _ = cv2.findContours(closed_edges, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)
    candidates = []
    image_area = height * width
    for contour in sorted(contours, key=cv2.contourArea, reverse=True):
        area = cv2.contourArea(contour)
        if area < image_area * 0.16:
            break
        if area > image_area * 0.88:
            continue
        perimeter = cv2.arcLength(contour, True)
        polygon = cv2.approxPolyDP(contour, 0.022 * perimeter, True)
        if len(polygon) != 4 or not cv2.isContourConvex(polygon):
            continue
        points = polygon.reshape(4, 2).astype(np.float32)
        if not plausible_wall(points, height, width):
            continue
        polygon_area = cv2.contourArea(polygon)
        if area / polygon_area < 0.85:
            continue
        candidates.append((polygon_area, points))

    if not candidates:
        best = wall_by_color(lab)
        if best is None:
            return None
    else:
        area, best = max(candidates, key=lambda candidate: candidate[0])
        for other_area, other in candidates:
            if other_area < area * 0.72:
                continue
            intersection, _ = cv2.intersectConvexConvex(best, other)
            if intersection / (area + other_area - intersection) < 0.8:
                best = wall_by_color(lab)
                if best is None:
                    return None
                break

    normalized = order_corners(best) / [width - 1, height - 1]
    return normalized.round(6).tolist()
