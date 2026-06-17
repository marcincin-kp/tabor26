#!/usr/bin/env python3
import json
import re
import sys
from difflib import SequenceMatcher
from datetime import datetime, timedelta
from pathlib import Path
from xml.etree import ElementTree as ET
from zipfile import ZipFile

MAIN_SHEET = 'Matica'
SURVIVAL_SHEET = 'Matica Survival'
RESPONSIBILITY_SHEET = 'Kto čo'

NS = {
    'a': 'http://schemas.openxmlformats.org/spreadsheetml/2006/main',
    'r': 'http://schemas.openxmlformats.org/officeDocument/2006/relationships',
}
REL_NS = {'rel': 'http://schemas.openxmlformats.org/package/2006/relationships'}

NAME_ALIASES = {
    'Filip': 'Strýko',
    'Ťahač': 'Strýko',
    'Eliška': '3li',
    'Tamarka': 'Tami',
    'Paja': 'Raja',
    'Kiťo': 'Kiko',
    'Bia': 'Bianka',
}

HIDDEN_LEADERS = {'Anet', 'Táňa', 'Marianka', 'Ella', 'John', 'Jamaha'}


def column_index(ref):
    letters = re.match(r'[A-Z]+', ref).group(0)
    index = 0
    for letter in letters:
        index = index * 26 + ord(letter) - 64
    return index


def column_letter(index):
    letters = ''
    while index:
        index, remainder = divmod(index - 1, 26)
        letters = chr(65 + remainder) + letters
    return letters


def split_ref(ref):
    match = re.match(r'([A-Z]+)(\d+)', ref)
    return column_index(match.group(1)), int(match.group(2))


def excel_date(value):
    try:
        number = float(value)
    except (TypeError, ValueError):
        return ''
    return (datetime(1899, 12, 30) + timedelta(days=number)).date().isoformat()


def clean(value):
    if value is None:
        return ''
    value = str(value).strip()
    if value.endswith('.0') and value[:-2].isdigit():
        return value[:-2]
    return value


def canonical_name(value):
    value = clean(value)
    return NAME_ALIASES.get(value, value)


def canonical_people(values):
    result = []
    seen = set()
    for value in values:
        name = canonical_name(value)
        if not name or name in seen:
            continue
        seen.add(name)
        result.append(name)
    return result


def canonical_text(value):
    text = clean(value)
    for source, target in sorted(NAME_ALIASES.items(), key=lambda item: len(item[0]), reverse=True):
        text = re.sub(rf'(?<!\w){re.escape(source)}(?!\w)', target, text)
    return text


class WorkbookReader:
    def __init__(self, path):
        self.path = Path(path)
        self.zip = ZipFile(self.path)
        self.shared = self._shared_strings()
        self.sheets = self._sheets()

    def _shared_strings(self):
        if 'xl/sharedStrings.xml' not in self.zip.namelist():
            return []
        root = ET.fromstring(self.zip.read('xl/sharedStrings.xml'))
        return [''.join(t.text or '' for t in si.findall('.//a:t', NS)) for si in root.findall('a:si', NS)]

    def _sheets(self):
        workbook = ET.fromstring(self.zip.read('xl/workbook.xml'))
        rels = ET.fromstring(self.zip.read('xl/_rels/workbook.xml.rels'))
        rid_to_target = {rel.attrib['Id']: rel.attrib['Target'] for rel in rels.findall('rel:Relationship', REL_NS)}
        sheets = {}
        for sheet in workbook.findall('a:sheets/a:sheet', NS):
            rid = sheet.attrib['{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id']
            target = rid_to_target[rid].lstrip('/')
            sheets[sheet.attrib['name']] = 'xl/' + target if not target.startswith('xl/') else target
        return sheets

    def cell_value(self, cell):
        cell_type = cell.attrib.get('t')
        value = cell.find('a:v', NS)
        inline = cell.find('a:is', NS)
        if inline is not None:
            return ''.join(item.text or '' for item in inline.findall('.//a:t', NS)).strip()
        if value is None:
            return ''
        raw = (value.text or '').strip()
        if cell_type == 's':
            return self.shared[int(raw)].strip()
        return raw

    def sheet(self, name):
        root = ET.fromstring(self.zip.read(self.sheets[name]))
        cells = {}
        for row in root.findall('a:sheetData/a:row', NS):
            for cell in row.findall('a:c', NS):
                value = self.cell_value(cell)
                if value != '':
                    col, row_number = split_ref(cell.attrib['r'])
                    cells[(row_number, col)] = value
        merges = []
        for merge in root.findall('a:mergeCells/a:mergeCell', NS):
            start, end = merge.attrib['ref'].split(':')
            start_col, start_row = split_ref(start)
            end_col, end_row = split_ref(end)
            merges.append((start_row, start_col, end_row, end_col))
        return cells, merges


