# PC-98 FONT.BMP to TrueType

PC-98エミュレータ用のフォント画像 `FONT.BMP` を、TrueTypeフォントに変換するツールです。

2048x2048 / 1bpp のPC-98用フォントBMPから、ピクセル形状を保ったTTFを生成します。生成後にfontToolsで正規化すると、TrueType内部データが再構成され、ファイルサイズが小さくなります。

## ファイル

- `FONT.BMP` - 入力するPC-98エミュレータ用フォントBMP。このリポジトリには同梱していないため、自分で用意してください。
- `convert_pc98bmp_to_ttf.py` - `FONT.BMP` からTTFを生成するスクリプト
- `normalize_font_with_fonttools.py` - fontToolsでTTFを正規化するスクリプト
- `requirements.txt` - Python依存パッケージ

## セットアップ

Pythonの仮想環境を作成し、fontToolsをインストールします。

```powershell
python -m venv venv
.\venv\Scripts\python.exe -m pip install -r requirements.txt
```

## フォント生成

用意した `FONT.BMP` から元TTFを生成します。

```powershell
.\venv\Scripts\python.exe convert_pc98bmp_to_ttf.py
```

生成される中間フォント:

- `PC98-BMP-Font-src.ttf`

## fontToolsで正規化

生成したTTFをfontToolsで正規化します。

```powershell
.\venv\Scripts\python.exe normalize_font_with_fonttools.py
```

生成されるフォント:

- `PC98-BMP-Font.ttf`

`normalize_font_with_fonttools.py` は既定で `PC98-BMP-Font-src.ttf` を読み込み、`PC98-BMP-Font.ttf` を出力します。

## フォント名

- ファイル名: `PC98-BMP-Font.ttf`
- フォントファミリー名: `PC98 BMP Font`
- スタイル名: `Regular`
