"""MCI-only Draft report using the client-supplied December 2026 template."""
from datetime import datetime
from io import BytesIO
from pathlib import Path
import re
from zipfile import ZipFile, ZIP_DEFLATED
from lxml import etree as ET

TEMPLATE = Path(__file__).resolve().parents[1] / 'templates/draft_mci_report.docx'
W = 'http://schemas.openxmlformats.org/wordprocessingml/2006/main'
NS = {'w': W}


def _fill(paragraph, values):
    nodes = paragraph.findall('.//w:t', NS)
    text = ''.join(n.text or '' for n in nodes)
    substitutions={'MSL Marine Surveyors & Logistics':'MSL Marine Claims, Risk & Intelligence',
                   'Marine Surveyors & Logistics Group':'MSL Marine Claims, Risk & Intelligence',
                   'MSL Surveyor':'MCI Surveyor','MSL SURVEYOR':'MCI SURVEYOR',
                   'instructed MSL':'instructed MCI','Yera Built':'Year Built','Piert':'Pier'}
    for old,new in substitutions.items():
        if old in text:
            start=text.index(old)
            end=start+len(old)
            offset=0
            for node in nodes:
                value=node.text or ''
                right=offset+len(value)
                if right>start and offset<end:
                    node.text=value[:max(0,start-offset)]+(new if offset<=start else '')+value[max(0,end-offset):]
                offset=right
            text=''.join(n.text or '' for n in nodes)
    for match in reversed(list(re.finditer(r'\{([^{}]+)\}', text))):
        start, end = match.span()
        value = str(values.get(match[1]) or '')
        offset, inserted = 0, False
        for node in nodes:
            old = node.text or ''
            right = offset + len(old)
            if right > start and offset < end:
                node.text = old[:max(0, start-offset)] + (value if not inserted else '') + old[max(0, end-offset):]
                node.set('{http://www.w3.org/XML/1998/namespace}space', 'preserve')
                inserted = True
            offset = right


def render(data, part='complete'):
    if part not in ('complete', 'cover', 'report'):
        raise ValueError('Unknown MCI Draft document part')
    values = dict(data)
    values['word_shore_attribution'] = f"(BY {data['word_shore_operator']})" if data.get('word_shore_operator') else ''
    values['word_grt_nrt'] = ' / '.join(str(data.get(k) or '') for k in ('word_grt', 'word_nrt'))
    for key in ('arrived_buoy', 'nor_tendered', 'all_fast', 'initial_draft', 'commenced', 'completed', 'final_draft'):
        day = str(data.get(f'word_{key}_date') or '')[:10]
        clock = str(data.get(f'word_{key}_time') or '')[:5]
        if day:
            try:
                date = datetime.strptime(day, '%Y-%m-%d')
                months = ('January','February','March','April','May','June','July','August','September','October','November','December')
                day = f'{months[date.month-1]} {date.day}, {date.year}'
            except ValueError:
                pass
        values[f'word_{key}'] = f'{day} {clock} LT.'.strip() if day else ''
    with ZipFile(TEMPLATE) as source:
        changes = {}
        for name in source.namelist():
            if not name.startswith('word/') or not name.endswith('.xml'):
                continue
            tree = ET.fromstring(source.read(name))
            if name.startswith('word/header'):
                # Keep the letterhead within its reserved header area in Word/Writer.
                for paragraph in tree.findall('.//w:p', NS):
                    props = paragraph.find('w:pPr', NS)
                    if props is None:
                        props = ET.Element(f'{{{W}}}pPr'); paragraph.insert(0, props)
                    for tag in ('keepNext', 'keepLines', 'spacing'):
                        for node in props.findall('w:'+tag, NS): props.remove(node)
                    ET.SubElement(props, f'{{{W}}}spacing', {f'{{{W}}}before':'0', f'{{{W}}}after':'0', f'{{{W}}}line':'240', f'{{{W}}}lineRule':'auto'})
                    ET.SubElement(props, f'{{{W}}}keepNext', {f'{{{W}}}val':'0'})
            for p in tree.findall('.//w:p', NS):
                _fill(p, values)
            if name == 'word/document.xml':
                body = tree.find('w:body', NS)
                paragraphs = body.findall('w:p', NS)
                starts = [paragraphs[i] for i in (19, 40, 70)]
                # Explicit reference page boundaries replace blank-line pagination.
                for p in starts:
                    previous = p.getprevious()
                    while previous is not None and previous.tag == f'{{{W}}}p' and not previous.xpath('.//w:t[normalize-space()] | .//w:drawing | .//w:pict', namespaces=NS):
                        body.remove(previous)
                        previous = p.getprevious()
                    props = p.find('w:pPr', NS)
                    if props is None:
                        props = ET.Element(f'{{{W}}}pPr'); p.insert(0, props)
                    ET.SubElement(props, f'{{{W}}}pageBreakBefore')
                boundary = list(body).index(starts[0])
                if part == 'cover':
                    for node in list(body)[boundary:]:
                        if node.tag != f'{{{W}}}sectPr': body.remove(node)
                elif part == 'report':
                    for node in list(body)[:boundary]: body.remove(node)
                    for node in starts[0].findall('w:pPr/w:pageBreakBefore', NS): node.getparent().remove(node)
            changes[name] = ET.tostring(tree, encoding='utf-8', xml_declaration=True)
        output = BytesIO()
        with ZipFile(output, 'w', ZIP_DEFLATED) as target:
            for name in source.namelist(): target.writestr(name, changes.get(name, source.read(name)))
        return output.getvalue()
