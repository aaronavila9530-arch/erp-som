"""Draft exports share the verified workbook results, not manually typed totals."""
from datetime import date,datetime,time
from decimal import Decimal, ROUND_HALF_UP
from io import BytesIO
from pathlib import Path
from copy import deepcopy
import re
import posixpath
import os
import shutil
import subprocess
import tempfile
import uuid
from zipfile import ZipFile, ZIP_DEFLATED
from lxml import etree as ET
from openpyxl import load_workbook
from docx import Document
from services.draft_web_workbook import package,sheet_parts,rewrite,NS,PRINT_SHEETS,office_profile
from services.draft_survey_word_pdf_service import generate_draft_survey_word_pdf
from services.draft_survey_presentation_service import generate_draft_survey_presentation_pdf

NARRATIVE_FIELDS={
    'word_survey_requested_by':'Survey requested by','word_on_behalf_of':'On behalf of',
    'word_port':'Port','word_country':'Country','word_port_registry':'Registry / Flag',
    'word_year':'Year built','word_imo':'IMO','word_holds':'Holds','word_shore_scale':'Shore scale (MT)',
    'word_pier':'Pier / Berth','word_shore_operator':'Shore scale operator',
    **{f'word_{key}_{part}':label+' '+part for key,label in (
        ('arrived_buoy','Arrival at sea buoy'),('nor_tendered','NOR tendered'),('all_fast','All fast'),
        ('commenced','Commenced discharge'),('completed','Completed discharge')) for part in ('date','time')},
}


