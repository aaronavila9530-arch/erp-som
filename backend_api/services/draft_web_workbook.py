"""Draft workbook boundary. Preserve the supplied package and its formula graph.

Only validated input cells are patched. LibreOffice evaluates a disposable copy;
its caches are copied back without replacing the source styles or drawings.
"""
from datetime import date, datetime, time
from decimal import Decimal, InvalidOperation
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED, BadZipFile
import math
import os
import posixpath
import re
import shutil
import subprocess
import tempfile
from functools import lru_cache
from copy import deepcopy
from lxml import etree as ET

from openpyxl import load_workbook
from openpyxl.utils.datetime import to_excel
from services.draft_survey_excel_service import DraftSurveyExcelGenerator

NS = 'http://schemas.openxmlformats.org/spreadsheetml/2006/main'
REL = 'http://schemas.openxmlformats.org/officeDocument/2006/relationships'
TEMPLATE = Path(__file__).resolve().parents[1] / 'templates/draft_survey_template.xlsx'
MAX_BYTES = 8 * 1024 * 1024
PRINT_SHEETS = ('Draft', 'E', 'D1', 'D2')
READINGS = ('A8','E8','A9','E9','A10','E10','Z8','AD8','Z9','AD9','Z10','AD10')
RESULTS = {'initial_net':'M32','final_net':'AG33','initial_figure':'M34',
           'survey_figure':'AG34','bl_figure':'AG35','difference':'AG36'}
FLAG_GROUPS={'Draft':[('AN3','AN4')]+[tuple(f'{col}{r}' for col in ('I','J','K')) for r in range(30,37)],
             'General':[('B30','G30')]+[(f'W{r}',f'AC{r}') for r in range(34,40)]}


def flag_group(sheet,address):
    return next((f'{sheet}:{group[0]}' for group in FLAG_GROUPS.get(sheet,[]) if address in group),None)


def validate_source(raw):
    package(raw).close()
    book=load_workbook(BytesIO(raw),data_only=False,keep_links=False)
    baseline=load_workbook(TEMPLATE,data_only=False,keep_links=False)
    exceptions={('Draft','G18'):'=Deductions!P42',('Draft','AS19'):'=Deductions!AI54'}
    # Extra tank rows use the same row-local volume x density calculation.
    for r in (*range(11,41),*range(47,53)):
        exceptions['Deductions',f'P{r}']=f'=M{r}*J{r}'
        exceptions['Deductions',f'AI{r}']=f'=AF{r}*AC{r}'
    def normal(value):return str(value or '').upper().replace('=+','=').replace('$','').replace(' ','')
    if not {'Draft','General','Deductions','E'}.issubset(book.sheetnames):
        raise ValueError('Faltan hojas del formato oficial.')
    if normal(book['Draft']['G18'].value)!=normal('=Deductions!P42'):
        raise ValueError('El lastre inicial debe estar vinculado al total de Deductions!P42.')
    for sheet in book:
        if sheet.title not in baseline:raise ValueError('Hoja no reconocida: '+sheet.title)
        for row in sheet:
            for cell in row:
                if cell.data_type!='f':continue
                original=baseline[sheet.title][cell.coordinate].value
                allowed=exceptions.get((sheet.title,cell.coordinate))
                if normal(cell.value) not in {normal(original),normal(allowed)}:
                    raise ValueError(f'Formula diferente del formato auditado: {sheet.title}!{cell.coordinate}')
    # Core calculated outputs must never be replaced with hardcoded totals.
    for row in baseline['Draft']:
        for cell in row:
            if cell.data_type=='f' and cell.column<=49 and cell.coordinate not in ('AU8','AU9','AU10','AL13','AG29','AN29','AN32','AN35'):
                if book['Draft'][cell.coordinate].data_type!='f':
                    raise ValueError('Formula obligatoria ausente: Draft!'+cell.coordinate)
    book.close();baseline.close()


