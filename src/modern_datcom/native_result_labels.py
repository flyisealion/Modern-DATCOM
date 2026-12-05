"""Japanese display names for Original DATCOM pages. Raw table identities stay intact."""
from dataclasses import dataclass
from functools import lru_cache
import re

from .native_preview import read_cases


PARTS = {"WING": "主翼", "BODY": "胴体", "HORIZONTAL TAIL": "水平尾翼", "VERTICAL TAIL": "垂直尾翼",
         "VENTRAL FIN": "腹びれ", "TWIN VERTICAL PANEL": "双垂直尾翼"}
GROUP_PARTS = dict(WGPLNF="WING", BODY="BODY", HTPLNF="HORIZONTAL TAIL", VTPLNF="VERTICAL TAIL",
                   VFPLNF="VENTRAL FIN", TVTPAN="TWIN VERTICAL PANEL")
KINDS = dict(static="静的空力係数・安定微係数", dynamic="動安定微係数", downwash="尾翼位置の吹き下ろし・動圧比",
             availability="出力の有無", symmetric_control="対称操舵", asymmetric_yaw="非対称操舵のヨーモーメント",
             asymmetric_roll="非対称操舵のロールモーメント", differential_tail_roll="水平尾翼の差動操舵",
             induced_drag_increment="誘導抗力の増分")
SHORT_KINDS = dict(static="静特性", dynamic="動安定微係数", downwash="吹き下ろし・動圧比")
WHOLE = "機体全体"
COMBINATION = "部品の組合せ"
SINGLE = "部品単体"
UNCONFIRMED = "全機との対応を確認できない表"
CATEGORIES = (WHOLE, SINGLE, COMBINATION, UNCONFIRMED)
CATEGORY_HELP = {
    WHOLE: "このケースに入力した主要部品がすべて含まれる構成です。各係数の適用条件は原文出力で確認できます。",
    SINGLE: "胴体や翼など、ひとつの部品を単独で解析した結果です。",
    COMBINATION: "入力した主要部品のうち、ここに示す部品を組み合わせて解析した結果です。",
    UNCONFIRMED: "この表の原見出しと入力ケースの部品構成を一意に照合できません。",
}

# Descriptions preceding the example number in the distributed CASEID cards.
EXAMPLES = {
    "CONFIGURATION BUILDUP": "部品を順に組み合わせた機体",
    "INCLUDES BODY AND WING-BODY EXPERIMENTAL DATA": "胴体・主翼胴体結合の実験データを使用",
    "APPROXIMATE AXISYMMETRIC BODY SOLUTION": "軸対称胴体の近似解析",
    "ASYMMETRIC (CAMBERED) BODY SOLUTION": "非対称胴体（反りあり）",
    "HYPERSONIC BODY SOLUTION": "極超音速の胴体",
    "STRAIGHT TAPERED EXPOSED WING SOLUTION": "直線テーパー翼の露出部",
    "EXPOSED CRANKED WING SOLUTION": "折れ曲がり翼の露出部",
    "EXPOSED DOUBLE DELTA WING SOLUTION": "ダブルデルタ翼の露出部",
    "BODY PLUS WING PLUS CANARD": "胴体・主翼・先尾翼",
    "BODY-WING DAMPING DERIVATIVES": "胴体・主翼の減衰微係数",
    "PLAIN FLAPS ON WING": "主翼の単純フラップ",
    "PLAIN FLAP AILERON": "単純フラップ式の補助翼",
    "SPOILER-SLOT-DEFLECTOR ON WING": "主翼のスポイラー・スロット・デフレクタ",
    "INCLUDES HIGH LIFT EFFECT ON WING": "主翼の高揚力装置の効果",
    "ALL MOVEABLE HORIZONTAL TAIL": "全遊動水平尾翼",
    "LIFTING BODY WITH SHARP LEADING EDGE": "鋭い前縁の揚力胴体",
    "TRANSVERSE-JET SIZING": "横向き噴流の寸法設定",
    "FLAT PLATE WITH FLAP IN HYPERSONIC FLOW": "極超音速流中のフラップ付き平板",
}


