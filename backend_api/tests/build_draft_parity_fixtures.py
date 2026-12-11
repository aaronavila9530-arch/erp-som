"""Opt-in local audit: SOURCE contains the three normalized reference XLSX files.

PYTHONPATH=backend_api python backend_api/tests/build_draft_parity_fixtures.py SOURCE OUTPUT
Set LIBREOFFICE_PATH when soffice is not on PATH. Never connects to a database.
"""
import json
import sys
from pathlib import Path
from services import draft_web_workbook as calc
from services.draft_browser_model import build

CASES = [[], [('Draft','A8',''),('Draft','A9',''),('Draft','A10','')],
         [('Draft','A8','13'),('Draft','A9','15'),('Draft','A10','17')],
         [('Draft','A8','13,25')], [('Draft','A8','0')],
         [('Draft','I13','1.025')], [('Draft','M13','')],
         [('Draft','BB4','19888.45')], [('Draft','S19','Y')],
         [('Draft','I30','X'),('Draft','J30',''),('Draft','K30','')],
         [('Deductions','J11','200.123'),('Deductions','M11','1.015')],
         [('Deductions','G11','EMPTY')], [('Draft','T2','2026-12-11')],
         [('Draft','T3','14:25:00')], [('Draft','BB4','0')]]


def main():
    source, output = map(Path, sys.argv[1:3])
    output.mkdir(parents=True, exist_ok=True)
    for name in ('AMIS TREASURE','LADY LITEL','SPAR ELECTRA'):
        raw = (source/(name+'.xlsx')).read_bytes()
        fixture = {'model':build(raw),'view':calc.inspect(raw,True),'cases':[]}
        for case in CASES:
            edits = [dict(sheet=s,address=a,value=v) for s,a,v in case]
            updated = calc.recalculate(calc.patch_inputs(raw,edits),True) if edits else raw
            fixture['cases'].append({'edits':edits,
                'values':[[s,a,v] for (s,a),(_,v) in calc.formula_values(updated).items()],
                'results':calc.refresh_view(fixture['view'],updated)['results']})
        (output/(name+'-cases.json')).write_text(json.dumps(fixture),encoding='utf8')
        print(name, len(CASES), 'cases', flush=True)
    raw = calc.recalculate(calc.new_workbook({'buque_contenedor':'TEST','num_informe':'TEST'}),True)
    (output/'blank.json').write_text(json.dumps({'model':build(raw),'view':calc.inspect(raw,True)}),encoding='utf8')


if __name__=='__main__':main()
