"""Presentation-only Digital DATCOM output definitions, shared by GUI and Excel.

Volume I section 6.1.3 pp.94-95 and 6.1.4 p.96. No aerodynamic calculation.
"""
from .ui_language import tr
from dataclasses import dataclass
from html import unescape
import re

from .native_backend import quantity_unit

def coefficient(subscript):
    return f"<i>C</i><sub><i>{subscript}</i></sub>"


# Volume I §6.1.3, printed pp.94–95 and §6.1.4, p.96.
FIELDS = {
    "ALPHA": ("<i>α</i>", tr("機体の迎角")),
    "CD": (coefficient("D"), tr("抗力係数。後方に働く抗力が正")),
    "CL": (coefficient("L"), tr("揚力係数。上向きの揚力が正")),
    "CM": (coefficient("m"), tr("ピッチングモーメント係数。機首上げが正")),
    "CN": (coefficient("N"), tr("機体軸の法線力係数。胴体に垂直な方向の力")),
    "CA": (coefficient("A"), tr("機体軸の軸力係数。胴体の前後方向に働く力")),
    "XCP": ("<i>X</i><sub>c.p.</sub>", tr("基準縦長で割った圧力中心の位置。重心より前方が正。初迎角のみの出力時や CM 未計算時は空力中心位置")),
    "CLA": (coefficient("Lα"), tr("迎角 α に対する揚力係数の変化率")),
    "CMA": (coefficient("mα"), tr("迎角 α に対するピッチングモーメント係数の変化率")),
    "CYB": (coefficient("Yβ"), tr("横滑り角 β に対する横力係数の変化率")),
    "CNB": (coefficient("nβ"), tr("横滑り角 β に対するヨーイングモーメント係数の変化率")),
    "CLB": (coefficient("ℓβ"), tr("横滑り角 β に対するローリングモーメント係数の変化率")),
    "CLQ": (coefficient("Lq"), tr("無次元ピッチ角速度に対する揚力係数の変化率")),
    "CMQ": (coefficient("mq"), tr("無次元ピッチ角速度に対するピッチングモーメント係数の変化率")),
    "CLAD": (coefficient("Lα̇"), tr("無次元迎角変化率に対する揚力係数の変化率")),
    "CMAD": (coefficient("mα̇"), tr("無次元迎角変化率に対するピッチングモーメント係数の変化率")),
    "CLP": (coefficient("ℓp"), tr("無次元ロール角速度に対するローリングモーメント係数の変化率")),
    "CYP": (coefficient("Yp"), tr("無次元ロール角速度に対する横力係数の変化率")),
    "CNP": (coefficient("np"), tr("無次元ロール角速度に対するヨーイングモーメント係数の変化率")),
    "CNR": (coefficient("nr"), tr("無次元ヨー角速度に対するヨーイングモーメント係数の変化率")),
    "CLR": (coefficient("ℓr"), tr("無次元ヨー角速度に対するローリングモーメント係数の変化率")),
    "Q/QINF": ("<i>q</i><sub>H</sub> / <i>q</i><sub>∞</sub>", tr("水平尾翼位置の動圧と自由流動圧の比")),
    "EPSLON": ("<i>ε</i><sub>H</sub>", tr("水平尾翼位置の吹き下ろし角。正なら尾翼の実効迎角が小さくなる")),
    "D(EPSLON)/D(ALPHA)": ("∂<i>ε</i> / ∂<i>α</i>", tr("機体迎角に対する、水平尾翼位置での吹き下ろし角の変化率")),
}

HEADERS = (tr("量（数学記号）"), tr("意味"), tr("Digital DATCOM記号"), tr("計算値"), tr("単位"), tr("状態"))
STATUS_LABELS = {
    "value": tr("数値あり"), "blank": tr("空欄（未出力）"), "no_datcom_method": tr("NDM（方法なし）"),
    "not_applicable": tr("NA（非該当）"), "overflow": tr("桁あふれ"), "nonfinite": tr("非有限値"),
    "not_printed": tr("今回の出力に記載なし"), "additional_analysis": tr("追加解析が必要（未計算）"),
    "not_standard_output": tr("原版の標準出力なし"), "raw_only": tr("原文参照（未構造化）"),
}


