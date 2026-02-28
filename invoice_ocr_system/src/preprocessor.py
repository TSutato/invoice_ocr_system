"""
画像前処理モジュール: OCR精度を高めるための各種処理を行う
"""
import logging
from typing import Optional

import cv2
import numpy as np

logger = logging.getLogger(__name__)


class ImagePreprocessor:
    def __init__(self, config):
        self.config = config

    def process(self, image: np.ndarray) -> np.ndarray:
        """
        前処理パイプラインを適用して処理済み画像を返す。
        手書き文字向けに調整。
        """
        img = image.copy()

        # 1. 低解像度画像を拡大（OCR精度向上）
        img = self._upscale_if_needed(img)

        # 2. グレースケール変換
        img = self._to_gray(img)

        # 3. ノイズ除去（エッジ保持フィルタ）
        img = self._denoise(img)

        # 4. コントラスト強調
        img = self._enhance_contrast(img)

        # 5. 傾き補正
        img = self._deskew(img)

        # 6. 二値化（適応的閾値）
        img = self._binarize(img)

        # 7. モルフォロジー処理（かすれ・途切れを補完）
        img = self._morphological_enhance(img)

        return img

    def _to_gray(self, img: np.ndarray) -> np.ndarray:
        if len(img.shape) == 3:
            return cv2.cvtColor(img, cv2.COLOR_RGB2GRAY)
        return img

    def _upscale_if_needed(self, img: np.ndarray) -> np.ndarray:
        """画像幅が1000px未満なら2倍に拡大してOCR精度を向上"""
        h, w = img.shape[:2]
        if w < 1000:
            img = cv2.resize(img, (w * 2, h * 2), interpolation=cv2.INTER_CUBIC)
            logger.debug(f"  画像拡大: {w}x{h} → {w*2}x{h*2}")
        return img

    def _denoise(self, img: np.ndarray) -> np.ndarray:
        # バイラテラルフィルタ: エッジ(文字輪郭)を保持しながらノイズ除去
        return cv2.bilateralFilter(img, d=9, sigmaColor=75, sigmaSpace=75)

    def _enhance_contrast(self, img: np.ndarray) -> np.ndarray:
        # CLAHE でローカルコントラスト強調（clipLimit を強化）
        clahe = cv2.createCLAHE(clipLimit=3.0, tileGridSize=(8, 8))
        return clahe.apply(img)

    def _deskew(self, img: np.ndarray) -> np.ndarray:
        """画像の傾きを検出して補正する"""
        try:
            coords = np.column_stack(np.where(img < 128))
            if len(coords) < 10:
                return img
            angle = cv2.minAreaRect(coords)[-1]
            if angle < -45:
                angle = -(90 + angle)
            else:
                angle = -angle
            if abs(angle) < 0.5:
                return img
            (h, w) = img.shape
            center = (w // 2, h // 2)
            M = cv2.getRotationMatrix2D(center, angle, 1.0)
            rotated = cv2.warpAffine(
                img, M, (w, h),
                flags=cv2.INTER_CUBIC,
                borderMode=cv2.BORDER_REPLICATE,
            )
            logger.debug(f"  傾き補正: {angle:.2f}°")
            return rotated
        except Exception:
            return img

    def _binarize(self, img: np.ndarray) -> np.ndarray:
        # 適応的閾値二値化（手書き文字に強い）
        # blockSize を細かく、C を下げて薄い文字も黒と判定しやすくする
        return cv2.adaptiveThreshold(
            img, 255,
            cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
            cv2.THRESH_BINARY,
            blockSize=21,
            C=7,
        )

    def _morphological_enhance(self, img: np.ndarray) -> np.ndarray:
        """手書き文字のかすれ・途切れをクロージング処理で補完"""
        kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (2, 2))
        return cv2.morphologyEx(img, cv2.MORPH_CLOSE, kernel)
