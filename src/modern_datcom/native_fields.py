"""Native input glossary. Volume I §§3.2–3.4, figures 5–22 and PDAS namelist.pdf.

Dimensions describe only verified GUI conversions. Other inputs keep their
original card representation, including slopes, roughness and atmospheric data.
"""
import math
import re

CATALOG = {}


def _fields(groups, entries):
    for group in groups.split():
        fields = CATALOG.setdefault(group, {})
        for line in entries.strip().splitlines():
            name, kind, meaning = line.split(None, 2)
            fields[name] = (kind, meaning)


_fields("FLTCON", """
NMACH - 計算するマッハ数または速度の個数
MACH - 飛行速度と現地音速の比（マッハ数）
NALPHA - 迎角の個数
ALSCHD angle 計算する飛行迎角の一覧
ALT length 飛行高度
NALT - 大気条件の個数
RNNUB - 単位長さ当たりのレイノルズ数（DIM M/CM: 1/m、FT/IN: 1/ft）。速度・高度ボタンで設定可
PINF - 自由流の静圧
TINF - 自由流の静温
VINF - 自由流の速度
GAMMA angle 飛行経路角
WT weight 飛行時の機体総重量。kg・lbmは標準重力で重量に換算します。
LOOP - Machと高度を組み合わせる順序（1 同時、2 高度固定、3 Mach固定）
HYPERS - 極超音速解析の選択
STMACH - 亜音速法を使うMachの上限
TSMACH - 超音速法を使うMachの下限
TR - 揚力依存抵抗を求める際の遷移条件
""")
_fields("OPTINS", """
SREF area 空力係数の基準面積
CBARR length 縦のモーメント係数に用いる基準翼弦長
BLREF length 横・方向モーメント係数に用いる基準長さ
ROUGFC - 等価砂粒粗さ（原版の粗さ単位）
""")
_fields("GRNDEF", """
NGH - 計算する対地高さの個数
GRDHT length 地面から機体基準面までの高さ
""")
_fields("SYNTHS", """
XCG length 共通原点から重心までの前後位置
ZCG length 基準面から重心までの高さ
XW length 主翼の理論翼根前縁の前後位置
ZW length 主翼の理論翼根前縁の高さ
ALIW angle 主翼の翼根取付角
XH length 水平尾翼の理論翼根前縁の前後位置
ZH length 水平尾翼の理論翼根前縁の高さ
ALIH angle 水平尾翼の翼根取付角
HINAX length 水平尾翼のヒンジ軸の前後位置
XV length 垂直尾翼の理論翼根前縁の前後位置
ZV length 垂直尾翼の理論翼根前縁の高さ
XVF length 腹びれの理論翼根前縁の前後位置
ZVF length 腹びれの理論翼根前縁の高さ
VERTUP - 垂直翼面が基準面の上側にあるか
SCALE - 入力寸法の幾何縮尺
""")
_fields("BODY", """
NX - 胴体を定義する断面数
X length 各断面の前後位置（共通原点から後方正）
R length 各断面の平面形半幅（円断面なら半径）
S area 各断面の断面積
P length 各断面の周長
ZU length 各断面の上面位置
ZL length 各断面の下面位置
METHOD - 胴体計算法（1 従来法、2 Jorgensen法）
ELLIP - 胴体断面の楕円比（1 は円断面）
BLN length 機首部の長さ
BLA length 円筒状の後胴部分の長さ
DS length 機首先端の鈍頭直径
BNOSE - 機首形状（1 円錐、2 オジャイブ）
BTAIL - 尾端形状（1 円錐、2 オジャイブ）
ITYPE - 面積法則の適用と翼の形式を指定する区分
""")
_fields("WGPLNF HTPLNF VTPLNF VFPLNF", """
CHRDR length 理論翼根弦長
CHRDTP length 翼端弦長
CHRDBP length 平面形折れ点での弦長
SSPN length 理論翼根から翼端までの半幅
SSPNE length 露出翼根から翼端までの半幅
SSPNOP length 外翼パネルの半幅
SSPNDD length 上反角を持つ外翼部分の半幅
SAVSI angle 内翼の後退角（CHSTATの線で測定）
SAVSO angle 外翼の後退角（CHSTATの線で測定）
CHSTAT - 後退角を測る翼弦上の位置（前縁0、後縁1）
SWAFP angle 翼の零揚力角
TWISTA angle 翼のねじり角（前縁下げは負）
DHDADI angle 内翼の上反角
DHDADO angle 外翼の上反角
TYPE - 平面形の区分（1 直線テーパー、2 ダブルデルタ、3 クランク）
SHB area 水平尾翼露出翼根の前後縁からのマッハ線間にある胴体側面積
SEXT area 同じマッハ線間の延長胴体側面積
RLPH length 重心からSHBの図心までの前後距離（後方正）
""")
_fields("WGSCHR HTSCHR VTSCHR VFSCHR", """
TOVC - 最大翼厚と翼弦長の比
TOVCO - 外翼の最大翼厚比
XOVC - 最大翼厚の翼弦方向位置（翼弦比）
XOVCO - 外翼の最大翼厚位置（翼弦比）
DELTAY - 翼弦6%位置と15%位置の翼型縦座標差（翼弦の%）
CLI - 翼型の設計揚力係数
ALPHAI angle 設計揚力係数に対応する翼型迎角
CLALPA - 各Machでの翼型揚力傾斜（1/度）
CLAMO - Mach 0での翼型揚力傾斜（1/度）
CLMAX - 各Machでの翼型最大揚力係数
CLMAXL - Mach 0での翼型最大揚力係数
CMO - 零揚力時の翼型ピッチングモーメント係数
CMOT - 外翼の零揚力時ピッチングモーメント係数
ALPHA0 angle 翼型の零揚力角
CAMBER - 翼型にキャンバーがあるか
LERI - 内翼の前縁半径と翼弦長の比
LERO - 外翼の前縁半径と翼弦長の比
TCEFF - 平面形の有効翼厚比
ARCL - アスペクト比の分類に用いる値
XAC - 翼型空力中心の翼弦方向位置（翼弦比）
DWASH - ダウンウォッシュ計算法の選択
TYPEIN - 翼型座標の方式（上下表面／中心線と厚み）
NPTS - 入力する翼型座標点の個数
XCORD - 翼型の翼弦方向座標（翼弦比）
YUPPER - 翼型上面高さ（翼弦比）
YLOWER - 翼型下面高さ（翼弦比）
MEAN - 翼型中心線高さ（翼弦比）
THICK - 翼型の厚さ分布（翼弦比）
""")
_fields("SYMFLP ASYFLP", """
CHRDFI length 操舵面の内端での弦長
CHRDFO length 操舵面の外端での弦長
SPANFI length 対称面から操舵面内端までの距離
SPANFO length 対称面から操舵面外端までの距離
NDELTA - 操舵条件の個数
PHETE - 翼弦90%・99%位置で求める後縁角の正接
""")
_fields("SYMFLP", """
DELTA angle 主流方向に測ったフラップ舵角
PHETEP - 翼弦95%・99%位置で求める後縁角の正接
FTYPE - 対称フラップの形式番号
NTYPE - フラップ前縁の形状区分
CB length バランス部の平均翼弦長
TC length ヒンジ線上での操舵面の平均厚さ
""")
_fields("ASYFLP", """
DELTAL angle 左側の補助翼または全遊動尾翼の舵角
DELTAR angle 右側の補助翼または全遊動尾翼の舵角
DELTAD - デフレクタの投影高さ（翼弦比）
DELTAS - スポイラーの投影高さ（翼弦比）
STYPE - 非対称操舵面の形式番号
XSOC - 翼前縁からスポイラーのリップまでの距離（翼弦比）
XSPRME - 翼前縁からスポイラーヒンジまでの距離（翼弦比）
""")
_fields("TVTPAN", """
BVP length 支持翼面より上に露出した垂直翼のスパン
BV length 垂直翼のスパン
BDV length 垂直翼平均空力翼弦の25%位置での胴体高さ
BH length 左右の垂直翼の間隔
SV area 垂直翼一枚の平面形面積
VPHITE angle 垂直翼の翼型後縁の全角
VLP length 重心から垂直翼平均空力翼弦の25%位置までの前後距離
ZP length 重心と垂直翼平均空力翼弦の高低差
""")
_fields("PROPWR", """
AIETLP angle プロペラ推力軸の取付角
BAPR75 angle 半径75%でのプロペラ翼角
CROT - プロペラの逆回転組合せの指定
ENGFCT - プロペラ法線力の経験係数
NENGSP - プロペラエンジン数
NOPBPE - プロペラ一基のブレード数
PHALOC length プロペラハブの前後位置
PHVLOC length プロペラハブの高さ
PRPRAD length プロペラ半径
THSTCP - プロペラ推力係数
YP length エンジンの横方向位置
""")
_fields("JETPWR", """
AIETLJ angle ジェット推力軸の取付角
NENGSJ - ジェットエンジン数
THSTCJ - ジェット推力係数
JIALOC length 吸入口の前後位置
JEVLOC length 噴出口の高さ
JEALOC length 噴出口の前後位置
JINLTA area 吸入口の面積
JEANGL angle 噴流の膨張角
JEVELO - 噴出口での流速
JESTMP - 噴出口での静温
JETOTP - 噴出口での全圧
AMBTMP - 周囲の静温
AMBSTP - 周囲の静圧
JERAD length 噴出口半径
JELLOC length 噴出口の横方向位置
""")
_fields("LARWB", """
AR - 翼面のアスペクト比
BB length 基部の最大幅（横方向の基準長）
BLF - 基部に非揚力面後方の領域があるか
DELTEP - 鋭い前縁を表すパラメータ
HB length 基部の最大高さ
L length 縦方向の基準とする胴体長
PERBAS length 基部の周長
ROUNDN - 機首が丸いか
SBASE area 基部面積
SBS area 機体の側面投影面積
SBSLB area 胴体長20%位置より前の側面投影面積
SFRONT area 正面投影面積
SREF area 基準となる平面形面積
SWET area 基部を除いた濡れ面積
THETAD angle 翼の半頂角
XCENSB length 機首から側面投影面積の図心までの距離
XCENW length 機首から平面形の図心までの距離
XCG length 機首から重心までの前後距離
ZB length 基部の図心と胴体基準面との高低差
""")
_fields("TRNJET", """
ALPHA angle 姿勢角の時系列
CC - ノズル流量係数
FC - トリムに必要な操縦力の時系列
GP - 噴流ガスの比熱比
ISP - 真空比推力
LAMNRJ - ノズル位置での境界層が層流か
LFP length 平板前縁からノズルまでの距離
ME - ノズル出口Mach
NT - 時系列データ点数
PHE angle 表面法線から測ったノズル中心線の傾き
SPAN length 流れに直交するノズル幅
TIME - 時刻の一覧
""")
_fields("HYPEFF", """
ALITD length 飛行高度
XHL length 前縁から操舵面ヒンジ線までの距離
TWOTI - 壁温と自由流静温の比
CF length 操舵面の弦長
HDELTA angle 操舵面の舵角（後縁下げが正）
HNDLTA - 入力する舵角数
LAMNR - ヒンジ位置の境界層が層流か
""")
_fields("CONTAB", """
TTYPE - タブの形式（1 コントロール、2 トリム、3 両方）
CFITC length コントロールタブの内端翼弦長
CFOTC length コントロールタブの外端翼弦長
BITC length コントロールタブ内端のスパン方向位置
BOTC length コントロールタブ外端のスパン方向位置
CFITT length トリムタブの内端翼弦長
CFOTT length トリムタブの外端翼弦長
BITT length トリムタブ内端のスパン方向位置
BOTT length トリムタブ外端のスパン方向位置
B1 - 操舵面ヒンジモーメント係数の舵角微係数（1/度）
B2 - 操舵面ヒンジモーメント係数のコントロールタブ角微係数（1/度）
B3 - 操舵面ヒンジモーメント係数の迎角微係数（1/度）
B4 - 操舵面ヒンジモーメント係数のトリムタブ角微係数（1/度）
D1 - コントロールタブのヒンジモーメント係数の操舵面舵角微係数（1/度）
D2 - コントロールタブのヒンジモーメント係数のタブ角微係数（1/度）
D3 - コントロールタブのヒンジモーメント係数の迎角微係数（1/度）
KS - タブばねの効き
GCMAX - 操縦桿の最大ギアリング
""")
_fields("SYMFLP", """
CPRMEI length フラップ内端での翼の全弦長
CPRMEO length フラップ外端での翼の全弦長
SCLD - 操舵による断面揚力係数の増分
SCMD - 操舵による断面ピッチングモーメント係数の増分
CMU - 二次元噴流運動量係数
DELJET angle ジェットの偏向角
JETFLP - ジェットフラップの形式番号
EFFJET angle 有効噴流偏向角
""")
_fields("ASYFLP", """
HSOC - 翼型中心線から測るスポイラーの投影高さ（翼弦比）
""")
_fields("PROPWR", """
BWAPR3 length プロペラ半径30%位置のブレード幅
BWAPR6 length プロペラ半径60%位置のブレード幅
BWAPR9 length プロペラ半径90%位置のブレード幅
""")
_fields("EXPR", """
CDV - 垂直尾翼の零揚力抗力係数（実験入力）
DEODA - 迎角に対する吹き下ろし角の変化率（実験入力）
EPSLON angle 吹き下ろし角（実験入力）
QOQINF - 水平尾翼位置の動圧と自由流動圧の比（実験入力）
""")
# PDAS namelist.pdf pp13-14; retain unresolved fields as such rather than
# inventing definitions. Source XNAM LEN/LDM provides the authoritative types.
_fields("WGSCHR HTSCHR VTSCHR VFSCHR", """
KSHARP - sharp-nose用の造波抵抗係数（namelist.pdf p13）
YCM - 翼型最大キャンバー（翼弦比、namelist.pdf p13）
CLD - Mach 1設計用の円錐キャンバー設計揚力係数（namelist.pdf p13）
""")
CATALOG['FLTCON']['ALPHA']=CATALOG['FLTCON']['ALSCHD']
for name in ('YV','YF','PHIV','PHIF'):
    CATALOG['SYNTHS'][name]=('-', '原版入力可能。namelist.pdf p10では定義未記載：単位・適用法を原典で確認。')