def merge_for_cell(merges, row, col):
    for start_row, start_col, end_row, end_col in merges:
        if start_row == row and start_col == col:
            return start_row, start_col, end_row, end_col
    return row, col, row, col


def time_blocks(cells, merges, max_col):
    blocks = []
    seen = set()
    for (row, col), value in cells.items():
        if col not in (1, max_col) or not re.fullmatch(r'\d+(\.0)?', str(value)):
            continue
        hour = int(float(value))
        if not 0 <= hour <= 24:
            continue
        start_row, start_col, end_row, end_col = merge_for_cell(merges, row, col)
        key = (start_row, end_row, hour)
        if key in seen:
            continue
        seen.add(key)
        blocks.append({'start_row': start_row, 'end_row': end_row, 'hour': hour})
    return sorted(blocks, key=lambda item: item['start_row'])


def minutes_for_row(blocks, row, edge='start'):
    for block in blocks:
        if block['start_row'] <= row <= block['end_row']:
            row_count = block['end_row'] - block['start_row'] + 1
            offset = row - block['start_row']
            if edge == 'end':
                offset += 1
            return block['hour'] * 60 + round((offset / row_count) * 60)

    previous = None
    for block in blocks:
        if block['start_row'] <= row:
            previous = block
        else:
            break
    if previous:
        return previous['hour'] * 60 + 60
    return None


def format_minutes(value):
    if value is None:
        return ''
    value = max(0, min(24 * 60, value))
    hours, minutes = divmod(value, 60)
    return f'{hours:02d}:{minutes:02d}'


def parse_matrix(reader, sheet_name, matrix_id, title):
    cells, merges = reader.sheet(sheet_name)
    max_col = max(col for _, col in cells.keys())
    day_columns = []
    for col in range(2, max_col + 1):
        day_label = clean(cells.get((1, col)))
        date_raw = cells.get((4, col))
        if day_label and date_raw:
            leader = canonical_name(cells.get((2, col)))
            day_columns.append({
                'col': col,
                'id': f'{matrix_id}-{column_letter(col).lower()}',
                'label': day_label,
                'date': excel_date(date_raw),
                'kitchen': leader,
                'theme': 'Survival' if sheet_name == SURVIVAL_SHEET else '',
                'items': [],
            })

    blocks = time_blocks(cells, merges, max_col)

    day_by_col = {day['col']: day for day in day_columns}
    ignored_rows = {1, 2, 3, 4}
    time_cols = {1, max_col}
    seen = set()

    for (row, col), raw_value in sorted(cells.items()):
        if row in ignored_rows or col in time_cols or col not in day_by_col:
            continue
        value = clean(raw_value)
        if not value or re.fullmatch(r'\d+', value):
            continue
        start_row, start_col, end_row, end_col = merge_for_cell(merges, row, col)
        key = (start_row, start_col, end_row, end_col, value)
        if key in seen:
            continue
        seen.add(key)
        start_minutes = minutes_for_row(blocks, start_row, 'start')
        end_minutes = minutes_for_row(blocks, end_row, 'end')
        activity = {
            'time': format_minutes(start_minutes),
            'end': format_minutes(end_minutes),
            'title': value,
            'type': infer_type(value),
            'place': '',
            'owner': '',
            'helpers': [],
            'notes': '',
            'sourceCell': f'{column_letter(col)}{row}',
        }
        for active_col in range(start_col, end_col + 1):
            if active_col in day_by_col:
                day_by_col[active_col]['items'].append(activity.copy())

    for day in day_columns:
        day['items'].sort(key=lambda item: (item['time'], item['sourceCell']))
        del day['col']
    return {'id': matrix_id, 'title': title, 'days': day_columns}