def package(raw, allow_unused_links=False):
    if not raw or len(raw) > MAX_BYTES:
        raise ValueError('El Excel excede el limite de 8 MB o esta vacio.')
    try:
        z = ZipFile(BytesIO(raw))
        infos = z.infolist()
        if len(infos) > 3000 or sum(i.file_size for i in infos) > 60 * 1024 * 1024:
            raise ValueError('El archivo expandido excede el limite permitido.')
        if len({i.filename for i in infos}) != len(infos):
            raise ValueError('El Excel contiene partes duplicadas.')
        for info in infos:
            name = info.filename.lower()
            if ('vbaproject' in name or ('externallinks/' in name and not allow_unused_links) or 'connections.xml' in name
                    or name.startswith('/') or '..' in name.split('/')):
                raise ValueError('No se permiten macros, conexiones ni vinculos externos.')
            if name.endswith('.rels'):
                for rel in ET.fromstring(z.read(info)):
                    if rel.get('TargetMode')!='External':continue
                    if allow_unused_links and 'externallinks/' in name:continue
                    if not rel.get('Type','').endswith('/hyperlink') or not rel.get('Target','').lower().startswith(('https://','http://','mailto:')):
                        raise ValueError('No se permiten recursos externos activos.')
            if name.endswith('.xml') and b'<!DOCTYPE' in z.read(info).upper():
                raise ValueError('El archivo contiene declaraciones XML no permitidas.')
            if name.startswith('xl/worksheets/') and name.endswith('.xml'):
                tree=ET.fromstring(z.read(info))
                for cell in tree.iter(f'{{{NS}}}c'):
                    address=cell.get('r','')
                    match=re.fullmatch(r'([A-Z]{1,3})([1-9][0-9]*)',address)
                    from openpyxl.utils.cell import column_index_from_string
                    if not match or int(match.group(2))>200 or column_index_from_string(match.group(1))>1000:
                        raise ValueError('El rango del archivo excede el formato admitido.')
        return z
    except BadZipFile as exc:
        raise ValueError('Seleccione un archivo XLSX valido.') from exc


def prepare_source(raw):
    """Remove obsolete external references only if no live formula uses them."""
    with package(raw,True) as z:
        root=ET.fromstring(z.read('xl/workbook.xml'))
        names=root.find(f'{{{NS}}}definedNames')
        stale=[n for n in (names if names is not None else []) if '[' in (n.text or '') or '#REF!' in (n.text or '')]
        formulas=[]
        for part in sheet_parts(z).values():
            formulas.extend(n.text or '' for n in ET.fromstring(z.read(part)).iter(f'{{{NS}}}f'))
        if any('[' in formula for formula in formulas):raise ValueError('Hay formulas con dependencias externas.')
        for name in stale:
            token=name.attrib['name']
            if any(re.search(r'(?<![\w.])'+re.escape(token)+r'(?![\w.])',f,re.I) for f in formulas):
                raise ValueError('La formula depende de un nombre externo o roto: '+token)
            names.remove(name)
        external=root.find(f'{{{NS}}}externalReferences')
        if external is not None:root.remove(external)
        changes={'xl/workbook.xml':ET.tostring(root,encoding='utf-8',xml_declaration=True)}
        for part in ('xl/_rels/workbook.xml.rels','[Content_Types].xml'):
            tree=ET.fromstring(z.read(part))
            for child in list(tree):
                if 'externallink' in str(child.attrib).lower():tree.remove(child)
            changes[part]=ET.tostring(tree,encoding='utf-8',xml_declaration=True)
        output=BytesIO()
        with ZipFile(output,'w',ZIP_DEFLATED) as dest:
            for item in z.infolist():
                if 'externallinks/' not in item.filename.lower():
                    dest.writestr(item,changes.get(item.filename,z.read(item.filename)))
    cleaned=output.getvalue()
    validate_source(cleaned)
    return cleaned


def sheet_parts(z):
    rels = ET.fromstring(z.read('xl/_rels/workbook.xml.rels'))
    paths = {r.attrib['Id']:posixpath.normpath(posixpath.join('xl',r.attrib['Target']))
             if not r.attrib['Target'].startswith('/') else r.attrib['Target'].lstrip('/') for r in rels}
    root = ET.fromstring(z.read('xl/workbook.xml'))
    return {s.attrib['name']:paths[s.attrib[f'{{{REL}}}id']] for s in root.find(f'{{{NS}}}sheets')}


def rewrite(raw, changed):
    output = BytesIO()
    with package(raw) as source, ZipFile(output, 'w', ZIP_DEFLATED) as dest:
        for item in source.infolist():
            dest.writestr(item, changed.get(item.filename, source.read(item.filename)))
    return output.getvalue()


