"""All source-declared native namelist fields; no aerodynamic defaulting."""
import json
from pathlib import Path
import re
import sys
from .native_numeric import real_literal, decimal_literal
from .native_fields import CATALOG
from .native_preview import read_cases, CASE_END, FIELD

ROOT=Path(sys._MEIPASS) if getattr(sys,'frozen',False) else Path(__file__).resolve().parents[2]
CATALOG_PATH='data/native_backend/input_catalog.json'
SCHEMA=json.loads((ROOT/CATALOG_PATH).read_text(encoding='utf8'))
TITLES=dict(FLTCON='飛行条件',OPTINS='基準量・粗さ',SYNTHS='部品配置・姿勢・縮尺',BODY='胴体',
    WGPLNF='主翼平面形',HTPLNF='水平尾翼平面形',VTPLNF='垂直尾翼平面形',VFPLNF='腹びれ平面形',
    WGSCHR='主翼翼型特性・座標',HTSCHR='水平尾翼翼型特性・座標',VTSCHR='垂直尾翼翼型特性・座標',VFSCHR='腹びれ翼型特性・座標',
    SYMFLP='対称フラップ・昇降舵',ASYFLP='非対称操舵・スポイラー',CONTAB='操縦・トリムタブ',
    PROPWR='プロペラ推進',JETPWR='ジェット推進',GRNDEF='地面効果',TVTPAN='双垂直尾翼',LARWB='低アスペクト比翼胴',
    HYPEFF='極超音速フラップ',TRNJET='横噴流',EXPR='実験値置換（Mach番号指定）')
CONTROLS={
    'BUILD':'構成要素と組合せごとの結果を出力', 'DAMP':'動安定微係数を要求', 'TRIM':'トリム計算を要求（必要入力は別途指定）',
    'PART':'中間計算量を出力','PRINT EXTRAP':'補間表の外挿メッセージを出力',
    'NAMELIST':'入力NAMELISTを出力','PLOT':'原版のplot用ファイル出力を要求',
    'SAVE':'次ケースへ入力を継承', 'CASEID':'ケース名（ASCII、73文字まで）',
    'DERIV DEG':'出力微係数を1/度へ','DERIV RAD':'出力微係数を1/radへ',
    'DIM FT':'入力単位をft系と宣言（既存数値は換算しません）',
    'DIM IN':'入力単位をinch系と宣言（既存数値は換算しません）',
    'DIM M':'入力単位をm系と宣言（既存数値は換算しません）',
    'DIM CM':'入力単位をcm系と宣言（既存数値は換算しません）',
    'DUMP':'内部配列を出力（空欄=全体、または下記識別子）',
    'NACA':'原版翼型カード。例 NACA-W-4-2412。通常は既存NACA入力欄を使用',
}


def group_spec(group):
    key='EXPR' if re.fullmatch(r'EXPR(?:0[1-9]|1[0-9]|20)',group) else group
    if key=='EXPR' and group=='EXPR':raise ValueError('EXPR01〜EXPR20のMach番号を選んでください。')
    if key not in SCHEMA['groups']:raise ValueError('原版にないNAMELISTです。')
    return SCHEMA['groups'][key]


def field_meaning(group,name):
    key='EXPR' if group.startswith('EXPR') else group
    return CATALOG.get(key,{}).get(name,('-',f'原版 {key}.{name}。説明未確認：原典の同名項目を参照。'))


_REAL_FIELDS = {group: {f['name'] for f in spec['fields'] if f['type'] == 'real'}
                for group, spec in SCHEMA['groups'].items()}


def decimal_field(group, field, value):
    """Leave logical fields, subscripts, repeat counts and incomplete values intact."""
    group = group.upper()
    if re.fullmatch(r'EXPR(?:0[1-9]|1[0-9]|20)', group):
        group = 'EXPR'
    if field.upper().partition('(')[0] not in _REAL_FIELDS.get(group, ()):
        return value
    # Match whole comma-delimited tokens only. Never repair a malformed expression.
    parts = value.split(',')
    for i, part in enumerate(parts):
        token = part.strip()
        if token:
            parts[i] = part.replace(token, decimal_literal(token), 1)
    return ','.join(parts)


def next_array_field(field, values):
    """Source subscript after these comma-delimited values, including n*value."""
    if not field:
        return ''
    name, _, subscript = field.partition('(')
    index = int(subscript[:-1]) if subscript else 1
    for item in values.split(','):
        token = item.strip()
        if token:
            count, repeat, _ = token.partition('*')
            index += int(count) if repeat and count.isascii() and count.isdigit() else 1
    return f'{name}({index})'


def _fit_card(line, tail, newline, field):
    """Keep the 80-column card reader and any original trailing sequence area separate."""
    line = line.rstrip(' ')
    parts = []
    while len(line) > 80:
        split = line.rfind(',', 0, 80) + 1
        if line[split:].strip() == '$':
            split = line.rfind(',', 0, split - 1) + 1
        if not split:
            raise ValueError('実数を小数表記にすると入力カードが80桁を超えます。値を分けて入力してください。')
        before = line[:split]
        parts.append(before)
        rest = line[split:].lstrip(' ')
        if FIELD.match(rest):
            line = '  ' + rest
        else:
            matches = list(FIELD.finditer(before))
            if matches:
                field = matches[-1][1]
                before = before[matches[-1].end():]
            field = next_array_field(field, before)
            if not field:
                raise ValueError('80桁を超える配列の変数名と開始添字を指定してください。')
            line = f'  {field}={rest}'
    parts.append(line.ljust(80) + tail if tail else line)
    return newline.join(parts)


