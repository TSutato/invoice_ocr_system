"""
データ抽出モジュール: OCR結果から対象フィールドを抽出・構造化する

抽出対象フィールド:
  - 会員番号
  - 氏名
  - 品名 / 個数（税込）/ 金額  (複数行の明細テーブル)
  - 備考
"""
import logging
import re
import unicodedata
from dataclasses import dataclass, field
from typing import List, Optional, Tuple

from .ocr_engine import OCRResult, Word

logger = logging.getLogger(__name__)

# ─────────────────────────────────────────────
# テキスト正規化
# ─────────────────────────────────────────────
def _normalize_text(text: str) -> str:
    """全角→半角 (NFKC) + 全角スペース→半角スペース"""
    text = unicodedata.normalize("NFKC", text)
    return text.replace("\u3000", " ")  # 全角スペース


# ─────────────────────────────────────────────
# 正規表現パターン（NFKC 正規化後のテキストに適用）
# ─────────────────────────────────────────────
# 会員番号: "会員番号", "会員No.", "会員#", "会員ID", "お客様番号", "顧客番号" などに対応
_RE_MEMBER_ID = re.compile(
    r"(?:会員\s*(?:番号|No\.?|#|ID)?|お客様番号|顧客番号)"
    r"\s*[：:=]?\s*"
    r"([A-Za-z0-9][A-Za-z0-9\-]{0,19})",
    re.IGNORECASE,
)
# 氏名: "御芳名" を追加、NFKC 正規化済みなので全角コロン不要
_RE_NAME = re.compile(
    r"(?:氏名|お名前|ご氏名|名前|御芳名)"
    r"\s*[：:\s]*"
    r"([\u3040-\u9fff\w]+(?:\s+[\u3040-\u9fff\w]+)*)",
)
# 金額 (¥ or 円 付き、またはラベル後の数値)
_RE_AMOUNT = re.compile(r"[¥￥\\]?\s*([\d,]+)\s*円?")
# 個数 (数値 + 単位)
_RE_QTY = re.compile(r"(\d+)\s*(?:個|本|枚|箱|袋|冊|点|台)?")
# 備考
_RE_備考_LABEL = re.compile(r"備考[欄:]?")


@dataclass
class ItemRow:
    """明細1行"""
    product_name: str = ""
    quantity: Optional[int] = None
    amount: Optional[int] = None


@dataclass
class InvoiceData:
    """1枚の注文書から抽出したデータ"""
    source_file: str = ""
    member_id: str = ""
    name: str = ""
    items: List[ItemRow] = field(default_factory=list)
    remarks: str = ""
    ocr_confidence: float = 0.0
    raw_text: str = ""


