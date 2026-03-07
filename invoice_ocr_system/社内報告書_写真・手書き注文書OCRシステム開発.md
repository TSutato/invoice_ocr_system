# 社内報告書：写真・手書き注文書 OCR 処理システム（Mac版） 開発・改善記録

**作成日**: 2026年3月1日
**対象システム**: 写真・手書き注文書 OCR 処理システム（Mac版）
**環境**: macOS 26.2 (Apple Silicon) / Python 3.12

---

## 1. プロジェクト概要

写真・手書きで記載された注文書の画像・PDF を自動読み取りし、会員番号・氏名・商品明細（品名・個数・金額）などを抽出して Excel / CSV に出力するシステムを構築・改善した。

### システム構成ファイル

| ファイル / フォルダ | 役割 |
|-------------------|------|
| `main.py` | CLI エントリーポイント（コマンドライン実行） |
| `app.py` | デスクトップ GUI（Tkinter） |
| `写真・手書き注文書OCR.app` | ダブルクリック起動用 macOS アプリ |
| `src/config.py` | 設定管理（パス・Tesseract・言語設定） |
| `src/input_handler.py` | PDF / 画像ファイルの読み込み |
| `src/preprocessor.py` | 画像前処理（ノイズ除去・傾き補正・二値化） |
| `src/ocr_engine.py` | Tesseract OCR エンジン制御 |
| `src/data_extractor.py` | テキストからの構造化データ抽出 |
| `src/validator.py` | 抽出データのバリデーション |
| `src/exporter.py` | Excel / CSV 出力 |

### 処理フロー

```
入力画像(PDF/JPG/PNG)
  ↓ InputHandler       : ファイル読み込み
  ↓ ImagePreprocessor  : 前処理（拡大・ノイズ除去・コントラスト・傾き補正・二値化）
  ↓ OCREngine          : Tesseract によるテキスト認識
  ↓ DataExtractor      : 会員番号・氏名・明細の抽出
  ↓ DataValidator      : 必須項目・値の妥当性チェック
  ↓ Exporter           : Excel（3シート）+ CSV 出力
```

---

## 2. 発生した問題と対応内容

### 問題 ① `ModuleNotFoundError: No module named 'tqdm'`

**原因**
- `main.py` の import 行が `//from tqdm import tqdm`（JavaScript 式コメント）になっており、Python に認識されていなかった
- `tqdm` ライブラリ自体もインストールされていなかった

**対応**
- `main.py` の import 行を `from tqdm import tqdm` に修正
- Python 仮想環境（`.venv`）を作成し、`requirements.txt` の全依存ライブラリをインストール

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

---

### 問題 ② `ValueError: invalid literal for int() with base 10: ''`

**原因**
- `src/data_extractor.py` の金額抽出処理で、`¥` や `,` だけにマッチした文字列から数字を除去すると空文字 `""` になり、`int("")` が失敗していた

**対応**
- 空文字になる場合をフィルタリングする処理を追加（`src/data_extractor.py` 267行目）

```python
# 修正前
amounts = [int(re.sub(r"[^\d]", "", m)) for m in re.findall(r"[\d,¥￥]+", line)]

# 修正後
amounts = [int(s) for m in re.findall(r"[\d,¥￥]+", line) if (s := re.sub(r"[^\d]", "", m))]
```

---

### 問題 ③ GUI 起動時の `macOS 26 ... abort` エラー

**原因**
- Python 3.9 に同梱される Tk 8.5 が macOS 26 に非対応

**対応**
1. `brew install python-tk@3.12` で Tk 9.0 をインストール
2. Python 3.12 で仮想環境を再作成
3. `requirements.txt` の古いバージョン固定を緩和（`pandas==2.0.3` → `pandas>=2.1.0` 等）

---

### 問題 ④ Automator アプリから Tesseract が見つからない

**原因**
- `src/config.py` が `TESSERACT_CMD = "tesseract"` という相対名のみで設定
- Automator 経由の起動では `/opt/homebrew/bin` が PATH に含まれず、コマンドが見つからない

**対応**
- 絶対パスを優先順に探索するロジックに変更（`src/config.py`）

```python
_tesseract_candidates = [
    "/opt/homebrew/bin/tesseract",  # macOS Apple Silicon
    "/usr/local/bin/tesseract",     # macOS Intel
    "/usr/bin/tesseract",           # Linux
]
TESSERACT_CMD = os.getenv("TESSERACT_CMD") or next(
    (p for p in _tesseract_candidates if Path(p).exists()), "tesseract"
)
```

---

### 問題 ⑤ ボタンの色が macOS で反映されない

**原因**
- macOS の Tkinter は `tk.Button` の `bg` 設定を無視し、OS ネイティブのグレーで描画する
- `tk.Label` 単体でもマウスホバーイベントが子ウィジェットに遮られて発火しない場合がある

