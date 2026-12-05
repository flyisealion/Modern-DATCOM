# Modern DATCOM

Windowsで航空機の形状・飛行条件を入力し、Original Digital DATCOMを実行する日本語GUIです。3D形状と正投影三面図で入力を確認し、機体全体・部品ごとの空力係数、微係数、原文行を比較できます。結果はExcel、CSV、JSON、原文で保存できます。

## Windows版のダウンロードと起動（初めての方）

Windowsの64ビット（x64）版向けです。GitHubへの登録や、Pythonなどの追加インストールは不要です。

1. **[Windows版をダウンロード（ZIP）](https://github.com/flyisealion/Modern-DATCOM/releases/latest/download/ModernDATCOM-Windows-x64.zip)** をクリックします。
2. エクスプローラーで「ダウンロード」フォルダーを開きます。`ModernDATCOM-Windows-x64.zip` を右クリックし、**「すべて展開」→「展開」** を選びます。
3. 展開先のフォルダーにある **`ModernDATCOM.exe`** をダブルクリックします。アプリの「はじめに」画面が開けば起動成功です。

次回も同じ場所の `ModernDATCOM.exe` から起動できます。保存場所を変えるときは、`_internal` を含むフォルダーごと移動してください。

## 操作動画：微係数の計算手順（ミリアル版）

下の動画の ▶ を押すと、サンプル機「セスナ172S」を選んでから、静安定微係数と動安定微係数の計算結果を読むまでの操作を、実際の画面で確認できます（2分46秒・フルHD）。

https://github.com/user-attachments/assets/bcae4306-ce87-4a8c-9cd4-fd19c463058c

| 再生位置 | 操作内容 |
| --- | --- |
| 0:00 | サンプル機を選び、飛行条件を確認する |
| 0:28 | 計算を実行し、静安定微係数（CLA・CMA）を確認する |
| 1:21 | 動安定微係数を求める設定（DAMP）を追加して、もう一度計算する |
| 2:12 | 動安定微係数（CMQ）の値と、結果表の「状態」を読む |

[動画をダウンロード（MP4・約9 MB）](https://github.com/flyisealion/Modern-DATCOM/releases/download/v0.2.0/ModernDATCOM-Tutorial-Millial-ja.mp4)

ナレーション：ミリアル（Voiced by [CoeFont](https://CoeFont.cloud)）

## 開発者向け：Windowsでソースから起動する

検証対象はWindows x64、CPython 3.11 x64、MSYS2 UCRT64版GNU Fortranです。以下はリポジトリの最上位で実行するPowerShellコマンドです。ビルドツールは [MSYS2](https://www.msys2.org/) のUCRT64シェルで `pacman -S --needed mingw-w64-ucrt-x86_64-gcc-fortran mingw-w64-ucrt-x86_64-binutils` で導入できます。

```powershell
$env:Path = "C:\msys64\ucrt64\bin;$env:Path"
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-windows.lock
.\.venv\Scripts\python.exe -m pip install --no-build-isolation -e .
.\.venv\Scripts\python.exe scripts/build_native_engine.py --compiler gfortran
.\.venv\Scripts\python.exe scripts/run_gui.py
```

初回にFortranからエンジンを作成します。次回からは最後のコマンドで起動できます。エンジンの入力元とDLLはSHA-256で検査されます。通常の開発はリポジトリ内での編集可能インストールに対応しています。

## 最初の計算

1. 「はじめに」でセスナ172Sまたはボーイング747-100を選びます。使用した実機寸法、モデル化した形状、代用した翼型は「サンプルの寸法・出典・近似箇所を見る」で確認できます。
2. 「入力形状」で形状と飛行条件を確認し、「Original DATCOMで計算」を押します。
3. 「結果・グラフ」で機体全体または部品を選び、迎角ごとの値を確認します。「Calculation Details」で元の出力行と単位を確認できます。

実数欄には `0` や `5` と入力できます。既存の `.mdair` や `.inp` も、保存・計算時に実数欄を原版用の `0.0` や `5.0` に整形します。配列の添字、繰返し回数、NACA翼型番号は整数のまま扱います。

操作と出力の説明は[利用ガイド](data/native_backend/DISTRIBUTION_README.txt)を参照してください。

## 胴体の断面と三面図の下絵

「入力形状」で「胴体」を選ぶと、3Dと「三面図（正投影）」で同じ断面を編集できます。

1. 断面線をクリックするか、断面番号のリストから編集位置を選びます。選択した断面が橙色になります。
2. 色付きの丸をドラッグします。側面では前後位置 `X` と上端 `ZU`・下端 `ZL`、上面では前後位置と半幅 `R` を調整できます。寸法表に数値を直接入力しても反映されます。面積で定義した断面は寸法表の `S` で幅を調整します。
3. 「間に追加」で隣との中間に、上面・左側面では断面間のダブルクリックで指定位置に追加できます。入力済みの各列を隣接する断面から線形補間します。「断面を削除」で選択断面を削除し、「元に戻す」で直前の編集を取り消せます。
4. 機首より前・尾端より後に追加するときや、面積・周長を一括入力するときは「胴体断面を編集…」を開きます。断面は前後位置が昇順の2～20個です。図上の編集は DATCOM の BODY 入力に反映され、「入力を保存…」で保存できます。

平らな床や角丸のキャビンを作るには、幅と高さのある断面を選び「輪郭点を編集…」を開きます。「平床・角丸から編集」を選び、右半分の点をドラッグするか Y/Z 座標を入力してください。左半分は鏡映されます。隣の点を同じ高さにすると水平な辺になります。「辺に点を追加」または辺をダブルクリックすると、丸みを細かく調整できます。「OK」で3Dと三面図に反映します。輪郭は直線でつないだ多角形で、最大64点を右側に指定できます。

輪郭を再編集するときは「機体入力を保存」で **Modern DATCOM 機体（.mdair）** を選びます。Original DATCOM 用の **.inp** には各断面の前後位置、半幅、面積、周長、上端・下端を出力します。原版へ渡す面積と周長は、左右を合わせた断面の幾何量です。従来の半幅または面積だけで指定した隣接断面を明示値へ展開する際は、原版 INPUTB の楕円断面の面積・周長の規則を使います。

- 「入力形状」の胴体は各断面の位置 `X`、半幅 `R`、上下の座標 `ZU/ZL` を使って描きます。上下端を省略した場合、高さは幅と楕円比 `ELLIP`（高さ÷幅、既定値1）で決まります。`R` を与えず面積 `S` を与えた場合は、指定した上下端または楕円比から表示用の楕円を求めます。独立した `R/S/P` から任意の断面輪郭は一意に決まらないため、幅と上下端を優先した楕円近似で表示します。
- 「入力形状」→「三面図（正投影）」→「下絵を設定…」で、上面・正面・左側面を選び、各図の画像を開きます。「画像全幅」に画像の左右端に相当する長さをメートルで指定します。画像に余白がある場合は余白の分も含めます。位置は機体の共通原点を基準に入力できます。
- 「下絵の大きさ」の **拡大 ×1.25／縮小 ×0.8** で、選んだ図の画像だけを中心位置を保って拡縮できます。「下絵の重なり順」で **モデルの前面／背面** を図ごとに選べます。前面にして不透明度を下げると、写真の輪郭を機体に重ねて確認できます。従来の設定ファイルは背面で開きます。
- 図の上で **Shift＋左ドラッグ**すると下絵だけを移動し、**Shift＋ホイール**でも画像を拡縮できます。通常のドラッグ・ホイールでは機体と下絵が一緒に動きます。
- 「回転角（時計回り＋）」に度数を入力すると、画像中心を固定して下絵だけが回転します。正の値で時計回り、負の値で反時計回り、0°で元の向きです。上面・正面・左側面を個別に設定できます。
- 別の入力を開く前や終了前に「下絵設定を保存…」で3方向の設定をJSONに保存できます。再開時は「下絵設定を開く…」で復元します。画像への参照を保存するため、設定ファイルを移す際は元画像も同じ位置関係で移してください。下絵はDATCOMの計算入力に含まれません。

## 開発・検証・配布ビルド

```powershell
$env:QT_QPA_PLATFORM = "offscreen"
.\.venv\Scripts\python.exe -m unittest discover -s tests -p "test_native*.py"
.\.venv\Scripts\python.exe scripts/run_gui.py --native-smoke-report build/source/smoke.json
.\.venv\Scripts\python.exe scripts/build_original_windows.py --dist dist/release
$exe = (Resolve-Path dist/release/ModernDATCOM/ModernDATCOM.exe).Path
$p = Start-Process $exe -ArgumentList "--native-smoke-report","build/packaged/smoke.json" -Wait -PassThru
if ($p.ExitCode -ne 0) { throw "Packaged smoke test failed" }
Remove-Item Env:QT_QPA_PLATFORM
```

ビルドには新しい出力フォルダを指定してください。利用者は配布フォルダ内の `ModernDATCOM.exe` を起動します。`_internal` を含む同じフォルダ一式が必要です。利用者側のPython・Fortranのインストールは不要です。

## ソースの構成

| 場所 | 内容 |
| --- | --- |
| `src/modern_datcom/gui/original_app.py` | GUIエントリーポイント |
| `src/modern_datcom/native_backend.py` | 原版の起動、入力・出力・ログの保存 |
| `src/modern_datcom/validation/` | 出力パーサー、Fortranビルド補助 |
| `data/native_backend/` | 2機の教材、全入力項目カタログ、配布案内 |
| `references/digital_datcom/` | ビルドに使う原版ソースと配布元の説明 |
| `references/validation/` | Windows・Linux別の原版11例の入力と期待出力 |
| `tests/` | 原版GUI、計算実行、結果表示・出力の回帰テスト |

この公開ツリーの範囲はOriginal Digital DATCOMを使う現行版です。研究用の旧Pure Pythonアプリは別系統です。自作コード・UI・テストには[MIT License](LICENSE)が適用されます。原版・外部ライブラリ・データの出典は[第三者表示](THIRD_PARTY_NOTICES.md)、変更の検証手順は[開発ガイド](CONTRIBUTING.md)に記載しています。