for group in ("WGSCHR","HTSCHR","VTSCHR","VFSCHR"):
    for alias,original in (("CM0","CMO"),("CM0T","CMOT"),("CLAM0","CLAMO"),("ALPHAO","ALPHA0")):
        CATALOG[group][alias] = CATALOG[group][original]
for suffix, component in (("B","胴体"),("W","主翼"),("H","水平尾翼"),("WB","主翼・胴体")):
    for prefix, quantity in (("CD","抗力係数"),("CL","揚力係数"),("CM","ピッチングモーメント係数"),
                             ("CLA","揚力傾斜"),("CMA","ピッチングモーメントの迎角微係数")):
        CATALOG.setdefault("EXPR",{})[prefix+suffix] = ("-",component+"の"+quantity+"（実験入力）")
for suffix, component in (("W","主翼"),("H","水平尾翼")):
    for prefix, kind, meaning in (("ALPO","angle","零揚力角"),("ALPL","angle","直線揚力域の限界迎角"),
                                  ("ACLM","angle","最大揚力時の迎角"),("CLM","-","最大揚力係数")):
        CATALOG["EXPR"][prefix+suffix]=(kind,component+"の"+meaning+"（実験入力）")

METRES = {"ft":0.3048,"in":0.0254,"m":1.0,"cm":0.01,"mm":0.001}