def convert(source,folder):
    binary=os.environ.get('LIBREOFFICE_PATH') or shutil.which('soffice') or shutil.which('libreoffice')
    if not binary:raise RuntimeError('LibreOffice no disponible.')
    profile=office_profile(folder/(source.stem+'-profile'))
    subprocess.run([binary,'-env:UserInstallation='+profile,'--headless','--convert-to','pdf','--outdir',str(folder),str(source)],
                   check=True,timeout=120,stdout=subprocess.PIPE,stderr=subprocess.PIPE,
                   creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
    target=folder/(source.stem+'.pdf')
    if not target.is_file():raise RuntimeError('No se pudo generar el PDF.')
    return target


def mci_text(text):
    text=re.sub(r'MSL\s+Marine\s+Surveyors\s+(?:And|and|&)\s+Logistics(?:\s+Group\.?)?',
                'MSL Marine Claims, Risk & Intelligence',text,flags=re.I)
    return re.sub(r'\bMSL(\s+Surveyors?)\b',r'MCI\1',text,flags=re.I)


def brand_images(z,changes,word=False):
    """Replace only identified corporate images, fitting within their old bounds."""
    from PIL import Image
    from branding import logo_asset
    logo=Path(logo_asset({'company_code':'MCI-CR'})).read_bytes()
    with Image.open(BytesIO(logo)) as image:ratio=image.width/image.height
    media={}
    for part in z.namelist():
        if not part.startswith('word/media/' if word else 'xl/media/'):continue
        try:
            with Image.open(BytesIO(z.read(part))) as image:size=image.size
        except Exception:continue
        sizes=((736,240),(639,754)) if word else ((598,149),(128,115))
        if size not in sizes:continue
        target=part.rsplit('.',1)[0]+'-mci.png' if not part.endswith('.png') else part
        media[part]=target;changes[target]=logo
    A='http://schemas.openxmlformats.org/drawingml/2006/main'
    R='http://schemas.openxmlformats.org/officeDocument/2006/relationships'
    for relpart in z.namelist():
        if not relpart.endswith('.rels'):continue
        tree=ET.fromstring(z.read(relpart));replaced=set()
        base=posixpath.dirname(posixpath.dirname(relpart))
        for rel in tree:
            path=posixpath.normpath(posixpath.join(base,rel.get('Target','')))
            if path in media:
                rel.set('Target',posixpath.relpath(media[path],base));replaced.add(rel.get('Id'))
        if not replaced:continue
        changes[relpart]=ET.tostring(tree,encoding='utf-8',xml_declaration=True)
        part=posixpath.join(base,posixpath.basename(relpart)[:-5])
        drawing=ET.fromstring(changes.get(part,z.read(part)))
        for blip in drawing.iter(f'{{{A}}}blip'):
            if blip.get(f'{{{R}}}embed') not in replaced:continue
            pic=next((p for p in blip.iterancestors() if ET.QName(p).localname=='pic'),None)
            if pic is None:continue
            ext=pic.find(f'.//{{{A}}}xfrm/{{{A}}}ext')
            if ext is None:continue
            width,height=int(ext.get('cx')),int(ext.get('cy'))
            width,height=min(width,int(height*ratio)),min(height,int(width/ratio))
            ext.set('cx',str(width));ext.set('cy',str(height))
            container=pic.getparent()
            if word:
                container=next((p for p in pic.iterancestors() if ET.QName(p).localname in ('inline','anchor')),None)
                if container is not None:
                    for e in container:
                        if ET.QName(e).localname=='extent':e.set('cx',str(width));e.set('cy',str(height))
            elif ET.QName(container).localname=='twoCellAnchor':
                ns=ET.QName(container).namespace
                container.tag=f'{{{ns}}}oneCellAnchor'
                container.attrib.pop('editAs',None)
                target=container.find(f'{{{ns}}}to')
                if target is not None:container.remove(target)
                container.insert(1,ET.Element(f'{{{ns}}}ext',cx=str(width),cy=str(height)))
        changes[part]=ET.tostring(drawing,encoding='utf-8',xml_declaration=True)
    if word:
        types=ET.fromstring(z.read('[Content_Types].xml'))
        if not any(x.get('Extension')=='png' for x in types):
            ET.SubElement(types,'{http://schemas.openxmlformats.org/package/2006/content-types}Default',Extension='png',ContentType='image/png')
        changes['[Content_Types].xml']=ET.tostring(types,encoding='utf-8',xml_declaration=True)


def report_data(item):
    book=load_workbook(BytesIO(bytes(item['workbook'])),data_only=True,keep_links=False)
    general,draft=book['General'],book['Draft']
    data=dict(item.get('narrative') or {})
    def value(sheet,cell):return sheet[cell].value
    def fmt(number,digits=2):
        return format(Decimal(str(number)).quantize(Decimal(1).scaleb(-digits),rounding=ROUND_HALF_UP),'f') if number is not None else ''
    vessel=re.sub(r'^(?:M/V|MV)\s*','',item['vessel'],flags=re.I).strip()
    data.update(company_code=item['company_code'],draft_report_number=item['report_number'],
        word_vessel=vessel,word_name=vessel,word_master=value(general,'H10') or '',
        word_chief_officer=value(general,'H11') or '',word_grt=fmt(value(general,'AG25'),0),
        word_nrt=fmt(value(general,'AG24'),0),word_product=value(draft,'AB2') or '',word_goods_product=value(draft,'AB2') or '',
        word_mt=fmt(value(draft,'AG35')),word_metric_tons=fmt(value(draft,'AG35')),
        word_draft_figures=fmt(value(draft,'AG34')),word_bl_figures=fmt(value(draft,'AG35')),
        word_difference=fmt(value(draft,'AG36')))
    bl=Decimal(str(value(draft,'AG35') or 0))
    data['word_percentage']=fmt(Decimal(str(value(draft,'AG36')))/bl*100,4) if bl else ''
    for phase,day,clock in [('initial','T2','T3'),('final','AS2','AS4')]:
        data[f'word_{phase}_draft_date']=str(value(draft,day) or '')[:10]
        data[f'word_{phase}_draft_time']=str(value(draft,clock) or '')[:8]
    if data.get('word_shore_scale'):
        from services.draft_survey_report_formatting import refresh_draft_difference
        text=str(data['word_shore_scale']).replace(' ','').replace('\u00a0','')
        if ',' in text and '.' in text:text=text.replace('.','').replace(',','.') if text.rfind(',')>text.rfind('.') else text.replace(',','')
        else:text=text.replace(',','.')
        try:
            shore=Decimal(text)
            if not shore.is_finite():raise ValueError('Numero no finito.')
            data['word_shore_scale']=fmt(shore)
        except Exception as exc:raise ValueError('Shore scale debe ser un numero valido.') from exc
        v=refresh_draft_difference({'word_draft_figures':data['word_shore_scale'],'word_bl_figures':data['word_bl_figures']})
        data.update(word_shore_bl=data['word_bl_figures'],word_shore_difference=v.get('word_difference',''),word_shore_percentage=v.get('word_percentage',''))
    else:
        for key in ('word_shore_bl','word_shore_difference','word_shore_percentage'):data[key]=''
    data.setdefault('word_survey_requested_by',item['client'])
    data.setdefault('word_on_behalf_of',item['client'])
    data['word_commenced']=' '.join(str(data.get(k) or '') for k in ('word_commenced_date','word_commenced_time')).strip()
    if item['company_code']=='MCI-CR':
        data['word_location']=' - '.join(str(data.get(k) or '').strip() for k in ('word_port','word_country') if data.get(k)) or str(value(draft,'AB4') or '')
        data['word_surveyor']=' / '.join(dict.fromkeys(str(value(general,c) or '').strip() for c in ('AB10','AB11') if value(general,c)))
    book.close()
    return data


def excel_preview_workbook(item):
    raw=branded_workbook(item);changes={}
    with package(raw) as z:
        book=ET.fromstring(z.read('xl/workbook.xml'))
        names=[s.get('name') for s in book.find(f'{{{NS}}}sheets')]
        for view in book.iter(f'{{{NS}}}workbookView'):view.set('activeTab',str(names.index('Draft')))
        changes['xl/workbook.xml']=ET.tostring(book,encoding='utf-8',xml_declaration=True)
        for name,part in sheet_parts(z).items():
            sheet=ET.fromstring(z.read(part))
            for view in sheet.iter(f'{{{NS}}}sheetView'):
                view.set('tabSelected','1' if name=='Draft' else '0')
                if name=='Draft':view.set('topLeftCell','A1')
            changes[part]=ET.tostring(sheet,encoding='utf-8',xml_declaration=True)
    return rewrite(raw,changes)


def branded_workbook(item,print_only=False):
    raw=bytes(item['workbook']);changes={}
    with package(raw) as z:
        workbook=ET.fromstring(z.read('xl/workbook.xml'))
        if print_only:
            sheets=workbook.find(f'{{{NS}}}sheets')
            # Keep all sheets and formulas. The print packet includes the four
            # certificate pages from the official reference, in that order.
            for node in sheets:node.set('state','visible' if node.attrib['name'] in PRINT_SHEETS else 'hidden')
            order={name:i for i,name in enumerate(PRINT_SHEETS)}
            original=list(sheets)
            sheets[:]=sorted(original,key=lambda x:order.get(x.attrib['name'],99))
            old_to_new={original.index(node):i for i,node in enumerate(sheets)}
            names=workbook.find(f'{{{NS}}}definedNames')
            if names is not None:
                for name in names:
                    if 'localSheetId' in name.attrib:name.set('localSheetId',str(old_to_new[int(name.attrib['localSheetId'])]))
            for view in workbook.iter(f'{{{NS}}}workbookView'):view.set('activeTab','0');view.set('firstSheet','0')
        changes['xl/workbook.xml']=ET.tostring(workbook,encoding='utf-8',xml_declaration=True)
        if item['company_code']=='MCI-CR':
            # Branding strings only. Formula text, values and number formats stay intact.
            for part in ['xl/sharedStrings.xml',*sheet_parts(z).values()]:
                if part not in z.namelist():continue
                tree=ET.fromstring(z.read(part))
                for t in tree.iter(f'{{{NS}}}t'):
                    text=t.text or ''
                    t.text=mci_text(text)
                for cell in tree.iter(f'{{{NS}}}c'):
                    if cell.get('t')=='str':
                        value=cell.find(f'{{{NS}}}v')
                        if value is not None and value.text:value.text=mci_text(value.text)
                changes[part]=ET.tostring(tree,encoding='utf-8',xml_declaration=True)
            brand_images(z,changes)
        parts=sheet_parts(z)
        styles=ET.fromstring(z.read('xl/styles.xml'))
        xfs=styles.find(f'{{{NS}}}cellXfs')
        draft=ET.fromstring(changes.get(parts['Draft'],z.read(parts['Draft'])))
        for cell in draft.iter(f'{{{NS}}}c'):
            if cell.get('r') not in ('AB2','AB3','AB4'):continue
            style=deepcopy(xfs[int(cell.get('s','0'))])
            alignment=style.find(f'{{{NS}}}alignment')
            if alignment is None:alignment=ET.SubElement(style,f'{{{NS}}}alignment')
            alignment.set('shrinkToFit','1');alignment.set('wrapText','0')
            style.set('applyAlignment','1');cell.set('s',str(len(xfs)));xfs.append(style)
        xfs.set('count',str(len(xfs)))
        changes['xl/styles.xml']=ET.tostring(styles,encoding='utf-8',xml_declaration=True)
        changes[parts['Draft']]=ET.tostring(draft,encoding='utf-8',xml_declaration=True)
        if print_only:
            formats=styles.find(f'{{{NS}}}numFmts')
            if formats is None:
                formats=ET.Element(f'{{{NS}}}numFmts');styles.insert(0,formats)
            next_id=max([163]+[int(n.get('numFmtId')) for n in formats])+1
            date_id,time_id=next_id,next_id+1
            label_id=next_id+2
            for number,code in ((date_id,'dd/mm/yyyy'),(time_id,'hh:mm'),(label_id,'General;General;;@')):
                ET.SubElement(formats,f'{{{NS}}}numFmt',numFmtId=str(number),formatCode=code)
            formats.set('count',str(len(formats)))
            for index,name in enumerate(PRINT_SHEETS,1):
                part=parts[name];sheet=ET.fromstring(changes.get(part,z.read(part)))
                dates={'T2','AS2'} if name=='Draft' else {'AB10'} if name in ('D1','D2') else set()
                times={'T3','T4','AS3','AS4'} if name=='Draft' else {'K10','S10'} if name in ('D1','D2') else set()
                for cell in sheet.iter(f'{{{NS}}}c'):
                    addr=cell.get('r','')
                    label=item['company_code']=='MCI-CR' and (
                        (name in ('D1','D2','E') and addr in ('Z3','Z4')) or
                        (name in ('D1','D2') and addr.startswith('B') and re.fullmatch(r'=?(?:\+)?Deductions![AT]\d+',cell.findtext(f'{{{NS}}}f',''))))
                    if not label and addr not in dates|times:continue
                    style=deepcopy(xfs[int(cell.get('s','0'))])
                    style.set('numFmtId',str(label_id if label else date_id if addr in dates else time_id))
                    style.set('applyNumberFormat','1');cell.set('s',str(len(xfs)));xfs.append(style)
                footer=sheet.find(f'{{{NS}}}headerFooter')
                if footer is None:
                    footer=ET.Element(f'{{{NS}}}headerFooter')
                    setup=sheet.find(f'{{{NS}}}pageSetup')
                    sheet.insert(list(sheet).index(setup)+1 if setup is not None else len(sheet),footer)
                odd=footer.find(f'{{{NS}}}oddFooter')
                if odd is None:odd=ET.SubElement(footer,f'{{{NS}}}oddFooter')
                odd.text=f'&R&9Page {index} of 4'
                changes[part]=ET.tostring(sheet,encoding='utf-8',xml_declaration=True)
            xfs.set('count',str(len(xfs)))
            changes['xl/styles.xml']=ET.tostring(styles,encoding='utf-8',xml_declaration=True)
    return rewrite(raw,changes)


def word(item,folder,cover=False):
    data=report_data(item)
    if item['company_code']=='MCI-CR':
        from services.draft_mci_word import render
        target=folder/('presentation.docx' if cover else 'report.docx')
        target.write_bytes(render(data,'cover' if cover else 'report'))
        return target
    # Retain the official cover background; apply company identity after generation.
    data['company_code']='MSL-CR'
    real=data['draft_report_number']; temporary=real+'-'+uuid.uuid4().hex
    data['draft_report_number']=temporary
    generator=generate_draft_survey_presentation_pdf if cover else generate_draft_survey_word_pdf
    path=Path(generator(data,output_format='docx'))
    try:
        doc=Document(path)
        if not cover:
            # Legacy Word recalculates differences from rounded displayed figures.
            # Restore the authoritative full-precision workbook-derived results.
            counts={'Difference':0,'Percentage':0}
            for paragraph in doc.paragraphs:
                for label,keys,unit in (
                    ('Difference',('word_difference','word_shore_difference'),'MT'),
                    ('Percentage',('word_percentage','word_shore_percentage'),'%')):
                    if paragraph.text.startswith(label+'\t'):
                        index=counts[label];counts[label]+=1
                        if index<len(keys):
                            text=f'{label}\t{data.get(keys[index],"")}\t {unit}'
                            if paragraph.runs:
                                paragraph.runs[0].text=text
                                for run in paragraph.runs[1:]:run.text=''
        for node in doc._element.iter():
            if node.tag.endswith('}t') and node.text:node.text=node.text.replace(temporary,real)
        for section in doc.sections:
            for part in (section.header,section.footer):
                for node in part._element.iter():
                    if node.tag.endswith('}t') and node.text:node.text=node.text.replace(temporary,real)
        target=folder/('presentation.docx' if cover else 'report.docx')
        doc.save(target)
        if item['company_code']=='MCI-CR':
            changes={}
            with ZipFile(target) as source:
                for part in source.namelist():
                    if not part.startswith('word/') or not part.endswith('.xml'):continue
                    tree=ET.fromstring(source.read(part))
                    for paragraph in tree.iter('{http://schemas.openxmlformats.org/wordprocessingml/2006/main}p'):
                        nodes=list(paragraph.iter('{http://schemas.openxmlformats.org/wordprocessingml/2006/main}t'))
                        text=''.join(n.text or '' for n in nodes)
                        revised=mci_text(text)
                        if text!=revised and nodes:
                            remaining=revised
                            for index,node in enumerate(nodes):
                                length=len(node.text or '')
                                node.text=remaining if index==len(nodes)-1 else remaining[:length]
                                remaining=remaining[length:]
                    for node in tree.iter('{http://schemas.openxmlformats.org/wordprocessingml/2006/main}t'):
                        if node.text:node.text=mci_text(node.text)
                    changes[part]=ET.tostring(tree,encoding='utf-8',xml_declaration=True)
                brand_images(source,changes,True)
                output=BytesIO()
                with ZipFile(output,'w',ZIP_DEFLATED) as dest:
                    for name in source.namelist():dest.writestr(name,changes.pop(name,source.read(name)))
                    for name,content in changes.items():dest.writestr(name,content)
            target.write_bytes(output.getvalue())
        return target
    finally:path.unlink(missing_ok=True)


def build(item,format):
    if format=='excel':return branded_workbook(item)
    if format=='word' and item['company_code']=='MCI-CR':
        from services.draft_mci_word import render
        return render(report_data(item))
    with tempfile.TemporaryDirectory(prefix='draft_web_export_') as tmp:
        folder=Path(tmp)
        if format=='word':return word(item,folder).read_bytes()
        cover_pdf=convert(word(item,folder,True),folder)
        if format=='presentation':return cover_pdf.read_bytes()
        report_pdf=convert(word(item,folder),folder)
        if format=='pdf':return report_pdf.read_bytes()
        certificate=folder/'certificate.xlsx';certificate.write_bytes(branded_workbook(item,True))
        certificate_pdf=convert(certificate,folder)
        from pypdf import PdfReader,PdfWriter
        writer=PdfWriter()
        for path in (cover_pdf,report_pdf):
            for page in PdfReader(path).pages:writer.add_page(page)
        # Calc exports named print areas even on hidden supporting sheets.
        # The ordered four certificate forms are the complete official annex.
        pages=PdfReader(certificate_pdf).pages
        if len(pages)<4:raise ValueError('El certificado no genero sus cuatro paginas.')
        for index,marker in enumerate(('INITIAL SURVEY','FORM "E"','FORM "D1"','FORM "D2"')):
            if marker not in pages[index].extract_text():
                raise ValueError('La paginacion del certificado no coincide con el formato oficial.')
            page=writer.add_page(pages[index])
            if f'Page {index+1} of 4' not in page.extract_text():
                from reportlab.pdfgen.canvas import Canvas
                overlay=BytesIO();canvas=Canvas(overlay,pagesize=(float(page.mediabox.width),float(page.mediabox.height)))
                canvas.setFont('Helvetica',9);canvas.drawRightString(float(page.mediabox.width)-28,12,f'Page {index+1} of 4');canvas.save()
                page.merge_page(PdfReader(BytesIO(overlay.getvalue())).pages[0])
        output=BytesIO();writer.write(output);return output.getvalue()
