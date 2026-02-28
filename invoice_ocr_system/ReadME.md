invoice_ocr_system/
├── main.py                  # メインスクリプト（実行エントリー）
├── requirements.txt         # 必要ライブラリ
├── input/                   # ← PDF・画像を置くフォルダ
├── output/                  # ← Excel・CSV が出力されるフォルダ
└── src/
    ├── config.py            # 設定
    ├── input_handler.py     # PDF/JPG/PNG 読み込み
    ├── preprocessor.py      # 画像前処理（傾き補正・二値化等）
    ├── ocr_engine.py        # Tesseract OCR（単語の座標も取得）
    ├── data_extractor.py    # フィールド抽出ロジック
    ├── validator.py         # バリデーション
    └── exporter.py          # Excel + CSV 出力