def anchor(sheet, address):
    from openpyxl.utils.cell import coordinate_to_tuple
    row,column=coordinate_to_tuple(address)
    for region in sheet.merged_cells.ranges:
        if region.min_row<=row<=region.max_row and region.min_col<=column<=region.max_col:
            return sheet.cell(region.min_row,region.min_col).coordinate
    return address


def input_schema(book):
    result = {}
    for name, config in DraftSurveyExcelGenerator.EXCEL_MAPPING.items():
        if name not in book: continue
        sheet = book[name]
        for key, address in config['fields'].items():
            address = anchor(sheet,address)
            if sheet[address].data_type == 'f': continue
            result.setdefault((name,address),key.replace('_',' ').capitalize())
    for phase, cols in [('Initial',('A','D','G','J','M')),('Final',('T','W','Z','AC','AF'))]:
        for r in list(range(11,41)) + list(range(47,53)):
            for col,label in zip(cols,('Tank','Height','Sounding','Volume','Density')):
                address=anchor(book['Deductions'],f'{col}{r}')
                if book['Deductions'][address].data_type!='f':
                    result[('Deductions',address)]=f'{phase} {"ballast" if r<41 else "fresh water"} {r-10 if r<41 else r-46} {label}'
    for sheet in book:
        # Numeric ship-specific constants in the UNECE supporting forms.
        for row in sheet.iter_rows():
            for c in row:
                if isinstance(c.value,(float,int)) and not isinstance(c.value,bool):
                    result.setdefault((sheet.title,c.coordinate),f'{sheet.title} {c.coordinate}')
    for sheet,address in template_numeric_cells():
        if sheet in book and book[sheet][address].data_type!='f':
            result.setdefault((sheet,address),f'{sheet} {address}')
    for address in ('S19','AU9','A37'):
        if book['Draft'][address].data_type!='f':result[('Draft',address)]={'S19':'Decimal correction (Y/N)','AU9':'Final mid marks','A37':'Remarks'}[address]
    for address in ('X1','X3'):
        result.pop(('General',address),None)
    for address,label in (('A28','Hydrostatic tables issued by / date'),('A42','Remarks regarding reliability')):
        if book['General'][address].data_type!='f':result[('General',address)]=label
    if book['D2']['AJ10'].data_type!='f':result[('D2','AJ10')]='Final sounding trim (m)'
    for sheet,groups in FLAG_GROUPS.items():
        for group in groups:
            for address in group:
                if book[sheet][address].data_type!='f':result[sheet,address]=f'{sheet} {address}'
    return result


@lru_cache(maxsize=1)
def template_numeric_cells():
    book=load_workbook(TEMPLATE,keep_links=False)
    cells=frozenset((s.title,c.coordinate) for s in book for row in s for c in row
                    if type(c.value) in (int,float))
    book.close()
    return cells


def date_kind(sheet,address):
    if sheet=='Draft':
        if address in ('T2','AS2'):return 'date'
        if address in ('T3','T4','AS3','AS4'):return 'time'
    return None


