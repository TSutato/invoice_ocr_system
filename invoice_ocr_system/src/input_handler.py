"""
入力ハンドラー: PDF・画像ファイルを読み込みnumpy配列に変換する
"""
import logging
from pathlib import Path
from typing import List

import numpy as np
from PIL import Image

logger = logging.getLogger(__name__)

SUPPORTED_IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".bmp", ".tiff", ".tif"}
SUPPORTED_PDF_EXTS   = {".pdf"}


class InputHandler:
    def __init__(self, config):
        self.config = config

    def load(self, file_path: Path) -> List[np.ndarray]:
        """
        PDF または画像ファイルを読み込んで numpy 配列のリストを返す。
        PDF の場合はページごとに1要素。
        """
        ext = file_path.suffix.lower()

        if ext in SUPPORTED_PDF_EXTS:
            return self._load_pdf(file_path)
        elif ext in SUPPORTED_IMAGE_EXTS:
            return self._load_image(file_path)
        else:
            raise ValueError(f"未対応のファイル形式です: {ext}")

    def _load_pdf(self, pdf_path: Path) -> List[np.ndarray]:
        """PDF を DPI 指定で画像に変換して返す"""
        try:
            from pdf2image import convert_from_path
        except ImportError:
            raise ImportError("pdf2image をインストールしてください: pip install pdf2image")

        logger.info(f"PDF 読み込み: {pdf_path.name} (DPI={self.config.IMAGE_DPI})")
        pil_images = convert_from_path(str(pdf_path), dpi=self.config.IMAGE_DPI)
        images = [np.array(img.convert("RGB")) for img in pil_images]
        logger.info(f"  -> {len(images)} ページ")
        return images

    def _load_image(self, img_path: Path) -> List[np.ndarray]:
        """画像ファイルを読み込んで返す（1要素のリスト）"""
        logger.info(f"画像読み込み: {img_path.name}")
        img = Image.open(img_path).convert("RGB")
        return [np.array(img)]
