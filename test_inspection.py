import json
import unittest
from io import BytesIO
from threading import Lock
from types import SimpleNamespace

import cv2
import numpy as np
from fastapi import HTTPException, UploadFile

from main import automatic_masks, inspect_wall, wall_suggestion, wall_transform
from wall_detection import order_corners, wall_by_color


class InspectionTests(unittest.TestCase):
    def test_perspective_and_overlapping_contours(self):
        image = np.full((500, 800, 3), 130, dtype=np.uint8)
        corners = np.float32([[65, 50], [750, 120], [695, 475], [125, 435]])
        projection = cv2.getPerspectiveTransform(np.float32([[0, 0], [1, 0], [1, 1], [0, 1]]), corners)
        contours = np.float32([
            [[0.2, 0.2], [0.4, 0.2], [0.4, 0.4], [0.2, 0.4]],
            [[0.3, 0.3], [0.5, 0.3], [0.5, 0.5], [0.3, 0.5]],
        ])
        scale = np.float32([799, 499])
        request = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(model=None)))
        details = {
            "corners": (corners / scale).tolist(),
            "contours": (cv2.perspectiveTransform(contours.reshape(1, -1, 2), projection)
                         .reshape(2, 4, 2) / scale).tolist(),
        }
        result = inspect_wall(request, photo_upload(image), json.dumps(details))
        self.assertEqual(result.puncture_count, 2)
        self.assertAlmostEqual(result.damaged_percent, 7, delta=0.15)

    def test_automatic_masks_respect_selected_wall_and_crop_origin(self):
        image = np.zeros((600, 900, 3), dtype=np.uint8)
        corners = np.float32([[200, 150], [700, 150], [700, 450], [200, 450]])
        transform, size = wall_transform(corners)

        class FakeModel:
            overrides = {"imgsz": 512}

            def predict(self, crop, **kwargs):
                inside = np.zeros(crop.shape[:2], dtype=np.uint8)
                inside[100:160, 140:240] = 1
                outside = np.zeros_like(inside)
                outside[:30, :30] = 1
                data = SimpleNamespace(cpu=lambda: SimpleNamespace(numpy=lambda: [inside, outside]))
                return [SimpleNamespace(masks=SimpleNamespace(data=data))]

        masks = list(automatic_masks(image, FakeModel(), Lock(), corners, transform, size))
        self.assertEqual(len(masks), 1)
        self.assertAlmostEqual(masks[0].mean() * 100, 4, delta=0.15)

        state = SimpleNamespace(model=FakeModel(), model_lock=Lock())
        request = SimpleNamespace(app=SimpleNamespace(state=state))
        details = {"corners": (corners / [899, 599]).tolist(), "mode": "auto"}
        automatic = inspect_wall(request, photo_upload(image), json.dumps(details))
        details["mode"] = "review"
        details["detection_key"] = automatic.detection_key
        reviewed = inspect_wall(request, photo_upload(image), json.dumps(details))
        self.assertEqual(automatic.puncture_count, 1)
        self.assertEqual(len(automatic.detections), 1)
        self.assertEqual(automatic.damaged_percent, reviewed.damaged_percent)

        details["excluded_detections"] = [0]
        empty = inspect_wall(request, photo_upload(image), json.dumps(details))
        self.assertEqual((empty.puncture_count, empty.damaged_percent), (0, 0))
        details["contours"] = [[[0.5, 0.5], [0.55, 0.5], [0.55, 0.55], [0.5, 0.55]]]
        corrected = inspect_wall(request, photo_upload(image), json.dumps(details))
        self.assertEqual(corrected.puncture_count, 1)
        self.assertGreater(corrected.damaged_percent, 0)
        self.assertLess(corrected.damaged_percent, automatic.damaged_percent)

    def test_suggestion_abstains_on_uniform_image(self):
        image = np.full((400, 600, 3), 100, dtype=np.uint8)
        self.assertIsNone(wall_suggestion(photo_upload(image)).corners)

    def test_wall_can_be_found_by_color_on_textured_background(self):
        rng = np.random.default_rng(42)
        gray = rng.integers(80, 175, (40, 60), dtype=np.uint8)
        gray = cv2.resize(gray, (600, 400), interpolation=cv2.INTER_NEAREST)
        image = cv2.cvtColor(gray, cv2.COLOR_GRAY2BGR)
        expected = np.int32([[205, 40], [425, 43], [435, 355], [195, 352]])
        cv2.fillConvexPoly(image, expected, (103, 140, 177))
        wall = wall_by_color(cv2.cvtColor(image, cv2.COLOR_BGR2LAB))
        self.assertIsNotNone(wall)
        np.testing.assert_allclose(order_corners(wall), expected, atol=6)

    def test_suggestion_explains_fully_transparent_input(self):
        image = np.zeros((400, 600, 4), dtype=np.uint8)
        with self.assertRaises(HTTPException) as rejection:
            wall_suggestion(photo_upload(image))
        self.assertEqual(rejection.exception.status_code, 415)
        self.assertIn("прозрачное", rejection.exception.detail)


def photo_upload(image):
    _, encoded = cv2.imencode(".png", image)
    return UploadFile(BytesIO(encoded.tobytes()), filename="wall.png")


if __name__ == "__main__":
    unittest.main()