def new_workbook(service):
    """Blank official form; retain formulas/styles, never another vessel's data."""
    raw=TEMPLATE.read_bytes()
    book=load_workbook(BytesIO(raw),keep_links=False)
    schema=input_schema(book)
    clear=set(schema)|{('General','A28'),('General','A42'),('Draft','A37')}
    seeds={('General','X1'):service['buque_contenedor'],('General','X3'):service['num_informe'],
           ('General','AB12'):service.get('cliente') or '',('General','AB13'):service.get('cliente') or '',
           ('General','H16'):service.get('puerto') or '',('General','AB16'):service.get('puerto') or '',
           ('Draft','AB4'):' - '.join(str(service.get(k) or '') for k in ('puerto','pais')).strip(' -'),
           ('Draft','S19'):'N'}
    fixes={('Draft','G18'):'Deductions!P42',('Deductions','P25'):'+M25*J25',('Deductions','P26'):'+M26*J26'}
    output=BytesIO()
    with ZipFile(BytesIO(raw)) as source,ZipFile(output,'w',ZIP_DEFLATED) as dest:
        parts=sheet_parts(source);changes={}
        for name,part in parts.items():
            tree=ET.fromstring(source.read(part));data=tree.find(f'{{{NS}}}sheetData')
            cells={c.get('r'):c for c in tree.iter(f'{{{NS}}}c')}
            targets={a for s,a in clear|set(seeds)|set(fixes) if s==name}
            for address in targets:
                if book[name][address].data_type=='f' and (name,address) not in fixes:continue
                cell=cells.get(address)
                if cell is None:
                    rownum=int(re.search(r'\d+$',address).group())
                    row=next((r for r in data if int(r.get('r'))==rownum),None)
                    if row is None:row=ET.SubElement(data,f'{{{NS}}}row',r=str(rownum))
                    cell=ET.SubElement(row,f'{{{NS}}}c',r=address)
                for child in list(cell):cell.remove(child)
                cell.attrib.pop('t',None)
                if (name,address) in fixes:ET.SubElement(cell,f'{{{NS}}}f').text=fixes[name,address]
                elif (name,address) in seeds:
                    cell.set('t','inlineStr')
                    ET.SubElement(ET.SubElement(cell,f'{{{NS}}}is'),f'{{{NS}}}t').text=str(seeds[name,address])
            from openpyxl.utils.cell import coordinate_to_tuple
            for cell in active_formula_cells(tree):
                cached=cell.find(f'{{{NS}}}v')
                if cached is not None:cell.remove(cached)
            for row in data:row[:]=sorted(row,key=lambda c:coordinate_to_tuple(c.get('r'))[1])
            data[:]=sorted(data,key=lambda r:int(r.get('r')))
            changes[part]=ET.tostring(tree,encoding='utf-8',xml_declaration=True)
        for item in source.infolist():dest.writestr(item,changes.get(item.filename,source.read(item.filename)))
    book.close()
    return prepare_source(output.getvalue())


def numeric_input(book,sheet,address):
    if flag_group(sheet,address):return False
    if sheet=='Draft':
        text_keys={'cargo','port_from','port_to','init_date','final_date','init_time_from','init_time_to','final_time_from','final_time_to'}
        for key,target in DraftSurveyExcelGenerator.EXCEL_MAPPING['Draft']['fields'].items():
            if anchor(book[sheet],target)==address:return key not in text_keys
    if sheet=='General':
        numeric_keys={'length_overall','length_between_pp','extreme_breadth','moulded_breadth','depth_overall_incl_keel_plate',
                      'moulded_depth','summer_draught','summer_freeboard','constant_declared','constant_calculated',
                      'light_displacement','light_shipweight_plan','summer_displacement','summer_deadweight','net_register_tons','gross_register_tons'}
        for key,target in DraftSurveyExcelGenerator.EXCEL_MAPPING['General']['fields'].items():
            if anchor(book[sheet],target)==address:return key in numeric_keys
    if sheet=='Deductions' and re.fullmatch(r'(D|G|J|M|W|Z|AC|AF)(1[1-9]|[23][0-9]|40|4[7-9]|5[0-2])',address):return True
    if sheet=='Deductions' and re.fullmatch(r'(A|T)(1[1-9]|[23][0-9]|40|4[7-9]|5[0-2])',address):return False
    if sheet in ('D1','D2') and address=='AJ10':return True
    return isinstance(book[sheet][address].value,(int,float)) or (sheet,address) in template_numeric_cells()


def compare_formula_results(before,after,tolerance=1e-8):
    """Compare every calculated cell, not just the headline cargo quantity."""
    old,new=formula_values(before),formula_values(after)
    differences=[]
    for address,(formula,a) in old.items():
        other,b=new.get(address,(None,None))
        equal=abs(a-b)<=tolerance if type(a) in (int,float) and type(b) in (int,float) else a==b
        if not equal or formula!=other:differences.append(f'{address[0]}!{address[1]}: {a} / {b}')
    if new.keys()!=old.keys():differences.append('El conjunto de formulas cambio.')
    return differences


def formula_values(raw):
    values={}
    with package(raw) as z:
        for sheet,part in sheet_parts(z).items():
            for cell in active_formula_cells(ET.fromstring(z.read(part))):
                formula=cell.find(f'{{{NS}}}f')
                node=cell.find(f'{{{NS}}}v');value=node.text if node is not None else None
                if value is not None and cell.get('t') not in ('str','e','s'):
                    value=float(value)
                values[(sheet,cell.get('r'))]=(formula.text,value)
    return values