def symbol_parts(symbol):
    """Text runs with subscript identity, without depending on a GUI/font engine."""
    return tuple((unescape(re.sub(r"<[^>]+>", "", part)), part.startswith("<sub>"))
                 for part in re.split(r"(<sub>.*?</sub>)", symbol) if part)


@dataclass(frozen=True)
class CoefficientRecord:
    symbol_html: str
    meaning: str
    datcom_symbol: str
    value: float | None
    unit: str
    status: str
    raw: str
    alpha: float | None
    source_line: int

    @property
    def display_value(self):
        if self.value is not None and not self.raw.strip():
            return format(self.value, ".7g")
        return self.raw.strip() or ("— (blank)" if self.status == "blank" else "—")

    @property
    def display_status(self):
        return STATUS_LABELS.get(self.status, self.status)


def coefficient_records(table, row_index):
    """One row per observed output field; no conversions or missing-value fill."""
    row = table.rows[row_index]
    for key in table.columns:
        if key == "ALPHA":
            continue
        cell = row["values"][key]
        symbol, meaning = FIELDS.get(key, ("—", tr("定義未登録：原文出力を確認してください")))
        yield CoefficientRecord(symbol, meaning, key,
            cell["value"] if cell["status"] == "value" else None,
            "dimensionless" if key == "XCP" else quantity_unit(table, key),
            cell["status"], cell["raw"], row["values"]["ALPHA"]["value"], row["line"])


@dataclass(frozen=True)
class ReportQuantity:
    key: str
    symbol: str
    meaning: str
    native: str
    unit: str
    missing_status: str = "not_printed"


# OUTPT2 FOR/FOT and FORMAT 1490–1560, original source lines 23355–23780.
CONTROL_QUANTITIES = (
    ReportQuantity("DCL", "Δ"+coefficient("L"), tr("操舵による揚力係数増分（舵角微係数ではない）"), "D(CL)", "dimensionless"),
    ReportQuantity("DCM", "Δ"+coefficient("m"), tr("操舵によるピッチモーメント係数増分"), "D(CM)", "dimensionless"),
    ReportQuantity("DCLMAX", "Δ"+coefficient("Lmax"), tr("操舵による最大揚力係数増分"), "D(CL MAX)", "dimensionless"),
    ReportQuantity("DCDMIN", "Δ"+coefficient("Dmin"), tr("操舵による最小抗力係数増分"), "D(CD MIN)", "dimensionless"),
    ReportQuantity("CLAD_DEFLECTED", "("+coefficient("Lα")+")<sub>δ</sub>", tr("操舵後の揚力傾斜。CLδではない"), "(CLA)D", "1/degree"),
    ReportQuantity("CHA", coefficient("hα"), tr("迎角によるヒンジモーメント変化率。原版のヒンジ基準量"), "(CH)A / CH(A)", "1/degree"),
    ReportQuantity("CHD", coefficient("hδ"), tr("舵角によるヒンジモーメント変化率。原版のヒンジ基準量"), "(CH)D / CH(D)", "1/degree"),
    ReportQuantity("DCDI", "Δ"+coefficient("Di"), tr("操舵による誘導抗力係数増分"), "D(CDI)", "dimensionless"),
    ReportQuantity("CLROLL", "Δ"+coefficient("ℓ"), tr("非対称操舵によるロールモーメント係数増分"), "(CL)ROLL", "dimensionless"),
    ReportQuantity("CN_ASY", "Δ"+coefficient("n"), tr("非対称操舵によるヨーモーメント係数増分。法線力CNとは別量"), "CN [ASYFLP]", "dimensionless"),
)