def infer_type(title):
    text = title.casefold()
    if any(word in text for word in ['raňajky', 'obed', 'večera', 'hydina', 'hyena', 'hygiena']):
        return 'režim'
    if any(word in text for word in ['nástup', 'staff stret', 'slovo', 'spätná väzba']):
        return 'porada'
    if any(word in text for word in ['kuchyň', 'služby', 'príprava', 'cesta', 'balenie']):
        return 'logistika'
    if any(word in text for word in ['večierka', 'budíček', 'čitko', 'buddy']):
        return 'režim'
    if 'survival' in text:
        return 'survival'
    return 'program'


def parse_responsibilities(reader):
    cells, _ = reader.sheet(RESPONSIBILITY_SHEET)
    leader_cols = {}
    for (row, col), value in cells.items():
        if row == 2 and col >= 3:
            leader_cols[col] = clean(value)

    responsibilities = []
    current_day = ''
    for row in range(3, max(r for r, _ in cells.keys()) + 1):
        day = clean(cells.get((row, 1)))
        if day:
            current_day = day
        title = clean(cells.get((row, 2)))
        if not title or title.casefold() in {'súčet', 'tema', 'téma'}:
            continue
        owners = []
        for col, leader in leader_cols.items():
            value = clean(cells.get((row, col)))
            if value:
                owners.append(canonical_name(value))
        if not owners:
            continue
        owners = canonical_people(owners)
        responsibilities.append({
            'title': title,
            'owner': owners[0],
            'backup': owners[1] if len(owners) > 1 else '',
            'helpers': owners[1:],
            'cadence': current_day,
            'status': 'Priradené',
            'details': ', '.join(owners),
        })
    return responsibilities


def camp_tasks():
    return [
        {'title': 'Dotiahnuť tech osobu', 'owner': 'Pali', 'status': 'Otvorené', 'horizon': 'Krátkodobé', 'details': ''},
        {'title': 'Nástenka z technickej stránky', 'owner': 'Edo', 'status': 'Priradené', 'horizon': 'Dlhodobé', 'details': ''},
        {'title': 'Dotiahnuť s Tami čítanie na tábore', 'owner': 'Pali', 'status': 'Otvorené', 'horizon': 'Krátkodobé', 'details': 'Spolupráca: Tami'},
        {'title': 'Ozvať sa Aďke o obálky na poštu', 'owner': 'Timka', 'status': 'Otvorené', 'horizon': 'Krátkodobé', 'details': ''},
        {'title': 'Ozvať sa Aďke o knižnicu', 'owner': 'Gabo', 'status': 'Otvorené', 'horizon': 'Krátkodobé', 'details': ''},
        {'title': 'S Benjim odkomunikovať Lunterky', 'owner': 'Aďka', 'status': 'Otvorené', 'horizon': 'Krátkodobé', 'details': ''},
        {'title': 'Napísať zoznam bangerov a poslať hudobnej skupine', 'owner': 'Pali', 'status': 'Otvorené', 'horizon': 'Krátkodobé', 'details': ''},
    ]


