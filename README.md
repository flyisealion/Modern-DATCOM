# Modern DATCOM

**Language / 言語** メニューで **日本語** または **English** を選べます。機体を開いていない場合は選んだ言語で画面が開き直ります。作業中の場合は保存してから再起動してください。選択は次回も引き継がれます。

**Language / 言語** → **English** or **日本語**. An empty workbench reopens in the selected language. If a project is open, save your work and restart when ready. Your preference is saved for future sessions.

英語表示で試すには **File → Open → Sample aircraft → CH650** を選び、**Run**（F5）を押します。**Results and plots** で機体構成と迎角を選び、**Run records → Raw output** で原版の出力を確認できます。

To try the workbench in English, select **File → Open → Sample aircraft → CH650**, then **Run** (F5). Open **Results and plots** and choose a configuration and angle of attack. **Run records → Raw output** shows the original engine output.

Windowsで航空機の形状・飛行条件を入力し、Original Digital DATCOMを実行する日本語・英語対応のGUIです。表示言語は「Language / 言語」で選べます。3D形状と正投影三面図で入力を確認し、機体全体・部品ごとの空力係数、微係数、原文行を比較できます。結果はExcel、CSV、JSON、原文で保存できます。

Modern DATCOM is a Japanese–English Windows application for entering aircraft geometry and flight conditions and running Original Digital DATCOM. Inspect the input in 3D and in three orthographic views. Compare whole-aircraft and component coefficients and derivatives, and trace them to the original output lines. Export results to Excel, CSV, JSON or raw text.

<a name="Windows版のダウンロードと起動初めての方"></a>

## Windows版のダウンロードと起動（初めての方） / Download and run on Windows

Windowsの64ビット（x64）版向けです。GitHubへの登録や、Pythonなどの追加インストールは不要です。

The download runs on 64-bit Windows (x64). You can use it without a GitHub account or a separate Python installation.

