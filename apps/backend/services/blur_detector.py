from dataclasses import dataclass

import cv2
import numpy as np


@dataclass(frozen=True)
class BlurMetrics:
    is_blurred: bool
    score: float


def compute_blur_metrics(image_bytes: bytes, threshold: float = 25.0) -> BlurMetrics:
    arr = np.frombuffer(image_bytes, dtype=np.uint8)
    img = cv2.imdecode(arr, cv2.IMREAD_COLOR)
    if img is None:
        raise ValueError("Unable to decode image bytes")

    h, w = img.shape[:2]
    longest = max(h, w)
    if longest > 800:
        scale = 800.0 / longest
        img = cv2.resize(img, (int(w * scale), int(h * scale)), interpolation=cv2.INTER_AREA)

    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    denoised = cv2.GaussianBlur(gray, (3, 3), 0)
    score = float(cv2.Laplacian(denoised, cv2.CV_64F).var())

    return BlurMetrics(is_blurred=score < threshold, score=round(score, 2))
