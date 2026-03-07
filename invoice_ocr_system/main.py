#!/usr/bin/env python3
"""
写真・手書き注文書 OCR 処理システム（Mac版） - メインスクリプト

使い方:
  # input/ フォルダ内の全ファイルを一括処理
  python main.py

  # ファイルを直接指定
  python main.py path/to/file.pdf path/to/image.jpg

出力:
  output/result_YYYYMMDD_HHMMSS.xlsx
  output/result_YYYYMMDD_HHMMSS.csv
"""
import argparse
import logging
import sys
from dataclasses import replace as dc_replace
from datetime import datetime
from pathlib import Path
from typing import List, Tuple

from tqdm import tqdm

from src.config import Config
from src.data_extractor import DataExtractor, InvoiceData
from src.exporter import Exporter
from src.input_handler import InputHandler, SUPPORTED_IMAGE_EXTS, SUPPORTED_PDF_EXTS
from src.ocr_engine import OCREngine, OCRResult
from src.preprocessor import ImagePreprocessor
from src.validator import DataValidator, ValidationResult

SUPPORTED_EXTS = SUPPORTED_IMAGE_EXTS | SUPPORTED_PDF_EXTS


def setup_logging(log_dir: Path):
    log_dir.mkdir(exist_ok=True, parents=True)
    log_file = log_dir / f"ocr_{datetime.now().strftime('%Y%m%d_%H%M%S')}.log"
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s - %(message)s",
        handlers=[
            logging.FileHandler(log_file, encoding="utf-8"),
            logging.StreamHandler(sys.stdout),
        ],
    )


def collect_files(config: Config, explicit_files: List[str]) -> List[Path]:
    """処理対象ファイルのリストを収集する"""
    if explicit_files:
        paths = [Path(f) for f in explicit_files]
        for p in paths:
            if not p.exists():
                logging.warning(f"ファイルが見つかりません: {p}")
        return [p for p in paths if p.exists()]

    files = [
        p for p in config.INPUT_DIR.iterdir()
        if p.is_file() and p.suffix.lower() in SUPPORTED_EXTS
    ]
    files.sort(key=lambda p: p.name)
    return files


def process_file(
    file_path: Path,
    handler: InputHandler,
    preprocessor: ImagePreprocessor,
    engine: OCREngine,
    extractor: DataExtractor,
    validator: DataValidator,
) -> Tuple[InvoiceData, ValidationResult]:
    """1ファイルを処理してデータとバリデーション結果を返す"""
    # 1. 読み込み（PDF は複数ページ）
    images = handler.load(file_path)

    # 2. 全ページを前処理 + OCR し、words の Y 座標をページ間でオフセット調整して結合
    merged_text = ""
    merged_words = []
    confidences = []
    y_offset = 0

    for img in images:
        processed = preprocessor.process(img)
        page_height = processed.shape[0]  # 前処理後の画像高さ（ピクセル）
        result = engine.recognize(processed)

        if merged_text:
            merged_text += "\n"
        merged_text += result.full_text

        # words の top 座標にページ累積オフセットを加算
        # → 複数ページの words を1枚の仮想画像上のレイアウトとして扱える
        for w in result.words:
            merged_words.append(dc_replace(w, top=w.top + y_offset))

        confidences.append(result.avg_confidence)
        y_offset += page_height + 50  # ページ間に 50px の余白

    avg_confidence = sum(confidences) / len(confidences) if confidences else 0.0
    ocr_result = OCRResult(
        full_text=merged_text,
        words=merged_words,
        avg_confidence=avg_confidence,
    )

    # 3. データ抽出
    data = extractor.extract(ocr_result, source_file=file_path.name)

    # 4. バリデーション
    vr = validator.validate(data)

    return data, vr


def main():
    parser = argparse.ArgumentParser(description="写真・手書き注文書 OCR 処理システム（Mac版）")
    parser.add_argument("files", nargs="*", help="処理するファイル（省略時は input/ フォルダを使用）")
    args = parser.parse_args()

    config = Config()
    setup_logging(config.LOG_DIR)
    logger = logging.getLogger(__name__)

    target_files = collect_files(config, args.files)
    if not target_files:
        logger.error(
            f"処理対象ファイルが見つかりません。"
            f"input/ フォルダに PDF または画像ファイルを置いてください。"
        )
        sys.exit(1)

    logger.info(f"処理対象: {len(target_files)} ファイル")

    handler     = InputHandler(config)
    preprocessor = ImagePreprocessor(config)
    engine      = OCREngine(config)
    extractor   = DataExtractor(config)
    validator   = DataValidator(config)
    exporter    = Exporter(config)

    records: List[Tuple[InvoiceData, ValidationResult]] = []
    errors  = []

    for file_path in tqdm(target_files, desc="OCR処理中"):
        try:
            data, vr = process_file(
                file_path, handler, preprocessor, engine, extractor, validator
            )
            records.append((data, vr))
            status_icon = "✅" if vr.status == "OK" else ("⚠️" if vr.status == "要確認" else "❌")
            logger.info(f"{status_icon} {file_path.name} -> {vr.status}")
        except Exception as e:
            logger.error(f"❌ {file_path.name} の処理でエラーが発生しました: {e}", exc_info=True)
            errors.append(file_path.name)

    if not records:
        logger.error("処理に成功したファイルがありません。")
        sys.exit(1)

    # 出力
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    excel_path = exporter.export(records, timestamp=timestamp)

    # サマリー表示
    ok_count   = sum(1 for _, vr in records if vr.status == "OK")
    warn_count = sum(1 for _, vr in records if vr.status == "要確認")
    err_count  = sum(1 for _, vr in records if vr.status == "エラー")

    print("\n" + "=" * 50)
    print("処理完了")
    print(f"  総件数  : {len(records)}")
    print(f"  ✅ OK   : {ok_count}")
    print(f"  ⚠️ 要確認: {warn_count}")
    print(f"  ❌ エラー: {err_count}")
    if errors:
        print(f"  処理失敗: {', '.join(errors)}")
    print(f"\n出力ファイル: {excel_path}")
    print("=" * 50)


if __name__ == "__main__":
    main()