1. **[Windows版をダウンロード（ZIP）](https://github.com/flyisealion/Modern-DATCOM/releases/latest/download/ModernDATCOM-Windows-x64.zip)** をクリックします。<br>Download the **[Windows x64 ZIP](https://github.com/flyisealion/Modern-DATCOM/releases/latest/download/ModernDATCOM-Windows-x64.zip)**.
2. エクスプローラーで「ダウンロード」フォルダーを開きます。`ModernDATCOM-Windows-x64.zip` を右クリックし、**「すべて展開」→「展開」** を選びます。<br>In File Explorer, open **Downloads**, right-click `ModernDATCOM-Windows-x64.zip`, and select **Extract All → Extract**.
3. 展開先のフォルダーにある **`ModernDATCOM.exe`** をダブルクリックします。「機体入力・形状」画面が開けば起動成功です。<br>In the extracted folder, double-click **`ModernDATCOM.exe`**. The **Aircraft input and geometry** screen opens.

次回も同じ場所の `ModernDATCOM.exe` から起動できます。保存場所を変えるときは、`_internal` を含むフォルダーごと移動してください。

Use the same executable the next time you start the application. To move it, move the entire folder, including `_internal`.

「開く」→「サンプルデータ」から **CH650** または **Me262A1a** を選び、「計算」（F5）で最初の結果を確認できます。

Choose **Open → Sample aircraft**, select **CH650** or **Me262A1a**, and press **Run** (F5) to see your first results.

改良する方は [v0.2.22のソース（ZIP）](https://github.com/flyisealion/Modern-DATCOM/archive/refs/tags/v0.2.22.zip) または下記のGitコマンドで同じ版を取得できます。セットアップは[開発ガイド](CONTRIBUTING.md)を参照してください。

Developers can [download the v0.2.22 source ZIP](https://github.com/flyisealion/Modern-DATCOM/archive/refs/tags/v0.2.22.zip) or clone the same release with the commands below. See the [development guide](CONTRIBUTING.md) for setup.

```powershell
git clone --branch v0.2.22 https://github.com/flyisealion/Modern-DATCOM.git
cd Modern-DATCOM
git switch -c my-changes
```

## 操作画面 / Screenshot walkthrough

同梱の **CH650** を使った操作例です。画像をクリックすると原寸で確認できます。

The three screenshots use the bundled **CH650** sample. Click an image to view it at full size.

### 1. サンプルを開き、入力値を確認する / Open a sample

「開く」→「サンプルデータ」→「CH650」を選びます。画面上部でケースと飛行条件を、下の表で各寸法の値・単位・意味を確認します。

Choose **Open → Sample aircraft → CH650**. The case and flight conditions appear at the top. The table below gives each dimension, its unit and its meaning.

[![CH650の入力画面。マッハ数と迎角の下に、翼寸法と各項目の意味が並ぶ。 / CH650 input table showing wing dimensions below Mach and angle of attack.](docs/screenshots/ch650-input.png)](docs/screenshots/ch650-input.png)

### 2. 機体の形状を確認する / Inspect the geometry

「3D形状」を開き、左側の部品一覧で「主翼」を選ぶと、主翼の翼型・翼弦長・半幅を右側のモデルと見比べられます。赤い CG は設定した重心位置です。

Open **3D geometry** and select the wing in the parts list. Compare the airfoil, chord lengths and semispan on the left with the model on the right. The red CG marker shows the specified center of gravity.

[![CH650の3D形状。左に主翼の寸法、右に主翼・胴体・尾翼とCGの位置を表示。 / CH650 wing dimensions beside the 3D model and CG marker.](docs/screenshots/ch650-geometry.png)](docs/screenshots/ch650-geometry.png)

### 3. 計算して全機の係数を読む / Run and read the results

「計算」（F5）を押して「結果・グラフ」を開きます。下図は英語表示です。左で全機の静特性表を選び、右上で迎角を選ぶと、その迎角での係数を読めます。下のグラフは選択した係数が迎角とともにどう変化するかを示します。

Press **F5**, then open **Results and plots**. Select the whole-aircraft static table on the left. The table shows the coefficients at the selected angle of attack; the plot shows the selected coefficient across the angle sweep.

[![CH650 results in English, showing the whole-aircraft static table, coefficient values and lift curve. / CH650の全機静特性表、係数値と揚力曲線を英語で表示。](docs/screenshots/ch650-results.png)](docs/screenshots/ch650-results.png)

「開く」→「入力チェック」→「計算」（F5）の順に操作します。結果画面の左側でケースと機体構成を選び、右側で係数表とグラフを確認します。「表示」→「結果のケースツリーを表示」を外すと、出力表を上の選択欄で切り替えながら係数表を広く表示できます。

Use **Open → Check input → Run** (F5). In the results view, choose the case and aircraft configuration on the left to see the coefficient table and plot on the right. For a wider table, clear **View → Show results tree** and use the selector above the table.

舵角別の全機解析は「計算」右の▼または「解析」から、舵自由・重心限界図と計算エンジン・実行設定は「解析」から開けます。原文と警告は「計算記録」にあります。Excel出力はツールバー、CSV・JSON・原文の一括保存は「結果」メニューにあります。

Use the arrow beside **Run**, or the **Analysis** menu, to run the complete aircraft at each control deflection. **Analysis** also contains the stick-free CG diagram and engine settings. Find the raw output and warnings under **Run records**. Use the toolbar to export to Excel, or the **Results** menu to save CSV, JSON and raw output together.

<a name="縦安定重心限界の追加解析"></a>

## 縦安定・重心限界の追加解析 / Longitudinal stability and CG limit analyses

**舵自由中立点と重心限界図**　同梱エンジンで計算し、「解析」→「舵自由・重心限界図…」で飛行条件を選びます。原版の単体翼の線形空力中心を取得できた条件では、主翼の位置（主翼MACの%）と主翼MAC前縁から水平尾翼空力中心までの距離（m）が自動入力されます。画面上部で両翼の機体原点からの距離、「計算の根拠・入力値」で参照した配列と出力行を確認できます。

**Stick-free neutral point and CG limits.** Run the bundled engine, then select a flight condition under **Analysis → Stick-free neutral point and CG limits…**. When the original engine provides linear aerodynamic centers for the isolated surfaces, the application fills in the wing aerodynamic center as a percentage of the wing mean aerodynamic chord (MAC), and the distance in meters from its leading edge to the horizontal-tail aerodynamic center. The top of the dialog shows each center’s distance from the aircraft datum. The calculation details identify the arrays and output lines used.

対象は独立ケース、Mach 0～0.6、翼根取付角0°、尺度1、主翼MACを特定できる直線テーパー翼です。操舵ケースは「翼単体の線形空力中心」から基本翼の値を参照できます。着陸フラップや地面効果を含む値は着陸条件で別途指定します。同じ条件の尾翼動圧比・吹き下ろし勾配と、昇降舵の舵効き・ヒンジ勾配などをそろえ、可逆操縦系と線形域を確認すると、舵自由中立点と指定余裕を考慮した後限を評価できます。

Automatic lookup covers independent cases at Mach 0–0.6 with zero root incidence, unit scale and a straight-tapered wing whose MAC can be determined. For control-deflection cases, the isolated-surface linear aerodynamic center gives the baseline wing value. Supply landing-flap and ground-effect values separately for the landing condition. To evaluate the stick-free neutral point and aft limit with the specified margin, supply the tail dynamic-pressure ratio, downwash gradient, elevator effectiveness and hinge-moment derivatives for the same condition. Confirm that the controls are reversible and the aerodynamics are in the linear range.

「重心前限の求め方」で、出典のある前限の入力、または着陸引き起こしに必要な上げ舵からの計算を選べます。計算には着陸形態の最大揚力・モーメント、尾翼の舵効き、有効な上げ舵限界（後縁上げが負）などを入力します。接地姿勢での迎角と吹き下ろしが既知なら角度を直接指定できます。翼と尾翼の地上高から吹き下ろしを推算する方式では、有効後流幅も指定します。「引き起こし」のグラフで必要舵角と有効上げ舵限界の交点を確認できます。

Under **Forward CG limit method**, enter a documented forward limit or calculate it from the up-elevator required for the landing flare. The calculation uses the landing configuration’s maximum lift and pitching moment, elevator effectiveness and effective up-elevator travel limit (trailing edge up is negative). Enter touchdown angle of attack and downwash directly if known. To estimate downwash from wing and tail heights above the ground, also specify the effective wake width. The flare plot shows where the required deflection reaches the available up-elevator limit.

選択ケースに主翼・水平尾翼と両方の取付角があると、着陸欄に相対取付角（下向き正、ALIW − ALIH）を入力します。表番号・迎角のある条件では、同じケース・飛行条件・動力状態の部品単体表に迎角0°のCLAがある場合、主翼・尾翼それぞれの面積基準・1/度に換算します。この値を使う場合は対象が線形域にあることを確認してください。単体表は原版のBUILDで要求できます。「計算の根拠・入力値」で参照表、行、面積を確認できます。

When the case includes both the wing and horizontal tail and both incidence angles, the landing inputs use their relative incidence, positive downward (`ALIW − ALIH`). For a condition with an identified table and angle of attack, the application can read the isolated wing and tail CLA at 0° from the same case, flight condition and power state. It converts each slope to its own surface area basis and to units per degree. Confirm that the condition is in the linear range. Request the isolated tables with the original `BUILD` card. The calculation details show the tables, rows and areas used.

前限と後限がそろったら片側公差を入力します。百分率の基準は公差を引いた後の幅です。側面図の緑帯は公差を確保した範囲、斜線は公差、紫破線は舵自由中立点です。実機の運用には、その機体の飛行規程に示された重心範囲を確認してください。

Once both CG limits are available, enter the tolerance on each side as a percentage of the width remaining after both tolerances are deducted. In the side view, green marks the remaining CG range, hatching marks the tolerances, and the dashed purple line marks the stick-free neutral point. For operation of an actual aircraft, consult its flight manual for the applicable CG envelope.

**CSVを準備せず、舵角別に全機を計算する**には、機体を開いて **「舵角別の全機解析」** を1回押します。「結果・グラフ」の「全量一覧」に、各舵角・迎角の全機ピッチングモーメント係数 Cm、法線力係数 CN、中立点、静的余裕が並びます。「フラップ 左+10°」や「エルロン」で絞れます。Excelの「舵固定解析」シートにも同じ行を保存します。負迎角等で局所微分が得られない場合も、利用できる Cm・CN を表示します。

**Run each control deflection without preparing a CSV.** Open the aircraft and select **Run complete aircraft at each control deflection** once. Under **Results and plots → All quantities and conditions**, each deflection and angle of attack has a whole-aircraft pitching-moment coefficient (Cm), normal-force coefficient (CN), neutral point and static margin where available. Filter by flap deflection (for example, left +10°) or by aileron. Excel exports the same rows to **Stick-fixed analysis**. Available Cm and CN values are displayed even when a local derivative cannot be obtained, for example at negative angles of attack.

単純昇降舵には原版の操舵増分を使います。主翼フラップとエルロンには、同梱のAVL 3.52で左右の舵角を与え、主翼・水平尾翼・垂直尾翼を同時に解きます。各迎角で、舵を動かしたときと中立時の力・モーメントの差を原版DATCOMの全機中立値に加えます。表の「DATCOM全機＋AVL操舵増分」がこの推定値です。胴体荷重と粘性抗力の操舵による変化は対象外で、大舵角・失速付近での実機精度は未検証です。翼胴だけのフラップケースには、同じ機体・飛行条件で尾翼を含むケースを入力内に残してください。対応する全機を特定できなかった条件は実行ログとExcelで理由を確認できます。

A plain elevator uses the original DATCOM control increments. For wing flaps and ailerons, the bundled AVL 3.52 solves the wing and both tails together at the specified left and right deflections. At each angle of attack, the difference in force and moment between deflected and neutral controls is added to the original DATCOM whole-aircraft neutral result. The table identifies this estimate as DATCOM whole aircraft plus AVL control increments. The estimate excludes changes in fuselage loading and viscous drag caused by deflection. Accuracy at large deflections and near stall has not been verified against an actual aircraft. For a wing–body flap case, keep a matching case with the tails in the input at the same flight condition. If the complete aircraft cannot be identified, the run log and Excel export give the reason.

舵固定の中立点と静的余裕を求めるには、機体ファイルを開き、「舵固定の中立点・静的余裕を追加解析」を選んで「Original DATCOMで計算」を押します。「結果・グラフ」→「全量一覧（全条件）」で「昇降舵 +6°」のように検索すると、その舵角を固定した迎角別の値が表示されます。各行の「計算の根拠」に全機 CM・CN と微分に使った3迎角、Excel の「舵固定解析」に固定舵角・出典・各増分が入ります。

To calculate the stick-fixed neutral point and static margin, open an aircraft, enable the additional stick-fixed analysis and run Original DATCOM. In **Results and plots → All quantities and conditions**, search for an elevator setting such as +6° to see the results at each angle of attack with that deflection held fixed. Each row’s calculation details identify the whole-aircraft CM and CN and the three angles used for differentiation. The Excel **Stick-fixed analysis** sheet records the fixed deflection, source and individual increments.

全機ケースの単純昇降舵（SYMFLP、FTYPE=1）では、入力した各舵角を自動評価します。舵角を保持し、線形揚力域で原版のモーメント増分・揚力増分・抗力増分を適用します。原版のモーメント増分は舵角ごとに一定のため、モーメントの勾配は操舵中立と同じになります。静的余裕に現れる差には法線力勾配の変化が反映されます。大舵角での剥離や実機の安定限界はこの手法の検証範囲外です。

For a whole-aircraft case with a plain elevator (`SYMFLP`, `FTYPE=1`), the application evaluates each specified deflection. In the linear lift range it holds the deflection fixed and applies the original moment, lift and drag increments. At a given deflection the original moment increment is constant with angle of attack, so the moment slope equals the neutral-control slope. Changes in normal-force slope affect the resulting static margin. The method has not been validated for separation at large deflections or for the stability limits of a real aircraft.

主翼フラップやエルロンを固定した条件は、全機ポーラがある場合に評価できます。操舵中立の全機ケースを一度追加解析し、「固定舵角ポーラ CSV」→「現在の全機条件でCSV雛形を保存」を選びます。雛形の対象行に `surface`（`flap`、`aileron`、`elevator`）、左右の固定舵角（度、後縁下げが正）、データの出典、全機の `cm` と `cn` を記入します。CM は雛形の重心まわりで機首上げ正、CN は機体法線上向き正、両者とも共通 SREF、CM の基準翼弦は CBARR です。同じ高度・速度・形状・重心・迎角の測定または解析で得た全機係数を用いてください。同じ舵角で連続3迎角が必要です。別の舵角は対象行を複製して入力できます。「全機 CM・CN を読み込む」から選択して再計算すると、結果に「外部全機ポーラ」と出典が付きます。

You can also evaluate fixed wing-flap or aileron settings from a whole-aircraft polar. Run the additional analysis once on the neutral-control whole-aircraft case, then save a template for the current conditions from **Fixed-control polar (CSV)**. In each applicable row, enter `surface` (`flap`, `aileron` or `elevator`), the left and right deflections in degrees (trailing edge down positive), the data source, and whole-aircraft `cm` and `cn`. CM is positive nose-up about the template CG and CN positive upward normal to the body. Both use the common SREF, and CM uses CBARR as its reference chord. Use measurements or calculations at matching altitude, speed, geometry, CG and angles of attack. Supply three consecutive angles of attack per fixed deflection. Duplicate the relevant rows for other deflections. Choose **Import complete-aircraft CM and CN…** and rerun to see the external whole-aircraft polar identified with its source.

このオプションは主翼・胴体・水平尾翼・垂直尾翼を明示した通常尾翼機の、亜音速・自由大気・推力効果なしの条件で使用します。入力原点から後方に測った中立点と、実重心から中立点までの距離を主翼全体の平均空力翼弦で割った静的余裕を表示します。局所推定には非負の異なる迎角を昇順に3点以上指定してください。評価したい迎角の近くに点を置くと、その付近の勾配を評価できます。端の迎角は片側3点を使います。指定速度での水平飛行迎角とトリムは別途求める必要があります。

Use this option for a conventional aircraft with explicit wing, fuselage, horizontal tail and vertical tail, in subsonic free air without thrust effects. Neutral-point position is measured aft from the input datum. Static margin is the distance from the actual CG to the neutral point divided by the mean aerodynamic chord of the complete wing. For a local estimate, supply at least three distinct, nonnegative angles of attack in ascending order. Place points near the angle of interest. Endpoints use three points on one side. The level-flight angle of attack at the specified speed and the trim condition must be determined separately.

開発用の観測エンジンは `python scripts/build_fixed_stick_observer.py` で再生成できます。通常のWindowsパッケージ作成時にも必要に応じて生成します。元の計算式を保持した観測用ビルドで、印字直前のCM・CN・基準寸法を採取します。通常のエンジンと同じ入力で `datcom.out` がバイト一致した実行だけを採用します。計算の定義・出典・制限は `data/method_registry/native-fixed-stick.json` に収録しています。

Developers can rebuild the observer engine with `python scripts/build_fixed_stick_observer.py`. The Windows packaging process also builds it when needed. It retains the original equations and records CM, CN and reference dimensions immediately before printing. An observer run is accepted only when its `datcom.out` matches the standard engine’s output byte for byte on the same input. Definitions, sources and limitations are in `data/method_registry/native-fixed-stick.json`.

<a name="入力形状でフラップ補助翼昇降舵を設定する"></a>

### 入力形状でフラップ・補助翼・昇降舵を設定する / Set up flaps, ailerons and elevators in the geometry view

1. 「入力形状を表示」で基になるケースを選び、「操舵面を追加・編集…」を開きます。単一の直線テーパー主翼・水平尾翼に対応します。<br>In the geometry window, select the base case and open **Add or edit control surfaces…**. This editor supports single-panel, straight-tapered wings and horizontal tails.
2. 舵面の内外端を露出半幅の割合（翼根0%、翼端100%）、弦長を各位置の翼弦に対する割合で入力します。「中心線からの実寸」でも設定できます。初期寸法は編集用の例です。<br>Enter the inboard and outboard ends as percentages of exposed semispan (root 0%, tip 100%), and the control chord as a percentage of local chord at each end. You can also enter actual distances from the centerline. The initial dimensions are editable examples.
3. 舵角は後縁下げを正として度で入力します。補助翼の左に `-10, 0, 10` と入力すると、右は自動で `10, 0, -10` になります。「差動エルロン」を選ぶと右の舵角の大きさを個別に入力でき、向きは常に左の逆です。フラップは左右共通の欄に入力し、例えば `15` なら両翼とも15°下がります。翼型後縁の値には既存入力またはNACA翼型座標からの値を使用します。翼型が未指定の場合は資料値が必要です。<br>Enter deflections in degrees, positive trailing edge down. Left aileron values of `-10, 0, 10` produce right values of `10, 0, -10`. Differential ailerons allow a separate right-side magnitude while keeping the opposite direction. Flaps share one setting, so `15` lowers both sides by 15°. Trailing-edge airfoil data come from the existing input or NACA coordinates. If the airfoil is unspecified, supply documented values.
4. 「操舵ケースを追加」で元の入力を複製します。原版の割当に合わせ、主翼フラップの複製では水平尾翼を外します。既存舵面はそのケースで更新できます。<br>Add the control case to duplicate the base input. The wing-flap copy omits the horizontal tail to follow the original engine’s control assignment. You can update an existing control surface in its own case.
5. 形状ウィンドウでケースと舵角を選ぶと、そのケースの舵面とヒンジ線、後縁の上下を3Dと三面図で確認できます。舵面の入力を保存するときは、メイン画面の「入力を保存…」を選びます。<br>Choose the case and deflection in the geometry window to inspect the hinge line and trailing-edge movement in 3D and in the three views. Save the input from the main window to keep the changes.

<a name="開発者向けWindowsでソースから起動する"></a>

## 開発者向け：Windowsでソースから起動する / Run from source on Windows

検証対象はWindows x64、CPython 3.11 x64、MSYS2 UCRT64版GNU Fortranです。以下はリポジトリの最上位で実行するPowerShellコマンドです。ビルドツールは [MSYS2](https://www.msys2.org/) のUCRT64シェルで `pacman -S --needed mingw-w64-ucrt-x86_64-gcc-fortran mingw-w64-ucrt-x86_64-binutils` で導入できます。

The tested environment is Windows x64, CPython 3.11 x64 and GNU Fortran from MSYS2 UCRT64. Run the PowerShell commands below from the repository root. In the [MSYS2](https://www.msys2.org/) UCRT64 shell, install the build tools with `pacman -S --needed mingw-w64-ucrt-x86_64-gcc-fortran mingw-w64-ucrt-x86_64-binutils`.

```powershell
$env:Path = "C:\msys64\ucrt64\bin;$env:Path"
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-windows.lock
.\.venv\Scripts\python.exe -m pip install --no-build-isolation -e .
.\.venv\Scripts\python.exe scripts/build_native_engine.py --compiler gfortran
.\.venv\Scripts\python.exe scripts/build_fixed_stick_observer.py --compiler gfortran
.\.venv\Scripts\python.exe scripts/run_gui.py
```

初回にFortranからエンジンを作成します。次回からは最後のコマンドで起動できます。エンジンの入力元とDLLはSHA-256で検査されます。通常の開発はリポジトリ内での編集可能インストールに対応しています。

Build the engine from Fortran on first use. For later sessions, run the last command. The engine build inputs and DLLs are checked using SHA-256. The editable installation lets you develop directly in the repository.

<a name="最初の計算"></a>

## 最初の計算 / Run your first calculation

1. 「開く」→「サンプルデータ」から CH650 または Me262A1a を選びます。自分で作成したファイルは「開く」→「入力ファイルを開く…」で読み込みます。<br>Choose **Open → Sample aircraft** and select CH650 or Me262A1a. For your own file, choose **Open → Open input file…**.
2. 「入力形状」で形状と飛行条件を確認し、「Original DATCOMで計算」を押します。<br>Check the geometry and flight conditions in the input view, then run Original DATCOM.
3. 「結果・グラフ」で機体全体または部品を選び、迎角ごとの値を確認します。「計算記録」→「計算の根拠」で元の出力行と単位を確認できます。<br>In **Results and plots**, select the complete aircraft or a component and inspect the values at each angle of attack. **Run records → Calculation details** shows the original output line and units.

プロペラやジェットを入力して計算したら、「結果・グラフ」でケース、飛行条件、機体構成を開き、「プロペラ動力込み（縦特性）」または「ジェット動力込み（縦特性）」の静特性表を選びます。同じ条件に「基準表（動力補正の記載なし）」があれば、両方を切り替えて係数とグラフを比較できます。「全量一覧」の検索欄には「動力込み」と入力できます。動力のラベルは原版がそのページの縦特性に対して印字したもので、個別エンジンの推力や全列への補正を表すものではありません。

For a run with propeller or jet inputs, expand the case, flight condition and configuration in **Results and plots**. Select the static table marked **Propeller power effects (longitudinal)** or **Jet power effects (longitudinal)**. If the same condition also has a reference table without a power annotation, switch between the two to compare coefficients and plots. Search for “power effects” in the all-quantities view. The label reproduces the original engine’s indication for longitudinal characteristics on that page. It does not establish individual engine thrust or a correction to every column.

実数欄には `0` や `5` と入力できます。既存の `.mdair` や `.inp` も、保存・計算時に実数欄を原版用の `0.0` や `5.0` に整形します。配列の添字、繰返し回数、NACA翼型番号は整数のまま扱います。

You can type `0` or `5` in real-number fields. When saving or running an existing `.mdair` or `.inp`, the application also formats real values as `0.0` or `5.0` for the original engine. Array indices, repetition counts and NACA airfoil numbers retain their integer form.

操作と出力の説明は[利用ガイド](data/native_backend/DISTRIBUTION_README.txt)を参照してください。

See the [user guide](data/native_backend/DISTRIBUTION_README.txt) for operating and output instructions.

<a name="胴体の断面と三面図の下絵"></a>

## 胴体の断面と三面図の下絵 / Fuselage sections and reference images

「入力形状」で「胴体」を選ぶと、3Dと「三面図（正投影）」で同じ断面を編集できます。

Select the fuselage in the geometry window to edit the same cross-sections in 3D and in **Three-view (orthographic)**.

1. 断面線をクリックするか、断面番号のリストから編集位置を選びます。選択した断面が橙色になります。<br>Click a section outline or select its station number from the list. The selected section turns orange.
2. 色付きの丸をドラッグします。側面では前後位置 `X` と上端 `ZU`・下端 `ZL`、上面では前後位置と半幅 `R` を調整できます。寸法表に数値を直接入力しても反映されます。面積で定義した断面は寸法表の `S` で幅を調整します。<br>Drag the colored handles. The side view adjusts station `X` and the upper and lower coordinates `ZU` and `ZL`. The top view adjusts station and half-width `R`. You can also enter dimensions directly in the table. For an area-defined section, edit `S` to adjust its width.
3. 「間に追加」で隣との中間に、上面・左側面では断面間のダブルクリックで指定位置に追加できます。入力済みの各列を隣接する断面から線形補間します。「断面を削除」で選択断面を削除し、「元に戻す」で直前の編集を取り消せます。<br>Insert a section halfway to the next one, or double-click between sections in the top or left view to insert one at the clicked station. Each populated column is interpolated linearly between its neighbors. Delete the selected section or use Undo to reverse the latest edit.
4. 機首より前・尾端より後に追加するときや、面積・周長を一括入力するときは「胴体断面を編集…」を開きます。断面は前後位置が昇順の2～20個です。図上の編集は DATCOM の BODY 入力に反映され、「入力を保存…」で保存できます。<br>Open the fuselage section editor to add a station ahead of the nose or behind the tail, or to enter areas and perimeters together. Specify 2–20 stations in ascending longitudinal order. Graphical edits update the DATCOM BODY input. Save the input to keep them.

平らな床や角丸のキャビンを作るには、幅と高さのある断面を選び「輪郭点を編集…」を開きます。「平床・角丸から編集」を選び、右半分の点をドラッグするか Y/Z 座標を入力してください。左半分は鏡映されます。隣の点を同じ高さにすると水平な辺になります。「辺に点を追加」または辺をダブルクリックすると、丸みを細かく調整できます。「OK」で3Dと三面図に反映します。輪郭は直線でつないだ多角形で、最大64点を右側に指定できます。

For a flat floor or rounded cabin corners, choose a section with width and height and open the contour-point editor. Start from the flat-floor, rounded-corner profile. Drag points on the right half or enter their Y and Z coordinates. The left half mirrors the right. Set adjacent points to equal heights for a horizontal edge. Add a point to an edge, or double-click it, to refine a corner. Choose **OK** to update the 3D and orthographic views. The contour joins points with straight segments and accepts up to 64 points on the right side.

輪郭を再編集するときは「機体入力を保存」で **Modern DATCOM 機体（.mdair）** を選びます。Original DATCOM 用の **.inp** には各断面の前後位置、半幅、面積、周長、上端・下端を出力します。原版へ渡す面積と周長は、左右を合わせた断面の幾何量です。従来の半幅または面積だけで指定した隣接断面を明示値へ展開する際は、原版 INPUTB の楕円断面の面積・周長の規則を使います。

To edit the contour again, save the aircraft as **Modern DATCOM aircraft (.mdair)**. An Original DATCOM **.inp** contains station, half-width, area, perimeter and upper and lower coordinates for each section. Area and perimeter are calculated for the complete mirrored section. When converting adjacent sections defined only by half-width or area into explicit values, the application uses the original INPUTB rules for elliptical section area and perimeter.

- 「入力形状」の胴体は各断面の位置 `X`、半幅 `R`、上下の座標 `ZU/ZL` を使って描きます。上下端を省略した場合、高さは幅と楕円比 `ELLIP`（高さ÷幅、既定値1）で決まります。`R` を与えず面積 `S` を与えた場合は、指定した上下端または楕円比から表示用の楕円を求めます。独立した `R/S/P` から任意の断面輪郭は一意に決まらないため、幅と上下端を優先した楕円近似で表示します。<br>The fuselage preview uses station `X`, half-width `R` and vertical coordinates `ZU/ZL`. If the vertical limits are omitted, height follows from the width and `ELLIP` (height divided by width, default 1). When area `S` is given without `R`, the display ellipse uses the specified vertical limits or aspect ratio. Independent `R/S/P` values do not uniquely define an outline, so the elliptical preview prioritizes width and vertical limits.
- 「入力形状」→「三面図（正投影）」→「下絵を設定…」で、上面・正面・左側面を選び、各図の画像を開きます。「画像全幅」に画像の左右端に相当する長さをメートルで指定します。画像に余白がある場合は余白の分も含めます。位置は機体の共通原点を基準に入力できます。<br>In **Three-view (orthographic) → Reference images…**, choose the top, front or left view and open its image. Enter the real-world width in meters represented by the full image, including its margins. Position it relative to the common aircraft datum.
- 「下絵の大きさ」の **拡大 ×1.25／縮小 ×0.8** で、選んだ図の画像だけを中心位置を保って拡縮できます。「下絵の重なり順」で **モデルの前面／背面** を図ごとに選べます。前面にして不透明度を下げると、写真の輪郭を機体に重ねて確認できます。従来の設定ファイルは背面で開きます。<br>Enlarge by ×1.25 or reduce by ×0.8 to scale the selected image around its center. Each view can place its image in front of or behind the model. Reduce the foreground image opacity to compare a photo outline with the model. Older settings open with the image behind the model.
- 図の上で **Shift＋左ドラッグ**すると下絵だけを移動し、**Shift＋ホイール**でも画像を拡縮できます。通常のドラッグ・ホイールでは機体と下絵が一緒に動きます。<br>Use **Shift + left drag** to move the image alone and **Shift + mouse wheel** to scale it. Ordinary dragging and scrolling move or scale the model and image together.
- 「回転角（時計回り＋）」に度数を入力すると、画像中心を固定して下絵だけが回転します。正の値で時計回り、負の値で反時計回り、0°で元の向きです。上面・正面・左側面を個別に設定できます。<br>Enter a rotation in degrees about the image center. Positive angles rotate clockwise, negative angles counterclockwise, and 0° restores the original orientation. Set rotation independently for the top, front and left views.
- 別の入力を開く前や終了前に「下絵設定を保存…」で3方向の設定をJSONに保存できます。再開時は「下絵設定を開く…」で復元します。画像への参照を保存するため、設定ファイルを移す際は元画像も同じ位置関係で移してください。下絵はDATCOMの計算入力に含まれません。<br>Before opening another input or exiting, save the three views’ image settings as JSON. Reopen the settings to restore them. The JSON references the original image files, so preserve their relative locations when moving them. Reference images are excluded from DATCOM calculation input.

<a name="開発検証配布ビルド"></a>

## 開発・検証・配布ビルド / Development, verification and distribution builds

```powershell
$env:QT_QPA_PLATFORM = "offscreen"
.\.venv\Scripts\python.exe -m unittest discover -s tests
.\.venv\Scripts\python.exe scripts/run_gui.py --native-smoke-report build/source/smoke.json
.\.venv\Scripts\python.exe scripts/build_original_windows.py --dist dist/release
$exe = (Resolve-Path dist/release/ModernDATCOM/ModernDATCOM.exe).Path
$p = Start-Process $exe -ArgumentList "--native-smoke-report","build/packaged/smoke.json" -Wait -PassThru
if ($p.ExitCode -ne 0) { throw "Packaged smoke test failed" }
Remove-Item Env:QT_QPA_PLATFORM
```

ビルドには新しい出力フォルダを指定してください。利用者は配布フォルダ内の `ModernDATCOM.exe` を起動します。`_internal` を含む同じフォルダ一式が必要です。利用者側のPython・Fortranのインストールは不要です。

Choose a fresh output directory for each build. Users start `ModernDATCOM.exe` from the distributed folder, which must stay together with its `_internal` directory. End users do not need to install Python or Fortran.

<a name="ソースの構成"></a>

## ソースの構成 / Source tree

| 場所 / Path | 内容 / Description |
| --- | --- |
| `src/modern_datcom/gui/original_app.py` | GUIエントリーポイント<br>GUI entry point |
| `src/modern_datcom/native_backend.py` | 原版の起動、入力・出力・ログの保存<br>Runs the original engine and archives inputs, outputs and logs |
| `src/modern_datcom/validation/` | 出力パーサー、Fortranビルド補助<br>Output parser and Fortran build helpers |
| `data/native_backend/` | 2機の教材、全入力項目カタログ、配布案内<br>Two sample aircraft, the input catalog and distribution instructions |
| `references/digital_datcom/` | ビルドに使う原版ソースと配布元の説明<br>Original sources used for the build and information on their distributor |
| `references/validation/` | Windows・Linux別の原版11例の入力と期待出力<br>Inputs and expected outputs for the 11 original examples, with separate Windows and Linux references |
| `tests/` | 原版GUI、計算実行、結果表示・出力の回帰テスト<br>Regression tests for the original-engine GUI, engine execution, result display and exports |

この公開ツリーの範囲はOriginal Digital DATCOMを使う現行版です。研究用の旧Pure Pythonアプリは別系統です。自作コード・UI・テストには[MIT License](LICENSE)が適用されます。原版・外部ライブラリ・データの出典は[第三者表示](THIRD_PARTY_NOTICES.md)、変更の検証手順は[開発ガイド](CONTRIBUTING.md)に記載しています。

This public tree contains the current workbench that runs Original Digital DATCOM. The earlier pure-Python research application is maintained separately. The project’s own code, UI and tests use the [MIT License](LICENSE). See the [third-party notices](THIRD_PARTY_NOTICES.md) for the original engine, libraries and data, and the [development guide](CONTRIBUTING.md) for change verification.

<a name="舵角別の全機係数と条件付き重心範囲"></a>

## 舵角別の全機係数と条件付き重心範囲 / Whole-aircraft coefficients by control deflection and conditional CG range

「舵角別の全機解析」で各迎角の CL・CD・Cm・CN・CA・CY・ロール Cl・ヨー Cn を表示します。「結果・グラフ」の全量一覧で舵面名や「重心範囲」を検索できます。Excel は「舵固定解析」「重心範囲」を参照してください。

The complete-aircraft control-deflection analysis displays CL, CD, Cm, CN, CA, CY, rolling-moment coefficient Cl and yawing-moment coefficient Cn at each angle of attack. Search the all-quantities view by control surface or CG range. In Excel, see the stick-fixed analysis and CG range worksheets.

重心範囲は同一の全機形態・飛行条件について昇降舵を異なる2角以上指定し、局所勾配を評価できる非負迎角を3点以上指定して求めます。「重心範囲の条件…」で必要な最小静的余裕と、その重量・形態で飛行規程が定める重心前限・後限を指定できます。初期値の0%は中立境界を含みます。各迎角で昇降舵のサンプル間を補間して空力ピッチ釣合いが取れる範囲を求め、全舵角で要求静的余裕を保つ範囲と交差させます。全非負迎角の共通範囲も別行に表示します。重量と揚力の釣合い、離着陸、操舵力、失速、推力込みの運用限界は別途検証が必要です。

For the same whole-aircraft configuration and flight condition, specify at least two distinct elevator deflections and three or more nonnegative angles of attack suitable for estimating local slopes. Under **CG envelope conditions…**, enter the required minimum static margin and, optionally, the flight-manual forward and aft CG limits for the weight and configuration. The default 0% margin includes neutral stability. At each angle of attack, the calculation interpolates between elevator samples to find the CG range permitting aerodynamic pitch equilibrium, then intersects it with the range that meets the required static margin at every deflection. A separate row gives the common range across all nonnegative angles of attack. Weight–lift equilibrium, takeoff and landing, control forces, stall and operating limits with thrust require separate verification.