def staff_roles():
    roles = [
        {'title': 'Plánovačka', 'people': ['Aďka', 'Tami', 'Bia', 'Agi', 'Raja', 'Gabo', 'Edo', 'Eliška', 'Filip', 'Timka', 'Pali'], 'details': ''},
        {'title': 'Plánovačka online', 'people': ['Kiťo'], 'details': ''},
        {'title': 'Staff - program', 'people': ['Aďka', 'Tami', 'Bia', 'Agi', 'Raja', 'Edo', 'Eliška', 'Ťahač', 'Timka', 'Luna', 'Kiko'], 'details': ''},
        {'title': 'Hlavný kuchár', 'people': ['Benji'], 'details': ''},
        {'title': 'Kuchyňa', 'people': ['Táňa', 'Anet'], 'details': 'Táňa 20-26.7.; Anet 26-30.7. maybe'},
        {'title': 'Zdravotník', 'people': ['Aďka', 'Marianka'], 'details': 'Marianka 27-29.7.'},
        {'title': 'Technická výpomoc', 'people': ['Gabo', 'Agi', 'Edo'], 'details': 'Agi + Edo shadowing'},
        {'title': 'Puťák - vĺčatá', 'people': ['3li', 'Ťahač', 'Bia', 'Tami', 'Benji'], 'details': '1-3.7.; Benji otázne'},
        {'title': 'Puťák - skauti', 'people': ['Timka', 'Agi', 'Edo', 'Gabo'], 'details': '1-3.7.'},
        {'title': 'Puťák - rangeri', 'people': ['3li', 'Ťahač', 'Bianka', 'Ella', 'Tami', 'John', 'Timka', 'Agi', 'Edo', 'Jamaha'], 'details': '3-5.7. + nové'},
        {'title': 'Programový vodca', 'people': ['Eliška', 'Aďka'], 'details': 'Aďka super'},
        {'title': 'Táborový vodca', 'people': ['Pali', 'Bia', 'Filip', 'Paja'], 'details': 'Bia + Filip + Paja shadowing'},
        {'title': 'Zástupca vodcu tábora', 'people': ['Aďka'], 'details': ''},
        {'title': 'Bodovanie + nástenkár', 'people': ['Tamarka', 'Edo'], 'details': 'Aj podsady; Edo tech nástenkár'},
        {'title': 'Služby + skupinky', 'people': ['Timka'], 'details': 'Vlajková čata, kuchyňa, drevo, sanitár, nočná stráž'},
        {'title': 'Nákupy', 'people': ['Pali'], 'details': 'Plus tech - kto môže'},
        {'title': 'Auto', 'people': ['Eliškina FABka', 'Oktavka'], 'details': ''},
        {'title': 'Ekonóm', 'people': ['Filip', 'Pali'], 'details': 'Pali super'},
        {'title': 'Rozcvičky', 'people': ['Bianka', 'Agi'], 'details': 'Funkčné a so staffákmi'},
        {'title': 'Fotograf', 'people': ['Kiko', 'Paja', 'Tamarka', 'Agi'], 'details': ''},
        {'title': 'Hygienik', 'people': ['Zdravotník'], 'details': 'Zdravotník riadi službu'},
        {'title': 'Ceny', 'people': ['Eliška', 'Aďka'], 'details': ''},
        {'title': 'Návštevy/čiastoční', 'people': ['Pali'], 'details': ''},
        {'title': 'Programová ponuka', 'people': ['Agi'], 'details': ''},
        {'title': 'Labutie pierka', 'people': ['Bianka', 'Eliška', 'Edo'], 'details': ''},
        {'title': 'Ranné reflexie', 'people': ['Raja'], 'details': ''},
        {'title': 'Cvičko', 'people': ['Aďka', 'Bianka'], 'details': ''},
        {'title': 'Pošta', 'people': ['Timka'], 'details': ''},
        {'title': 'Knižnica', 'people': ['Gabo'], 'details': ''},
    ]
    for role in roles:
        role['people'] = canonical_people(role['people'])
    return roles


def availability():
    return [
        {'name': 'Táňa', 'range': '20-26.7.'},
        {'name': 'Luna', 'range': '19-26.7.'},
        {'name': 'Marianka', 'range': '27-30.7.'},
        {'name': 'Kiťo', 'range': '19-26.7.'},
    ]