class DataExtractor:
    def __init__(self, config):
        self.config = config

    def extract(self, ocr_result: OCRResult, source_file: str = "") -> InvoiceData:
        data = InvoiceData(
            source_file=source_file,
            ocr_confidence=ocr_result.avg_confidence,
            raw_text=ocr_result.full_text,
        )

        text = _normalize_text(ocr_result.full_text)  # 全角→半角正規化してから抽出
        words = ocr_result.words

        data.member_id = self._extract_member_id(text)
        data.name      = self._extract_name(text)
        data.remarks   = self._extract_remarks(text)
        data.items     = self._extract_items(text, words)

        logger.info(
            f"抽出完了: 会員番号={data.member_id or '未取得'} "
            f"氏名={data.name or '未取得'} "
            f"明細行数={len(data.items)}"
        )
        return data

    # ── ヘッダーフィールド抽出 ───────────────────────────

    def _extract_member_id(self, text: str) -> str:
        m = _RE_MEMBER_ID.search(text)
        if m:
            # OCR で挿入されたスペースを除去（例: "A 1234" → "A1234"）
            return m.group(1).replace(" ", "").strip()
        # フォールバック: "No." や "番号" 単独でもマッチを試みる
        m2 = re.search(r"(?:No\.?|番号|ID)\s*[：:=]?\s*([A-Za-z0-9][A-Za-z0-9\-]{0,19})", text, re.IGNORECASE)
        return m2.group(1).replace(" ", "").strip() if m2 else ""

    def _extract_name(self, text: str) -> str:
        m = _RE_NAME.search(text)
        if not m:
            return ""
        name = m.group(1).strip()
        # OCR で挿入された連続スペースを1つに圧縮（例: "山  田  太郎" → "山 田 太郎"）
        name = re.sub(r" {2,}", " ", name)
        # 末尾の "様" を除去（例: "山田 太郎 様" → "山田 太郎"）
        name = re.sub(r"\s*様\s*$", "", name).strip()
        return name

    def _extract_remarks(self, text: str) -> str:
        """備考ラベル以降のテキストを取得"""
        m = _RE_備考_LABEL.search(text)
        if not m:
            return ""
        after = text[m.end():].strip()
        # 次の空行 or セクションラベルが来るまでを備考とする
        lines = after.splitlines()
        remark_lines = []
        for line in lines:
            stripped = line.strip()
            if not stripped:
                break
            remark_lines.append(stripped)
        return " ".join(remark_lines)

    # ── 明細テーブル抽出 ────────────────────────────────

    def _extract_items(self, text: str, words: List[Word]) -> List[ItemRow]:
        """
        2段階アプローチ:
        1. 空間レイアウト（bounding box）でテーブル行を復元する
        2. 失敗したらフルテキストの行解析にフォールバック
        """
        items = self._extract_items_spatial(words)
        if items:
            return items
        return self._extract_items_textual(text)

    def _extract_items_spatial(self, words: List[Word]) -> List[ItemRow]:
        """
        単語の Y 座標をクラスタリングして「行」を作り、
        各行内の X 座標から 品名 / 個数 / 金額 カラムを判定する。
        """
        if not words:
            return []

        # ─ 行クラスタリング ─
        rows = self._cluster_into_rows(words)
        if not rows:
            return []

        # ─ ヘッダー行を探す ─
        header_idx, col_bounds = self._detect_table_header(rows)
        if header_idx is None or col_bounds is None:
            return []

        # ─ データ行を抽出 ─
        items = []
        for row in rows[header_idx + 1:]:
            item = self._parse_data_row(row, col_bounds)
            if item and item.product_name:
                items.append(item)
            if len(items) >= self.config.MAX_ITEM_ROWS:
                break

        return items

    def _cluster_into_rows(self, words: List[Word], tolerance: int = 15) -> List[List[Word]]:
        """Y座標が近い単語を同じ行にまとめる"""
        sorted_words = sorted(words, key=lambda w: w.top)
        rows: List[List[Word]] = []
        current_row: List[Word] = []
        current_y = None

        for w in sorted_words:
            if current_y is None or abs(w.cy - current_y) <= tolerance:
                current_row.append(w)
                current_y = w.cy if current_y is None else (current_y + w.cy) / 2
            else:
                if current_row:
                    rows.append(sorted(current_row, key=lambda x: x.left))
                current_row = [w]
                current_y = w.cy

        if current_row:
            rows.append(sorted(current_row, key=lambda x: x.left))

        return rows

    def _detect_table_header(
        self, rows: List[List[Word]]
    ) -> Tuple[Optional[int], Optional[dict]]:
        """
        「品名」「個数」「金額」を含む行をヘッダー行として検出し、
        各カラムの X 座標範囲を返す。
        """
        keywords = {"品名": None, "個数": None, "金額": None}

        for idx, row in enumerate(rows):
            row_text = " ".join(w.text for w in row)
            found = {k: False for k in keywords}
            col_map = {}
            for w in row:
                for kw in keywords:
                    if kw in w.text:
                        found[kw] = True
                        col_map[kw] = w.cx
            if sum(found.values()) >= 2:
                logger.debug(f"  ヘッダー行検出 idx={idx}: {row_text}")
                return idx, col_map

        return None, None

    def _parse_data_row(self, row: List[Word], col_bounds: dict) -> Optional[ItemRow]:
        """
        列のX中心座標をもとに品名・個数・金額を割り当てる。
        近いカラムが定義されていない単語は品名扱い。
        """
        item = ItemRow()
        thres = 120  # px: この距離以内ならそのカラムに属すると判断

        name_cx   = col_bounds.get("品名")
        qty_cx    = col_bounds.get("個数")
        amount_cx = col_bounds.get("金額")

        name_parts = []

        for w in row:
            dists = {}
            if name_cx is not None:
                dists["name"]   = abs(w.cx - name_cx)
            if qty_cx is not None:
                dists["qty"]    = abs(w.cx - qty_cx)
            if amount_cx is not None:
                dists["amount"] = abs(w.cx - amount_cx)

            if not dists:
                name_parts.append(w.text)
                continue

            closest = min(dists, key=dists.get)
            if dists[closest] > thres:
                name_parts.append(w.text)
                continue

            if closest == "name":
                name_parts.append(w.text)
            elif closest == "qty":
                m = _RE_QTY.search(w.text)
                if m:
                    item.quantity = int(m.group(1))
            elif closest == "amount":
                num_str = re.sub(r"[^\d]", "", w.text)
                if num_str:
                    item.amount = int(num_str)

        item.product_name = " ".join(name_parts).strip()
        return item if item.product_name else None

    # ── テキストベースのフォールバック ──────────────────

    def _extract_items_textual(self, text: str) -> List[ItemRow]:
        """
        フルテキストの各行を解析して品名・個数・金額を抽出するフォールバック。
        形式: "品名  個数  金額" が1行に並んでいると仮定。
        """
        items = []
        skip_keywords = {"品名", "個数", "金額", "合計", "税", "小計", "備考", "氏名", "会員"}

        for line in text.splitlines():
            line = line.strip()
            if not line or len(line) < 2:
                continue
            if any(kw in line for kw in skip_keywords):
                continue

            # 数値（金額候補）を探す
            amounts = [int(s) for m in re.findall(r"[\d,¥￥]+", line) if (s := re.sub(r"[^\d]", "", m))]
            # 非数値部分を品名候補とする
            name_part = re.sub(r"[\d,¥￥円個本枚箱袋\s]+", " ", line).strip()

            if not name_part or not amounts:
                continue

            item = ItemRow(product_name=name_part)
            if len(amounts) >= 2:
                item.quantity = amounts[0]
                item.amount   = amounts[-1]
            elif len(amounts) == 1:
                item.amount = amounts[0]

            items.append(item)
            if len(items) >= self.config.MAX_ITEM_ROWS:
                break

        return items