def active_formula_cells(sheet):
    """Excel ignores covered cells in a merge; retain their dormant XML verbatim."""
    from openpyxl.utils.cell import range_boundaries,coordinate_to_tuple
    regions=[range_boundaries(m.get('ref')) for m in sheet.iter(f'{{{NS}}}mergeCell')]
    for cell in sheet.iter(f'{{{NS}}}c'):
        if cell.find(f'{{{NS}}}f') is None:continue
        row,col=coordinate_to_tuple(cell.get('r'))
        if any(left<=col<=right and top<=row<=bottom and (col!=left or row!=top)
               for left,top,right,bottom in regions):continue
        yield cell


@lru_cache(maxsize=8)
def inspect(raw,allow_incomplete=False):
    package(raw).close()
    book=load_workbook(BytesIO(raw),data_only=False,keep_links=False)
    cached=formula_values(raw)
    def cached_value(sheet,address):
        return cached[(sheet,address)][1] if (sheet,address) in cached else book[sheet][address].value
    if not {'Draft','General','Deductions','E'}.issubset(book.sheetnames):
        raise ValueError('El archivo no corresponde al formato oficial de Draft Survey.')
    schema=input_schema(book)
    sections=[]
    for name in ('General','Draft','Deductions',*tuple(s for s in book.sheetnames if s not in ('General','Draft','Deductions'))):
        cells=[]
        for (sheet,address),label in schema.items():
            if sheet!=name:continue
            cell=book[sheet][address]; value=cell.value
            group=flag_group(sheet,address)
            kind='flag' if group else date_kind(sheet,address) or ('date' if isinstance(value,(datetime,date)) else 'time' if isinstance(value,time) else 'number' if numeric_input(book,sheet,address) else 'text')
            if isinstance(value,datetime):value=value.date().isoformat()
            elif isinstance(value,(date,time)):value=value.isoformat()
            cells.append(dict(address=address,label=label,value=value,kind=kind,format=cell.number_format,group=group))
        if cells:sections.append(dict(name=name,cells=cells))
    results={k:cached_value('Draft',v) for k,v in RESULTS.items()}
    errors=[f'{s}!{a}: {v}' for (s,a),(_,v) in cached.items() if isinstance(v,str) and v.startswith(('#DIV/0!','#VALUE!','#REF!','#N/A','#NAME?','#NUM!','#NULL!'))]
    invalid=any(type(value) not in (int,float) or not math.isfinite(value) for value in results.values())
    if (invalid or errors) and not allow_incomplete:
        raise ValueError('El informe no tiene todos los resultados numericos calculados.')
    if invalid or errors:results={k:None for k in RESULTS}
    result=dict(sections=sections,results=results,vessel=str(cached_value('General','X1') or ''),
                report_number=str(cached_value('General','X3') or ''),formula_count=len(cached),calculation_pending=bool(invalid or errors),calculation_errors=errors[:30])
    result['deductions']=[]
    for phase,cols in [('Initial',('A','D','G','J','M','P')),('Final',('T','W','Z','AC','AF','AI'))]:
        for label,rows in [('Ballast',range(11,41)),('Fresh water',range(47,53))]:
            table={'title':phase+' '+label,'rows':[]}
            for r in rows:
                table['rows'].append([{'address':f'{col}{r}','value':cached_value('Deductions',f'{col}{r}'),
                    'editable':('Deductions',f'{col}{r}') in schema} for col in cols])
            result['deductions'].append(table)
    # Presentation metadata only: this never rewrites cells or evaluates formulas.
    result['layouts']={
        'Draft': sheet_layout(book['Draft'],cached_value,'A1:AW37',schema),
        'Hydrostatics': sheet_layout(book['Draft'],cached_value,'BA1:BK53',schema),
        'General': sheet_layout(book['General'],cached_value,'A1:AM54',schema),
    }
    book.close()
    return result


