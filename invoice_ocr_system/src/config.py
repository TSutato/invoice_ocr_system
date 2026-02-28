"""
設定管理モジュール
"""
import os
from pathlib import Path
from dotenv import load_dotenv

load_dotenv()

class Config:
    # ディレクトリ設定
    BASE_DIR = Path(__file__).parent.parent
    INPUT_DIR  = BASE_DIR / "input"
    OUTPUT_DIR = BASE_DIR / "output"
    TEMP_DIR   = BASE_DIR / "temp"
    LOG_DIR    = BASE_DIR / "logs"

    # Tesseract設定
    # 環境変数 > Apple Silicon Homebrew > Intel Homebrew > Linux > フォールバック の順で解決
    _tesseract_candidates = [
        "/opt/homebrew/bin/tesseract",  # macOS Apple Silicon (Homebrew)
        "/usr/local/bin/tesseract",     # macOS Intel (Homebrew)
        "/usr/bin/tesseract",           # Linux
    ]
    TESSERACT_CMD = os.getenv("TESSERACT_CMD") or next(
        (p for p in _tesseract_candidates if Path(p).exists()), "tesseract"
    )
    TESSERACT_LANG = "jpn+eng"

    # 画像処理設定
    IMAGE_DPI = 300

    # 対象フィールド
    TARGET_FIELDS = [
        "会員番号",
        "氏名",
        "品名",
        "金額",
        "個数",
        "備考",
    ]

    # 最大明細行数
    MAX_ITEM_ROWS = 20

    def __init__(self):
        for d in [self.INPUT_DIR, self.OUTPUT_DIR, self.TEMP_DIR, self.LOG_DIR]:
            d.mkdir(exist_ok=True, parents=True)