**対応**
- `tk.Frame`（外枠）＋ `tk.Label`（テキスト）の2層構造の `ColorButton` クラスを実装
- Frame と Label の両方にホバーイベントを登録し、ホバー時に `relief="groove"` の枠線も追加

```
通常時  : 指定色（緑 / オレンジ）、枠線なし
ホバー時: 濃い色 ＋ groove 枠線で視覚的に明確に変化
無効時  : グレー、カーソル変化なし
```

---

## 3. 追加・改善した機能

### ① デスクトップ GUI の新規開発（`app.py`）

コマンドライン操作が不要なデスクトップ GUI を Tkinter で実装。

| 機能 | 内容 |
|------|------|
| ファイル追加 | ダイアログで PDF / 画像を複数選択 |
| フォルダ追加 | フォルダ内の対応ファイルを一括追加 |
| OCR 処理開始 | バックグラウンドスレッドで処理（UI フリーズなし） |
| リアルタイムログ | 処理状況をログエリアに逐次表示 |
| 進捗バー | 何件処理中か数値とバーで表示 |
| 結果サマリー | OK / 要確認 / エラー件数を処理後に表示 |
| 出力ファイルを開く | 完了後にボタン1つで Excel を開く |

### ② ワンクリック起動アプリの作成（`写真・手書き注文書OCR.app`）

AppleScript + `osacompile` で macOS の `.app` バンドルを生成。Finder からダブルクリックで起動可能、Dock への追加も可能。

### ③ OCR 認識精度の改善

**Tesseract 設定の改善（`src/ocr_engine.py`）**

| 変更点 | 内容 |
|--------|------|
| `--oem 1` 追加 | LSTM エンジンを強制使用（手書きに強い） |
| 再試行閾値引き上げ | 信頼度閾値を 50% → 60% に変更 |
| PSM 複数試行 | PSM 6 → PSM 3 → PSM 11 の順で再認識を試みる |

**画像前処理の強化（`src/preprocessor.py`）**

| 変更点 | 内容 |
|--------|------|
| 低解像度拡大 | 画像幅 1000px 未満なら 2倍に拡大 |
| バイラテラルフィルタ | 文字輪郭を保持しながらノイズ除去（ガウシアンより精度向上） |
| CLAHE 強化 | clipLimit を 2.0 → 3.0 に引き上げ |
| 二値化パラメータ調整 | blockSize 31→21、C 10→7（薄い文字も検出しやすく） |
| モルフォロジー処理 | かすれ・途切れた手書き文字を補完 |

---

## 4. 使用技術スタック

| カテゴリ | ライブラリ / ツール | 用途 |
|---------|-------------------|------|
| OCR | Tesseract 5.5.2 + pytesseract | テキスト認識 |
| 画像処理 | OpenCV 4.13 | 前処理（フィルタ・二値化・傾き補正） |
| 画像処理 | Pillow 12.1 | 画像フォーマット変換 |
| PDF 処理 | pdf2image | PDF → 画像変換 |
| データ処理 | pandas 3.0、numpy 2.4 | データ集計・整形 |
| 出力 | openpyxl 3.1 | Excel 生成 |
| GUI | Tkinter（Python 標準） | デスクトップ UI |
| 進捗表示 | tqdm | CLI プログレスバー |
| 実行環境 | Python 3.12、venv | 仮想環境管理 |

---

## 5. 実行方法

### GUI（推奨）

```
Finder で「写真・手書き注文書OCR.app」をダブルクリック
  ↓
GUI が起動 → ファイルを追加 → 「OCR 処理開始」をクリック
  ↓
処理完了後「出力ファイルを開く」で Excel を確認
```

### CLI

```bash
cd /Users/suzukitakuto/invoice_ocr_system
# input/ フォルダ内のファイルを一括処理
.venv/bin/python main.py

# ファイルを直接指定
.venv/bin/python main.py path/to/file.jpg
```

### 出力先

```
output/result_YYYYMMDD_HHMMSS.xlsx  （Excel：サマリー / 明細 / エラーレポートの3シート）
output/result_YYYYMMDD_HHMMSS.csv   （CSV：明細展開）
logs/ocr_YYYYMMDD_HHMMSS.log        （処理ログ）
```

---

## 6. 今後の課題・改善候補

| 優先度 | 内容 |
|--------|------|
| 高 | Claude Vision API への置き換えによる手書き認識精度の大幅向上 |
| 中 | 会員番号・氏名の認識精度改善（正規表現パターンのチューニング） |
| 中 | 複数ページ PDF の全ページ処理対応 |
| 低 | tessdata-best（高精度 Tesseract モデル）への切り替え |
| 低 | バリデーションルールのカスタマイズ機能 |

---

*以上*