def sheet_layout(sheet,value_at,area,editable=()):
    from openpyxl.utils.cell import range_boundaries,get_column_letter,coordinate_to_tuple
    left,top,right,bottom=range_boundaries(area)
    merges={};covered=set()
    for region in sheet.merged_cells.ranges:
        if region.min_col<left or region.min_row<top or region.max_col>right or region.max_row>bottom:continue
        merges[(region.min_row,region.min_col)]=(region.max_row-region.min_row+1,region.max_col-region.min_col+1)
        covered.update((r,c) for r in range(region.min_row,region.max_row+1) for c in range(region.min_col,region.max_col+1) if (r,c)!=(region.min_row,region.min_col))
    def rgb(color):
        if color and color.type=='rgb' and re.fullmatch(r'[0-9A-Fa-f]{8}',color.rgb):return '#'+color.rgb[-6:]
        if color and color.type=='indexed':
            from openpyxl.styles.colors import COLOR_INDEX
            if 0<=color.indexed<len(COLOR_INDEX):return '#'+COLOR_INDEX[color.indexed][-6:]
        if color and color.type=='theme' and color.theme in (0,1):return '#ffffff' if color.theme==0 else '#000000'
        return None
    widths=[]
    for col in range(left,right+1):
        width=sheet.sheet_format.defaultColWidth or 8.43
        for dim in sheet.column_dimensions.values():
            if dim.min<=col<=dim.max:width=dim.width;break
        widths.append(max(10,round(width*7+5)))
    rows=[]
    for row in range(top,bottom+1):
        cells=[]
        for col in range(left,right+1):
            if (row,col) in covered:continue
            cell=sheet.cell(row,col);value=value_at(sheet.title,cell.coordinate)
            if isinstance(value,(datetime,date,time)):value=value.isoformat()
            rs,cs=merges.get((row,col),(1,1))
            cells.append(dict(address=cell.coordinate,value=value,format=cell.number_format,
                formula=cell.data_type=='f',rowspan=rs,colspan=cs,bold=bool(cell.font.bold),
                fill=rgb(cell.fill.fgColor) if cell.fill.patternType=='solid' else None,
                color=rgb(cell.font.color),align=cell.alignment.horizontal,rotation=cell.alignment.textRotation,
                borders=[bool(getattr(cell.border,side).style) if getattr(cell.border,side) else False for side in ('top','right','bottom','left')]))
        # Excel lets unmerged text spill into empty neighbours. Allocate that
        # visual space without swallowing any editable or calculated cell.
        visible=[];i=0
        while i<len(cells):
            cell=cells[i];i+=1
            blank_text=(sheet.title,cell['address']) in editable and cell['value'] is None and not numeric_input(sheet.parent,sheet.title,cell['address']) and not date_kind(sheet.title,cell['address']) and not flag_group(sheet.title,cell['address'])
            if ((isinstance(cell['value'],str) and len(cell['value'])>3) or blank_text) and cell['colspan']==1 and cell['rowspan']==1:
                while i<len(cells):
                    next_cell=cells[i]
                    if coordinate_to_tuple(next_cell['address'])[1]!=coordinate_to_tuple(cell['address'])[1]+cell['colspan']:break
                    if next_cell['value'] is not None or next_cell['formula'] or next_cell['rowspan']!=1 or (sheet.title,next_cell['address']) in editable:break
                    cell['colspan']+=next_cell['colspan'];i+=1
            visible.append(cell)
        rows.append(dict(number=row,cells=visible))
    return dict(sheet=sheet.title,columns=[get_column_letter(c) for c in range(left,right+1)],widths=widths,rows=rows)


@lru_cache(maxsize=8)
def input_metadata(raw):
    book=load_workbook(BytesIO(raw),data_only=False,keep_links=False)
    allowed={key:dict(value=book[key[0]][key[1]].value,is_date=book[key[0]][key[1]].is_date,
                     numeric=numeric_input(book,*key)) for key in input_schema(book)}
    epoch=book.epoch;book.close()
    return allowed,epoch


