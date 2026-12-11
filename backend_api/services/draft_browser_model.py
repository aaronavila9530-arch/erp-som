"""Read-only formula graph for immediate calculation; saves remain server-verified."""
from functools import lru_cache
from datetime import date, datetime, time
from io import BytesIO
from xml.etree import ElementTree as ET
from openpyxl import load_workbook
from openpyxl.utils.datetime import to_excel
from services import draft_web_workbook as workbook


@lru_cache(maxsize=8)
def build(raw):
    values, epoch = workbook.read_values(raw)
    allowed, _ = workbook.input_metadata(raw)
    sheets = {}
    dates = []
    for (sheet, address), (kind, value) in values.items():
        if isinstance(value, (date, datetime, time)):
            dates.append([sheet, address, 'time' if isinstance(value, time) else 'date'])
            value = to_excel(value, epoch)
        sheets.setdefault(sheet, {})[address] = {'v': value, 't': kind if kind in ('b', 'e') else 'n' if isinstance(value, (float, int)) else 's'}
    active = workbook.formula_values(raw)
    # XLSX shared formulas have no text in follower cells. openpyxl expands the
    # relative references; cached values alone must never stand in for formulas.
    book = load_workbook(BytesIO(raw), read_only=True, data_only=False, keep_links=False)
    for sheet in book:
        for row in sheet:
            for cell in row:
                if cell.data_type != 'f':continue
                key = (sheet.title, cell.coordinate)
                if key in active:
                    sheets.setdefault(sheet.title, {})[cell.coordinate] = {'f': cell.value.lstrip('='), 'v': active[key][1]}
    book.close()
    with workbook.package(raw) as package:
        root = ET.fromstring(package.read('xl/workbook.xml'))
        names = [{'Name': n.get('name'), 'Ref': n.text} for n in root.iter(f'{{{workbook.NS}}}definedName')
                 if n.get('localSheetId') is None and not n.get('name', '').startswith('_xlnm.')]
        for sheet in workbook.sheet_parts(package):
            sheets.setdefault(sheet, {})
    return {'workbook': {'Sheets': sheets, 'Workbook': {'Names': names}}, 'dates': dates,
            'epoch': epoch.date().isoformat(), 'results': workbook.RESULTS,
            'inputs': [{'sheet': sheet, 'address': address, 'numeric': info['numeric'],
                        'kind': workbook.date_kind(sheet, address) or ('date' if info['is_date'] else '')}
                       for (sheet, address), info in allowed.items()]}