def comparison_quantities():
    """Inventory of the preceding DATCOM/VSPAERO comparison, not new methods."""
    result = [ReportQuantity(key, symbol, meaning, key,
              tr("原文の単位規約") if key not in ("CD", "CL", "CM", "CN", "CA", "XCP", "Q/QINF", "D(EPSLON)/D(ALPHA)") else "dimensionless")
              for key, (symbol, meaning) in FIELDS.items() if key != "ALPHA"]
    known = {("L", "α"), ("m", "α"), ("Y", "β"), ("n", "β"), ("ℓ", "β"),
             ("L", "q"), ("m", "q"), ("L", "α̇"), ("m", "α̇"),
             ("ℓ", "p"), ("Y", "p"), ("n", "p"), ("n", "r"), ("ℓ", "r")}
    meanings = {"L": tr("揚力"), "D": tr("抗力"), "Y": tr("横力"), "ℓ": tr("ロールモーメント"), "m": tr("ピッチモーメント"), "n": tr("ヨーモーメント")}
    variables = {"α": tr("迎角"), "β": tr("横滑り角"), "p": tr("ロール角速度"), "q": tr("ピッチ角速度"), "r": tr("ヨー角速度"),
                 "α̇": tr("迎角速度"), "β̇": tr("横滑り角速度"), "M": "Mach", "u": tr("速度"),
                 "δe": tr("昇降舵角"), "δa": tr("補助翼角"), "δr": tr("方向舵角"), "δf": tr("フラップ角")}
    for variable, description in variables.items():
        for force, meaning in meanings.items():
            if (force, variable) in known:
                continue
            result.append(ReportQuantity(f"C_{force}_{variable}", coefficient(force+variable),
                tr('{0}による{1}係数の変化率').format(description, meaning), tr("—（独立した標準出力欄なし）"), tr("未定義／追加解析時に指定"),
                "additional_analysis" if variable in ("α", "M", "u", "δe", "δa", "δr", "δf") else "not_standard_output"))
    result.extend(CONTROL_QUANTITIES)
    for suffix, meaning in (("Y", tr("横力")), ("ℓ", tr("ロールモーメント")), ("n", tr("ヨーモーメント"))):
        result.append(ReportQuantity("BASE_"+suffix, coefficient(suffix), meaning+tr("係数（操舵増分・微係数と区別）"),
                                     tr("—（基本静的表に独立欄なし）"), "dimensionless", "not_standard_output"))
    for combined, description in (("q+α̇", tr("ピッチ角速度と迎角速度の合成項")), ("r−β̇", tr("ヨー角速度と横滑り角速度の合成項"))):
        for force, meaning in meanings.items():
            result.append(ReportQuantity(f"COMBINED_{force}_{combined}", coefficient(force+"("+combined+")"),
                description+"："+meaning+tr("。VSPAERO非定常出力と区別"), tr("—（独立した標準出力欄なし）"),
                tr("追加解析時に指定"), "additional_analysis"))
    for key, symbol, meaning in (
        ("CN_ALPHA", coefficient("Nα"), tr("迎角による法線力係数変化率")),
        ("CA_ALPHA", coefficient("Aα"), tr("迎角による軸力係数変化率")),
        ("CL_IH", coefficient("LiH"), tr("水平尾翼取付角による揚力係数変化率")),
        ("CM_IH", coefficient("miH"), tr("水平尾翼取付角によるピッチモーメント係数変化率")),
        ("CL_HT_DIFF", coefficient("ℓδHT,diff"), tr("左右差動水平尾翼のロール効き（増分とは別）")),
        ("X_NP", "<i>x</i><sub>NP</sub>", tr("中立点。微係数の比を無条件に物理的中立点とは扱わない")),
        ("SM", "<i>SM</i>", tr("静的余裕。原版出力から自動生成しない")),
        ("CG_RANGE", "<i>x</i><sub>CG,min</sub> ～ <i>x</i><sub>CG,max</sub>", tr("静安定・操縦性・トリム等を満たす許容重心範囲")),
    ):
        result.append(ReportQuantity(key, symbol, meaning, tr("—（標準出力欄なし）"), tr("追加解析時に指定"), "additional_analysis"))
    for key, meaning in (("CH_TAB_FREE", tr("タブ自由時のヒンジモーメント")), ("CH_TAB_LOCKED", tr("タブ固定時のヒンジモーメント")),
                         ("CH_TAB_GEAR", tr("タブ連動によるヒンジモーメント変化"))):
        result.append(ReportQuantity(key, coefficient("h"), meaning, "FLAP HINGE MOMENT / TAB", tr("原文基準量"), "raw_only"))
    return tuple(result)

