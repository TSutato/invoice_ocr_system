"""
OCRエンジン: Tesseract を使って画像からテキストと位置情報を取得する
"""
import logging
from dataclasses import dataclass, field
from typing import List

import numpy as np
import pytesseract
from PIL import Image

logger = logging.getLogger(__name__)


@dataclass
class Word:
    """認識された単語と位置・信頼度"""
    text: str
    left: int
    top: int
    width: int
    height: int
    conf: float

    @property
    def right(self) -> int:
        return self.left + self.width

    @property
    def bottom(self) -> int:
        return self.top + self.height

    @property
    def cx(self) -> float:
        return self.left + self.width / 2

    @property
    def cy(self) -> float:
        return self.top + self.height / 2


@dataclass
class OCRResult:
    """1ページ分のOCR結果"""
    full_text: str
    words: List[Word] = field(default_factory=list)
    avg_confidence: float = 0.0


class OCREngine:
    def __init__(self, config):
        self.config = config
        pytesseract.pytesseract.tesseract_cmd = config.TESSERACT_CMD

    def recognize(self, image: np.ndarray) -> OCRResult:
        """
        前処理済み画像からテキストと単語位置情報を取得する。
        PSM 6: 均一なテキストブロックとして解析（帳票向け）
        PSM 11: スパーステキスト（フォームの散在したラベル向け）
        2種類実行してより多くの情報を取得する。
        """
        pil_img = Image.fromarray(image)
        lang = self.config.TESSERACT_LANG

        # --- フルテキスト取得 (PSM 6 + LSTM エンジン) ---
        full_text = pytesseract.image_to_string(
            pil_img, lang=lang, config="--psm 6 --oem 1"
        )

        # --- 単語ごとの位置・信頼度取得 (PSM 6 + LSTM) ---
        words = self._extract_words(pil_img, lang, psm=6)

        # 信頼度が低い場合は PSM 3 → PSM 11 の順で再試行
        avg_conf = self._avg_conf(words)
        if avg_conf < 60:
            logger.debug("  信頼度が低いため PSM 3 で再試行")
            words_auto = self._extract_words(pil_img, lang, psm=3)
            conf_auto = self._avg_conf(words_auto)
            if conf_auto > avg_conf:
                words = words_auto
                full_text = pytesseract.image_to_string(
                    pil_img, lang=lang, config="--psm 3 --oem 1"
                )
                avg_conf = conf_auto

        if avg_conf < 60:
            logger.debug("  信頼度が低いため PSM 11 で再試行")
            words_sparse = self._extract_words(pil_img, lang, psm=11)
            conf_sparse = self._avg_conf(words_sparse)
            if conf_sparse > avg_conf:
                words = words_sparse
                full_text = pytesseract.image_to_string(
                    pil_img, lang=lang, config="--psm 11 --oem 1"
                )
                avg_conf = conf_sparse

        logger.debug(f"  OCR 完了 | 単語数={len(words)} | 平均信頼度={avg_conf:.1f}%")
        return OCRResult(full_text=full_text, words=words, avg_confidence=avg_conf)

    def _extract_words(self, pil_img: Image.Image, lang: str, psm: int) -> List[Word]:
        data = pytesseract.image_to_data(
            pil_img, lang=lang,
            config=f"--psm {psm} --oem 1",
            output_type=pytesseract.Output.DICT,
        )
        words = []
        for i, text in enumerate(data["text"]):
            text = text.strip()
            if not text:
                continue
            conf = float(data["conf"][i])
            if conf < 0:
                continue
            words.append(Word(
                text=text,
                left=data["left"][i],
                top=data["top"][i],
                width=data["width"][i],
                height=data["height"][i],
                conf=conf,
            ))
        return words

    @staticmethod
    def _avg_conf(words: List[Word]) -> float:
        if not words:
            return 0.0
        return sum(w.conf for w in words) / len(words)