def patch_inputs(raw, edits):
    allowed,epoch=input_metadata(raw)
    proposed={(e.get('sheet'),e.get('address')):e.get('value') for e in edits}
    for sheet,groups in FLAG_GROUPS.items():
        for group in groups:
            if not any((sheet,a) in proposed for a in group):continue
            if sum(str(proposed.get((sheet,a),allowed.get((sheet,a),{}).get('value')) or '').upper()=='X' for a in group)>1:
                raise ValueError('Seleccione una sola opcion en '+sheet+' '+group[0])
    changes={}
    with package(raw) as z:
        parts=sheet_parts(z)
        roots={}
        seen=set()
        for edit in edits:
            sheet,address=edit.get('sheet'),edit.get('address')
            if (sheet,address) in seen:raise ValueError('Celda duplicada en la solicitud.')
            seen.add((sheet,address))
            if (sheet,address) not in allowed:
                raise ValueError(f'Celda no editable: {sheet}!{address}')
            value=edit.get('value')
            if flag_group(sheet,address) and value not in ('X','',None):raise ValueError('Opcion invalida: '+address)
            if isinstance(value,str) and (len(value)>4000 or value.startswith(('=','+','@'))):
                raise ValueError('El dato debe ser un valor, no una formula.')
            if isinstance(value,(dict,list,bool)) or isinstance(value,float) and not math.isfinite(value):
                raise ValueError('Valor de celda invalido.')
            old=allowed[sheet,address]
            if (old['is_date'] or date_kind(sheet,address)) and value not in (None,''):
                value=to_excel(datetime.fromisoformat(str(value)) if '-' in str(value) else time.fromisoformat(str(value)),epoch)
            elif sheet=='Deductions' and re.fullmatch(r'(G|Z)(1[1-9]|[23][0-9]|40|4[7-9]|5[0-2])',address) and str(value).upper() in ('EMPTY','GAUGE'):
                value=str(value).upper()
            elif old['numeric'] and value not in (None,''):
                # Manual decimal inputs may use the user's Spanish comma separator.
                number=str(value).strip()
                if ',' in number and '.' not in number and number.count(',')==1:number=number.replace(',','.')
                try:value=float(Decimal(number))
                except (InvalidOperation,ValueError) as exc:raise ValueError(f'{sheet}!{address}: numero invalido') from exc
                if not math.isfinite(value):raise ValueError('Numero invalido')
            if sheet not in roots:roots[sheet]=ET.fromstring(z.read(parts[sheet]))
            root=roots[sheet]
            data=root.find(f'{{{NS}}}sheetData')
            rownum=int(re.search(r'\d+$',address).group())
            row=next((r for r in data if int(r.attrib['r'])==rownum),None)
            if row is None:
                row=ET.SubElement(data,f'{{{NS}}}row',{'r':str(rownum)})
                data[:]=sorted(data,key=lambda n:int(n.attrib.get('r',0)))
            cell=next((c for c in row if c.attrib.get('r')==address),None)
            if cell is None:
                from openpyxl.utils.cell import column_index_from_string
                cell=ET.SubElement(row,f'{{{NS}}}c',{'r':address})
                row[:]=sorted(row,key=lambda n:column_index_from_string(re.match('[A-Z]+',n.attrib['r']).group()))
            for child in list(cell):cell.remove(child)
            cell.attrib.pop('t',None)
            if value not in (None,''):
                if isinstance(value,(float,int)):
                    ET.SubElement(cell,f'{{{NS}}}v').text=str(value)
                else:
                    cell.set('t','inlineStr')
                    ET.SubElement(ET.SubElement(cell,f'{{{NS}}}is'),f'{{{NS}}}t').text=str(value)
        for sheet,root in roots.items():changes[parts[sheet]]=ET.tostring(root,encoding='utf-8',xml_declaration=True)
    return rewrite(raw,changes)


def read_values(raw):
    # Streaming avoids reconstructing thousands of merged-cell borders.
    book=load_workbook(BytesIO(raw),data_only=True,read_only=True,keep_links=False)
    values={(s.title,c.coordinate):(c.data_type,c.value) for s in book for row in s for c in row if c.value is not None}
    epoch=book.epoch;book.close()
    return values,epoch


def refresh_view(baseline,raw):
    view=deepcopy(baseline);values,_=read_values(raw)
    def value(sheet,address):return values.get((sheet,address),(None,None))[1]
    for group in view['sections']:
        for cell in group['cells']:
            v=value(group['name'],cell['address'])
            if isinstance(v,datetime):v=v.date().isoformat()
            elif isinstance(v,(date,time)):v=v.isoformat()
            cell['value']=v
    for layout in view['layouts'].values():
        for row in layout['rows']:
            for cell in row['cells']:
                v=value(layout['sheet'],cell['address'])
                cell['value']=v.isoformat() if isinstance(v,(datetime,date,time)) else v
    for table in view['deductions']:
        for row in table['rows']:
            for cell in row:cell['value']=value('Deductions',cell['address'])
    results={k:value('Draft',a) for k,a in RESULTS.items()}
    errors=[f'{s}!{a}: {v}' for (s,a),(_,v) in formula_values(raw).items() if isinstance(v,str) and v.startswith(('#DIV/0!','#VALUE!','#REF!','#N/A','#NAME?','#NUM!','#NULL!'))]
    pending=bool(errors) or any(type(v) not in (int,float) or not math.isfinite(v) for v in results.values())
    view.update(results={k:None for k in RESULTS} if pending else results,calculation_pending=pending,calculation_errors=errors[:30])
    return view