def decimal_deck(text):
    """Normalize known REAL assignments in native cards at the save/run boundary."""
    output = []
    group = field = ''
    adjusted = False
    for raw in text.splitlines(keepends=True):
        line = raw.rstrip('\r\n')
        eol = raw[len(line):]
        card, tail = line[:80], line[80:]
        header = re.match(r'^ *\$([A-Z][A-Z0-9]*)\b', card, re.I)
        if header:
            group, field = header[1].upper(), ''
            adjusted = False
        elif not card.startswith(' '):
            group = field = ''
        if not group:
            output.append(raw)
            continue
        start = header.end() if header else 0
        body, end, rest = card[start:].partition('$')
        pieces = [card[:start]]
        initial_field = field
        last = 0
        for match in FIELD.finditer(body):
            pieces.extend((decimal_field(group, field, body[last:match.start()]), match[0]))
            field, last = match[1], match.end()
        pieces.extend((decimal_field(group, field, body[last:]), end, rest))
        updated = ''.join(pieces)
        adjusted = adjusted or updated != card
        if adjusted and not header and initial_field and re.match(r'^ *[+.0-9-]', card):
            # TESTOR counts bare continuations from the preceding physical card.
            # Give the subscript explicitly when a card has been reformatted.
            indent = len(updated) - len(updated.lstrip(' '))
            updated = updated[:indent] + initial_field + '=' + updated[indent:]
        output.append(raw if updated == card else _fit_card(updated, tail, eol or '\n', initial_field) + eol)
        if end:
            group = field = ''
        else:
            field = next_array_field(field, body[last:])
    return ''.join(output)


def parse_values(text,spec):
    tokens=re.split(r'[,、\s]+',text.strip())
    result=[]
    for token in tokens:
        repeated=re.fullmatch(r'(\d+)\*(.+)',token)
        count,value=(int(repeated[1]),repeated[2]) if repeated else (1,token)
        if count<1 or len(result)+count>spec['count']:raise ValueError(f"{spec['name']}: 最大{spec['count']}要素です。")
        value=value.upper()
        if spec['type']=='logical':
            if value not in ('.TRUE.','.FALSE.','TRUE','FALSE'):raise ValueError(spec['name']+': TRUE / FALSEを指定してください。')
            value='.'+value.strip('.')+'.'
        else:
            if not re.fullmatch(r'[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[DE][+-]?\d+)?',value):
                raise ValueError(spec['name']+': 有限の数値を指定してください。')
            value=real_literal(value.replace('D','E'))
        result.extend([value]*count)
    return result


def namelist_card(group,values):
    spec=group_spec(group);known={f['name']:f for f in spec['fields']}
    if set(values)-known.keys():raise ValueError('原版にない変数名です。')
    lines=[' $'+group]
    for name,text in values.items():
        if not text.strip():continue
        field=known[name];vs=parse_values(text,field)
        # Each array element has its own index: no accidental blank->zero or
        # continuation-count bug. Untouched trailing elements retain native state.
        for i,v in enumerate(vs,1):
            label=name+f'({i})' if field['count']>1 else name
            lines.append(f'  {label}={v},')
    if len(lines)==1:raise ValueError('反映する値がありません。空欄は未指定のままです。')
    lines[-1]=lines[-1][:-1]+'$'
    return '\n'.join(lines)+'\n'


def control_card(kind,arg=''):
    if kind not in CONTROLS:raise ValueError('未登録の制御カードです。')
    arg=arg.strip()
    if not arg.isascii() or any(c in arg for c in '\r\n$'):raise ValueError('引数は1行のASCIIで指定してください。')
    if kind=='CASEID':
        if not arg or len(arg)>73:raise ValueError('CASEIDは1〜73文字です。')
        return 'CASEID '+arg+'\n'
    if kind=='DUMP':
        names=re.split(r'[,\s]+',arg.upper()) if arg else []
        if set(names)-set(SCHEMA['dump_identifiers']):raise ValueError('原版にないDUMP配列名です。')
        line='DUMP'+(' '+','.join(names) if names else '')
        if len(line)>80:raise ValueError('1行80文字以内にしてください。複数カードへ分けられます。')
        return line+'\n'
    if kind=='NACA':
        if not re.fullmatch(r'NACA.[WHVF].[^\r\n]{1,71}',arg.upper()):raise ValueError('原版のNACAカード全体を指定してください（翼面はW/H/V/F）。')
        return arg.upper()+'\n'
    if arg:raise ValueError('このカードには引数はありません。')
    return kind+'\n'


def insert_card(text,index,card):
    cases=read_cases(text)
    if not cases and not text.strip():return card+'NEXT CASE\n'
    if not 0<=index<len(cases):raise ValueError('対象ケースを選択してください。')
    pos=cases[index].insert_at
    # DIM must precede the data it describes; its effect on later cases is native.
    if card.startswith('DIM '):
        starts=[0]+[m.end() for m in CASE_END.finditer(text)]
        pos=starts[index]
        # Existing DIM lines in this case would override the new declaration.
        segment=text[pos:cases[index].insert_at]
        segment=re.sub(r'(?im)^ *DIM[^\r\n]*(?:\r?\n|$)','',segment)
        return text[:pos]+('\n' if pos else '')+card+segment+text[cases[index].insert_at:]
    return text[:pos]+('\n' if pos and text[pos-1]!='\n' else '')+card+text[pos:]