def apply_name_corrections(data):
    for matrix in data['matrices']:
        for day in matrix['days']:
            day['kitchen'] = canonical_name(day.get('kitchen', ''))
            for activity in day['items']:
                activity['owner'] = canonical_name(activity.get('owner', ''))
                activity['helpers'] = canonical_people(activity.get('helpers', []))
    for item in data['responsibilities']:
        item['owner'] = canonical_name(item.get('owner', ''))
        item['backup'] = canonical_name(item.get('backup', ''))
        item['helpers'] = canonical_people(item.get('helpers', []))
        item['details'] = ', '.join(canonical_people([item['owner'], *item.get('helpers', [])]))
    for item in data.get('tasks', []):
        item['owner'] = canonical_name(item.get('owner', ''))
        item['details'] = canonical_text(item.get('details', ''))
    for role in data.get('staffRoles', []):
        role['people'] = canonical_people(role.get('people', []))
        role['details'] = canonical_text(role.get('details', ''))
    for item in data.get('availability', []):
        item['name'] = canonical_name(item.get('name', ''))


def apply_known_date_corrections(data):
    corrected_dates = {
        'main': ['2026-07-19', '2026-07-20', '2026-07-21', '2026-07-22', '2026-07-23', '2026-07-24', '2026-07-25', '2026-07-26', '2026-07-27', '2026-07-28', '2026-07-29', '2026-07-30'],
        'survival': ['2026-07-27', '2026-07-28'],
    }
    for matrix in data['matrices']:
        dates = corrected_dates.get(matrix['id'])
        if not dates:
            continue
        for day, date in zip(matrix['days'], dates):
            day['date'] = date


def normalize_title(value):
    text = slug(value).replace('-', ' ')
    replacements = {
        'taborove stavby': 'robota taborove stavby',
        'byliny a dreviny': 'byliny dreviny',
        'byliny dreviny': 'byliny dreviny',
        'ohne drevo a varenie': 'ohne drevo varenie',
        'taborak s menami predstavenie pierok': 'taborak s menami pierkami',
        'taborak s menami a pierkami': 'taborak s menami pierkami',
    }
    return replacements.get(text, text)


def title_score(left, right):
    left_norm = normalize_title(left)
    right_norm = normalize_title(right)
    if not left_norm or not right_norm:
        return 0
    if left_norm in right_norm or right_norm in left_norm:
        return 1
    left_tokens = set(left_norm.split())
    right_tokens = set(right_norm.split())
    token_score = len(left_tokens & right_tokens) / max(len(left_tokens | right_tokens), 1)
    sequence_score = SequenceMatcher(None, left_norm, right_norm).ratio()
    return max(token_score, sequence_score)


def responsibility_day_number(item):
    match = re.search(r'\d+', item.get('cadence', ''))
    return int(match.group(0)) if match else None


def apply_responsibilities_to_matrices(data):
    by_day = {}
    for item in data['responsibilities']:
        day_number = responsibility_day_number(item)
        if day_number:
            by_day.setdefault(day_number, []).append(item)

    main_dates = {}
    for index, day in enumerate(data['matrices'][0]['days'], start=1):
        day['dayNumber'] = index
        main_dates[day['date']] = index

    for matrix in data['matrices'][1:]:
        for day in matrix['days']:
            day['dayNumber'] = main_dates.get(day['date'])

    for matrix in data['matrices']:
        for day in matrix['days']:
            candidates = by_day.get(day.get('dayNumber'), [])
            for activity in day['items']:
                best = None
                best_score = 0
                for candidate in candidates:
                    score = title_score(activity['title'], candidate['title'])
                    if score > best_score:
                        best = candidate
                        best_score = score
                if best and best_score >= 0.62:
                    activity['owner'] = best['owner']
                    activity['helpers'] = best.get('helpers', [])
                    activity['assignmentTitle'] = best['title']