def definition(field):
    group = "EXPR" if re.fullmatch(r"EXPR\d+",field.group) else field.group
    return CATALOG.get(group,{}).get(field.name.split("(")[0], ("-", "定義未登録（原版の "+field.group+" 入力表を参照）"))


def units(kind, native, length, angle, weight=None):
    """Multiplier from native literal to the selected editing unit."""
    if kind=="weight" and native in ("ft", "in", "m", "cm"):
        from .native_weight import NEWTONS, deck_force_unit
        source = deck_force_unit(native)
        target = weight or source
        return NEWTONS[source] / NEWTONS[target], target
    if kind=="angle":
        return (math.pi/180,"rad") if angle=="rad" else (1.0,"°")
    if kind in ("length","area") and native in METRES:
        target = length or native
        power = 2 if kind=="area" else 1
        return (METRES[native]/METRES[target])**power, target+("²" if power==2 else "")
    return 1.0,""


def converted(text, factor):
    if factor==1.0:
        return text
    def number(token):
        v=float(token.strip().upper().replace("D","E"))*factor
        if not math.isfinite(v):
            raise ValueError("有限の数値を入力してください。")
        return format(v,".15g")
    # Keep the user's card breaks when converting an array back to native units.
    parts = re.split(r"(,\s*)",text)
    return "".join(number(token) if i%2==0 else token for i,token in enumerate(parts))