@lru_cache(maxsize=128)
def case_label(title):
    if not title:
        return "ケース名未指定"
    match = re.fullmatch(r"(.+?),\s*(?:EXAMPLE PROBLEM|EX\.PROB\.)\s*(\d+)(?:,\s*CASE\s+(\d+))?", title)
    if match and match[1] in EXAMPLES:
        case = f"・ケース{match[3]}" if match[3] else ""
        return f"例題{match[2]}{case}　{EXAMPLES[match[1]]}"
    return title


def heading_parts(heading):
    if not heading or not heading.endswith(" CONFIGURATION"):
        return frozenset()
    words = heading.removesuffix(" CONFIGURATION").removeprefix("DATCOM ").removesuffix(" ALONE").split("-")
    return frozenset(words) if all(word in PARTS for word in words) else frozenset()


@lru_cache(maxsize=128)
def configuration_label(heading):
    parts = heading_parts(heading)
    if parts:
        return "＋".join(name for key,name in PARTS.items() if key in parts)
    if heading == "LOW ASPECT RATIO WINGS AND WING-BODY COMBINATIONS":
        return "低アスペクト比の翼・翼胴結合"
    if heading in ("WING PLAIN TRAILING-EDGE FLAP CONFIGURATION", "TAIL PLAIN TRAILING-EDGE FLAP CONFIGURATION"):
        return ("主翼" if heading.startswith("WING") else "尾翼")+"の後縁単純フラップ"
    if not heading or heading.startswith("UNKNOWN"):
        return "構成未確認"
    return heading


def flight_label(table):
    flight = table.context.get("flight", {})
    units = table.context.get("flight_units_raw") or ""
    units_list = units.split()
    length = units_list[0].lower() if units_list else ""
    inverse = re.search(r"\b1/\s*(FT|IN|CM|M)\b", units)
    labels = []
    for key, name, unit in (
            ("MACH", "マッハ数", ""), ("ALTITUDE", "高度", length),
            ("REYNOLDS_PER_LENGTH", "単位長さあたりのレイノルズ数", "1/"+inverse[1].lower() if inverse else "")):
        value = flight.get(key, {}).get("raw", "").strip()
        if value:
            labels.append(f"{name} {value}" + (f" [{unit}]" if unit else ""))
    return " ｜ ".join(labels) or "飛行条件未印字"


@dataclass(frozen=True)
class TableLabel:
    scope: str
    configuration: str
    kind: str
    power: str = ""

    def caption(self, number):
        return "　".join(filter(None, (f"表{number}", self.power, self.configuration, self.kind)))


def power_label(context):
    effects = context.get("power_effect_lines", {})
    names = [name for key, name in (("propeller", "プロペラ"), ("jet", "ジェット")) if key in effects]
    if names:
        return "＋".join(names) + "動力込み（縦特性）"
    return "基準表（動力補正の記載なし）" if context.get("power_banner_absent_in_comparison") else ""


def result_labels(output, deck):
    # SAVE retains the preceding geometry. A repeated CASEID cannot identify
    # a particular input segment, even if its printed flight conditions match.
    cases = read_cases(deck)
    by_title = {}
    active = set()
    for case in cases:
        if not case.inherited:
            active.clear()
        active.update(GROUP_PARTS[f.group] for f in case.fields if f.group in GROUP_PARTS)
        by_title[case.title] = None if case.title in by_title else frozenset(active)
    labels = []
    for table in output.tables:
        heading = table.context.get("configuration")
        parts = heading_parts(heading)
        title = table.context.get("case_id")
        expected = by_title.get(title)
        if not title and len(cases) == 1 and cases[0].title == "Case 1":
            expected = by_title[cases[0].title]
        elif len(cases) > 1:
            # The legacy parser retains the previous CASEID on an unnamed page.
            start = table.context.get("configuration_heading_line")
            if not start or not title or title not in (line.strip() for line in output.raw_lines[start:table.header_line-1]):
                expected = None
        if len(parts) == 1:
            scope = SINGLE
        elif expected and parts == expected:
            scope = WHOLE
        elif expected and parts and parts < expected:
            scope = COMBINATION
        else:
            scope = UNCONFIRMED
        labels.append(TableLabel(scope, configuration_label(heading), KINDS.get(table.kind,table.kind),
                                 power_label(table.context)))
    return labels