def collect_leaders(data):
    names = set()
    non_people = {'Eliškina FABka', 'Kuchyňa', 'Oktavka', 'Zdravotník', *HIDDEN_LEADERS}
    for matrix in data['matrices']:
        for day in matrix['days']:
            if day.get('kitchen'):
                names.add(day['kitchen'])
    for item in data['responsibilities']:
        for key in ('owner', 'backup'):
            if item.get(key):
                names.add(item[key])
        names.update(item.get('helpers', []))
    for matrix in data['matrices']:
        for day in matrix['days']:
            for activity in day['items']:
                if activity.get('owner'):
                    names.add(activity['owner'])
                names.update(activity.get('helpers', []))
    for item in data.get('tasks', []):
        if item.get('owner'):
            names.add(item['owner'])
    for role in data.get('staffRoles', []):
        names.update(role.get('people', []))
    for item in data.get('availability', []):
        names.add(item['name'])
    people = [canonical_name(name) for name in names if name and canonical_name(name) not in non_people and name not in non_people]
    people = sorted(set(people), key=str.casefold)
    return [{'id': slug(name), 'name': name, 'role': 'Vedúci', 'phone': ''} for name in people]


def slug(value):
    table = str.maketrans({'á':'a','ä':'a','č':'c','ď':'d','é':'e','í':'i','ľ':'l','ĺ':'l','ň':'n','ó':'o','ô':'o','ŕ':'r','š':'s','ť':'t','ú':'u','ý':'y','ž':'z','Á':'a','Ä':'a','Č':'c','Ď':'d','É':'e','Í':'i','Ľ':'l','Ĺ':'l','Ň':'n','Ó':'o','Ô':'o','Ŕ':'r','Š':'s','Ť':'t','Ú':'u','Ý':'y','Ž':'z'})
    return re.sub(r'[^a-z0-9]+', '-', value.translate(table).lower()).strip('-')


def normalize_people(data):
    name_to_id = {leader['name']: leader['id'] for leader in data['leaders']}
    for matrix in data['matrices']:
        for day in matrix['days']:
            day['kitchenId'] = name_to_id.get(day.get('kitchen', ''), '')
            for activity in day['items']:
                activity['ownerId'] = name_to_id.get(activity.get('owner', ''), '')
                activity['helperIds'] = [name_to_id[name] for name in activity.get('helpers', []) if name in name_to_id]
    for item in data['responsibilities']:
        item['ownerId'] = name_to_id.get(item.get('owner', ''), '')
        item['backupId'] = name_to_id.get(item.get('backup', ''), '')
        item['helperIds'] = [name_to_id[name] for name in item.get('helpers', []) if name in name_to_id]
    for item in data.get('tasks', []):
        item['ownerId'] = name_to_id.get(item.get('owner', ''), '')
    for role in data.get('staffRoles', []):
        role['personIds'] = [name_to_id[name] for name in role.get('people', []) if name in name_to_id]


def main():
    if len(sys.argv) != 3:
        print('Usage: import-matrix.py INPUT.xlsx OUTPUT.json', file=sys.stderr)
        sys.exit(2)
    reader = WorkbookReader(sys.argv[1])
    data = {
        'camp': {
            'name': 'Tábor 2026',
            'subtitle': 'Program, survival a zodpovednosti pre vedúcich',
            'location': 'Zuberec',
            'dateRange': '19. 7. - 30. 7. 2026',
        },
        'matrices': [
            parse_matrix(reader, MAIN_SHEET, 'main', 'Hlavná matica'),
            parse_matrix(reader, SURVIVAL_SHEET, 'survival', 'Matica Survival'),
        ],
        'responsibilities': parse_responsibilities(reader),
        'tasks': camp_tasks(),
        'staffRoles': staff_roles(),
        'availability': availability(),
        'announcements': [
            'Dáta sú importované zo súboru Matica 2026.xlsx.',
            'Survival je oddelený ako samostatná matica, aby sa nemiešal s hlavným programom.',
            'Dátumy po 27.7. sú opravené podľa zadania: tábor končí 30.7., 31.7. už nie je tábor.',
        ],
    }
    apply_known_date_corrections(data)
    apply_responsibilities_to_matrices(data)
    apply_name_corrections(data)
    data['leaders'] = collect_leaders(data)
    normalize_people(data)
    Path(sys.argv[2]).write_text(json.dumps(data, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')


if __name__ == '__main__':
    main()