@lru_cache(maxsize=8)
def recalculate(raw,allow_incomplete=False):
    binary=os.environ.get('LIBREOFFICE_PATH') or shutil.which('soffice') or shutil.which('libreoffice')
    if not binary:raise RuntimeError('LibreOffice no disponible; no se emitira un calculo sin verificar.')
    with tempfile.TemporaryDirectory(prefix='draft_calc_') as tmp:
        folder=Path(tmp);source=folder/'input.xlsx'
        dirty={}
        with package(raw) as z:
            for part in sheet_parts(z).values():
                sheet=ET.fromstring(z.read(part))
                for cell in active_formula_cells(sheet):
                    value=cell.find(f'{{{NS}}}v')
                    if value is not None:cell.remove(value)
                dirty[part]=ET.tostring(sheet,encoding='utf-8',xml_declaration=True)
            workbook=ET.fromstring(z.read('xl/workbook.xml'))
            props=workbook.find(f'{{{NS}}}calcPr')
            if props is None:props=ET.SubElement(workbook,f'{{{NS}}}calcPr')
            props.attrib.update({'calcMode':'auto','fullCalcOnLoad':'1','forceFullCalc':'1','calcId':'0'})
            dirty['xl/workbook.xml']=ET.tostring(workbook,encoding='utf-8',xml_declaration=True)
        source.write_bytes(rewrite(raw,dirty))
        dest=folder/'calculated';dest.mkdir()
        from services.draft_calc_runtime import convert
        if not convert(binary,source,dest/'input.xlsx'):
            profile=office_profile(folder/'profile','es-CR')
            subprocess.run([binary,'-env:UserInstallation='+profile,'--headless','--convert-to','xlsx','--outdir',str(dest),str(source)],
                           check=True,timeout=120,stdout=subprocess.PIPE,stderr=subprocess.PIPE,
                           creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        calculated=(dest/'input.xlsx').read_bytes()
    values,epoch=read_values(calculated)
    changed={}
    with package(raw) as z:
        for name,part in sheet_parts(z).items():
            root=ET.fromstring(z.read(part))
            for cell in active_formula_cells(root):
                kind,val=values.get((name,cell.attrib['r']),(None,None))
                if kind=='e' and not allow_incomplete:raise ValueError(f'Error de calculo: {name}!{cell.attrib["r"]}: {val}')
                for tag in ('v','is'):
                    old=cell.find(f'{{{NS}}}{tag}')
                    if old is not None:cell.remove(old)
                cell.attrib.pop('t',None)
                if isinstance(val,(datetime,date,time)):val=to_excel(val,epoch)
                if isinstance(val,bool):cell.set('t','b');val=int(val)
                elif isinstance(val,str):cell.set('t','e' if kind=='e' else 'str')
                ET.SubElement(cell,f'{{{NS}}}v').text='' if val is None else str(val)
            changed[part]=ET.tostring(root,encoding='utf-8',xml_declaration=True)
    return rewrite(raw,changed)


def office_profile(folder,locale='en-US'):
    """Deterministic calculation or rendering locale across server platforms."""
    user=folder/'user';user.mkdir(parents=True,exist_ok=True)
    registry=ET.Element('{http://openoffice.org/2001/registry}items',nsmap={'oor':'http://openoffice.org/2001/registry'})
    item=ET.SubElement(registry,'item',{'{http://openoffice.org/2001/registry}path':'/org.openoffice.Setup/L10N'})
    for name in ('ooLocale','ooSetupSystemLocale'):
        prop=ET.SubElement(item,'prop',{'{http://openoffice.org/2001/registry}name':name,'{http://openoffice.org/2001/registry}op':'fuse'})
        ET.SubElement(prop,'value').text=locale
    (user/'registrymodifications.xcu').write_bytes(ET.tostring(registry,encoding='UTF-8',xml_declaration=True))
    return folder.as_uri()
