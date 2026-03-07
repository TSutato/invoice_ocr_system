"""
出力モジュール: 抽出データを Excel (.xlsx) と CSV (.csv) に書き出す

Excel シート構成:
  - サマリー : 注文書1件 = 1行 (会員番号、氏名、品目数、備考、ステータス)
  - 明細     : 品名・個数・金額を1行ずつ展開
  - エラーレポート: バリデーション警告/エラー一覧
"""
import csv
import logging
from datetime import datetime
from pathlib import Path
from typing import List, Tuple

import openpyxl
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from .data_extractor import InvoiceData
from .validator import ValidationResult

logger = logging.getLogger(__name__)

# ────────── カラー定義 ──────────────────────────────
_HEADER_FILL  = PatternFill("solid", fgColor="667EEA")
_OK_FILL      = PatternFill("solid", fgColor="D4EDDA")
_WARN_FILL    = PatternFill("solid", fgColor="FFF3CD")
_ERROR_FILL   = PatternFill("solid", fgColor="F8D7DA")
_HEADER_FONT  = Font(bold=True, color="FFFFFF")
_BOLD_FONT    = Font(bold=True)


class Exporter:
    def __init__(self, config):
        self.config = config

    def export(
        self,
        records: List[Tuple[InvoiceData, ValidationResult]],
        timestamp: str = None,
    ) -> Path:
        """
        Excel と CSV を生成して output/ に保存し、Excel のパスを返す。
        records: [(InvoiceData, ValidationResult), ...]
        """
        if timestamp is None:
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")

        excel_path = self.config.OUTPUT_DIR / f"result_{timestamp}.xlsx"
        csv_path   = self.config.OUTPUT_DIR / f"result_{timestamp}.csv"

        self._write_excel(records, excel_path)
        self._write_csv(records, csv_path)

        logger.info(f"Excel 出力: {excel_path}")
        logger.info(f"CSV   出力: {csv_path}")
        return excel_path

    # ──────────────────────────────────────────────────
    # Excel
    # ──────────────────────────────────────────────────

    def _write_excel(
        self,
        records: List[Tuple[InvoiceData, ValidationResult]],
        path: Path,
    ):
        wb = openpyxl.Workbook()

        ws_summary = wb.active
        ws_summary.title = "サマリー"
        ws_detail  = wb.create_sheet("明細")
        ws_errors  = wb.create_sheet("エラーレポート")

        self._fill_summary(ws_summary, records)
        self._fill_detail(ws_detail, records)
        self._fill_errors(ws_errors, records)

        wb.save(str(path))

    def _fill_summary(self, ws, records):
        headers = ["ファイル名", "会員番号", "氏名", "品目数", "備考", "OCR信頼度(%)", "ステータス"]
        self._write_header(ws, headers)

        for row_idx, (data, vr) in enumerate(records, 2):
            fill = _OK_FILL if vr.status == "OK" else (_WARN_FILL if vr.status == "要確認" else _ERROR_FILL)
            values = [
                data.source_file,
                data.member_id,
                data.name,
                len(data.items),
                data.remarks,
                round(data.ocr_confidence, 1),
                vr.status,
            ]
            for col_idx, val in enumerate(values, 1):
                cell = ws.cell(row=row_idx, column=col_idx, value=val)
                cell.fill = fill
                cell.alignment = Alignment(wrap_text=True)

        self._auto_width(ws)

    def _fill_detail(self, ws, records):
        headers = ["ファイル名", "会員番号", "氏名", "品名", "個数（税込）", "金額"]
        self._write_header(ws, headers)

        row_idx = 2
        for data, vr in records:
            if data.items:
                for item in data.items:
                    ws.cell(row=row_idx, column=1, value=data.source_file)
                    ws.cell(row=row_idx, column=2, value=data.member_id)
                    ws.cell(row=row_idx, column=3, value=data.name)
                    ws.cell(row=row_idx, column=4, value=item.product_name)
                    ws.cell(row=row_idx, column=5, value=item.quantity)
                    cell_amount = ws.cell(row=row_idx, column=6, value=item.amount)
                    cell_amount.number_format = '#,##0'
                    row_idx += 1
            else:
                # 明細なしでも会員情報だけ出力
                ws.cell(row=row_idx, column=1, value=data.source_file)
                ws.cell(row=row_idx, column=2, value=data.member_id)
                ws.cell(row=row_idx, column=3, value=data.name)
                row_idx += 1

        self._auto_width(ws)

    def _fill_errors(self, ws, records):
        headers = ["ファイル名", "レベル", "フィールド", "メッセージ"]
        self._write_header(ws, headers)

        row_idx = 2
        for data, vr in records:
            for issue in vr.issues:
                fill = _ERROR_FILL if issue.level == "ERROR" else _WARN_FILL
                vals = [data.source_file, issue.level, issue.field, issue.message]
                for col_idx, val in enumerate(vals, 1):
                    cell = ws.cell(row=row_idx, column=col_idx, value=val)
                    cell.fill = fill
                row_idx += 1

        self._auto_width(ws)

    @staticmethod
    def _write_header(ws, headers: list):
        for col_idx, header in enumerate(headers, 1):
            cell = ws.cell(row=1, column=col_idx, value=header)
            cell.font  = _HEADER_FONT
            cell.fill  = _HEADER_FILL
            cell.alignment = Alignment(horizontal="center")
        ws.freeze_panes = "A2"

    @staticmethod
    def _auto_width(ws, max_width: int = 50):
        for col in ws.columns:
            max_len = max((len(str(c.value)) if c.value else 0) for c in col)
            ws.column_dimensions[get_column_letter(col[0].column)].width = min(max_len + 4, max_width)

    # ──────────────────────────────────────────────────
    # CSV (明細のみ)
    # ──────────────────────────────────────────────────

    def _write_csv(
        self,
        records: List[Tuple[InvoiceData, ValidationResult]],
        path: Path,
    ):
        headers = ["ファイル名", "会員番号", "氏名", "品名", "個数（税込）", "金額", "備考", "ステータス"]
        with open(path, "w", newline="", encoding="utf-8-sig") as f:
            writer = csv.writer(f)
            writer.writerow(headers)
            for data, vr in records:
                if data.items:
                    for item in data.items:
                        writer.writerow([
                            data.source_file,
                            data.member_id,
                            data.name,
                            item.product_name,
                            item.quantity if item.quantity is not None else "",
                            item.amount   if item.amount   is not None else "",
                            data.remarks,
                            vr.status,
                        ])
                else:
                    writer.writerow([
                        data.source_file,
                        data.member_id,
                        data.name,
                        "", "", "",
                        data.remarks,
                        vr.status,
                    ])
