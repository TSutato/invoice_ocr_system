"""
バリデーションモジュール: 抽出データの妥当性をチェックする
"""
import logging
from dataclasses import dataclass, field
from typing import List

from .data_extractor import InvoiceData

logger = logging.getLogger(__name__)

# エラーレベル定義
LEVEL_ERROR   = "ERROR"   # 必須項目欠損 → 要手動確認
LEVEL_WARNING = "WARNING" # 疑わしいが処理は継続
LEVEL_INFO    = "INFO"    # 参考情報


@dataclass
class ValidationIssue:
    level: str
    field: str
    message: str


@dataclass
class ValidationResult:
    is_valid: bool
    issues: List[ValidationIssue] = field(default_factory=list)
    status: str = "OK"  # "OK" | "要確認" | "エラー"

    def add(self, level: str, field_name: str, message: str):
        self.issues.append(ValidationIssue(level=level, field=field_name, message=message))
        if level == LEVEL_ERROR:
            self.is_valid = False
            self.status = "エラー"
        elif level == LEVEL_WARNING and self.status == "OK":
            self.status = "要確認"


class DataValidator:
    def __init__(self, config):
        self.config = config

    def validate(self, data: InvoiceData) -> ValidationResult:
        result = ValidationResult(is_valid=True, status="OK")

        self._check_required_fields(data, result)
        self._check_items(data, result)
        self._check_ocr_confidence(data, result)

        logger.info(
            f"バリデーション: {result.status} "
            f"(エラー={sum(1 for i in result.issues if i.level==LEVEL_ERROR)}, "
            f"警告={sum(1 for i in result.issues if i.level==LEVEL_WARNING)})"
        )
        return result

    def _check_required_fields(self, data: InvoiceData, result: ValidationResult):
        if not data.member_id:
            result.add(LEVEL_ERROR, "会員番号", "会員番号が取得できませんでした")
        if not data.name:
            result.add(LEVEL_WARNING, "氏名", "氏名が取得できませんでした")

    def _check_items(self, data: InvoiceData, result: ValidationResult):
        if not data.items:
            result.add(LEVEL_WARNING, "明細", "明細データが取得できませんでした")
            return

        for i, item in enumerate(data.items, 1):
            if not item.product_name:
                result.add(LEVEL_WARNING, f"明細[{i}].品名", "品名が空です")
            if item.quantity is not None and item.quantity <= 0:
                result.add(LEVEL_WARNING, f"明細[{i}].個数", f"個数が異常値です: {item.quantity}")
            if item.amount is not None and item.amount < 0:
                result.add(LEVEL_WARNING, f"明細[{i}].金額", f"金額が負の値です: {item.amount}")

    def _check_ocr_confidence(self, data: InvoiceData, result: ValidationResult):
        if data.ocr_confidence < 40:
            result.add(
                LEVEL_ERROR, "OCR信頼度",
                f"OCR信頼度が低すぎます ({data.ocr_confidence:.1f}%). 手動確認を推奨します。"
            )
        elif data.ocr_confidence < 65:
            result.add(
                LEVEL_WARNING, "OCR信頼度",
                f"OCR信頼度がやや低めです ({data.ocr_confidence:.1f}%). 結果を確認してください。"
            )
