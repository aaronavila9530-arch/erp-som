"""Web-only Draft Survey revisions; legacy desktop tables remain read-only."""
from pathlib import Path
import hashlib
import secrets
from typing import Literal
from fastapi import APIRouter, Depends, HTTPException, UploadFile, File, Form, Query
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, ConfigDict, Field
from psycopg2.extras import RealDictCursor, Json
from database import get_db
from routers.container_web import access, require
from services import draft_web_workbook as calc

router=APIRouter(prefix='/informes/draft',tags=['Draft Survey Web'])


@router.on_event('startup')
def warm_calculation_engine():
    from services.draft_calc_runtime import prewarm
    prewarm()


class Save(BaseModel):
    model_config=ConfigDict(extra='forbid')
    revision:int=Field(ge=1)
    edits:list[dict]=Field(default_factory=list,max_length=2000)
    narrative:dict=Field(default_factory=dict)
    submit:bool=False


class Status(BaseModel):
    revision:int=Field(ge=1)
    status:Literal['Approved','Rejected']


class Create(BaseModel):
    model_config=ConfigDict(extra='forbid')
    service_id:int=Field(gt=0)


def row(cur,rid,ctx,lock=False):
    cur.execute('SELECT * FROM draft_web_reports WHERE id=%s AND company_code=%s'+(' FOR UPDATE' if lock else ''),(rid,ctx['company']))
    item=cur.fetchone()
    if not item:raise HTTPException(404,'Informe no encontrado en esta empresa.')
    return item


def public(item,detail=False):
    data={k:v for k,v in item.items() if k not in ('workbook','source_workbook')}
    if detail:
        data['workbook_view']=calc.inspect(bytes(item['workbook']),allow_incomplete=True)
        calc.input_metadata(bytes(item['workbook']))
        from services.draft_browser_model import build
        data['calculation_model']=build(bytes(item['workbook']))
    return data


def archive(cur,item,user):
    cur.execute('''INSERT INTO draft_web_revisions(report_id,revision,workbook,narrative,results,status,changed_by)
        VALUES(%s,%s,%s,%s,%s,%s,%s)''',(item['id'],item['revision'],item['workbook'],Json(item['narrative']),Json(item['results']),item['status'],user))


@router.get('/assets/{name}')
def asset(name:Literal['draft.js','draft.css','draft-calculator.js']):
    return FileResponse(Path(__file__).resolve().parents[1]/'assets/draft'/name,media_type='text/javascript' if name.endswith('.js') else 'text/css')


@router.get('/bootstrap')
def bootstrap(ctx=Depends(access),conn=Depends(get_db)):
    from services.draft_web_export import NARRATIVE_FIELDS
    with conn.cursor() as c:
        c.execute("SELECT to_regclass('public.draft_web_reports') IS NOT NULL")
        ready=c.fetchone()[0]
    return dict(ready=ready,permissions=ctx['permissions'],company=ctx['company'],narrative_fields=NARRATIVE_FIELDS)


@router.get('/services')
def services(q:str=Query('',max_length=150),offset:int=Query(0,ge=0),ctx=Depends(access),conn=Depends(get_db),importing:bool=False):
    from services.report_selection import available
    with conn.cursor(cursor_factory=RealDictCursor) as c:
        return available(c,ctx['company'],'draft',q,offset,importing=importing)


_DESKTOP = """
    FROM general_draft_survey g
    JOIN servicios s ON s.num_informe=g.draft_report_number
    WHERE s.company_code=%s AND s.tipo='Buque'
      AND NULLIF(TRIM(s.num_informe),'') IS NOT NULL
      AND NOT EXISTS (SELECT 1 FROM servicios other WHERE other.num_informe=s.num_informe AND other.consec<>s.consec)
"""


@router.get('/desktop/{gid}/pdf')
def desktop_pdf(gid:int,ctx=Depends(access),conn=Depends(get_db)):
    from services.draft_survey_presentation_service import generate_draft_survey_presentation_pdf
    from services.draft_survey_word_pdf_service import generate_draft_survey_word_pdf
    from services.draft_survey_final_pdf_service import DraftSurveyFinalPdfService
    from tempfile import TemporaryDirectory
    with conn.cursor(cursor_factory=RealDictCursor) as c:
        c.execute("""SELECT w.*, COALESCE(NULLIF(TRIM(w.word_commenced),''),
                 NULLIF(TRIM(CONCAT_WS(' ',w.word_commenced_date,w.word_commenced_time)),'')) AS word_commenced
                 FROM draft_survey_word_report w JOIN draft_survey d ON d.id=w.draft_survey_id
                 WHERE (d.general_id,w.draft_report_number) IN (SELECT g.id,g.draft_report_number """+
                 _DESKTOP+" AND g.id=%s)",(ctx['company'],gid))
        rows=c.fetchall()
    if len(rows)!=1:
        raise HTTPException(404,'No hay un informe narrativo único de Escritorio.')
    with TemporaryDirectory() as tmp:
        parts=[generate_draft_survey_presentation_pdf(dict(rows[0])),generate_draft_survey_word_pdf(dict(rows[0]))]
        path=DraftSurveyFinalPdfService()._merge_pdfs(parts,str(Path(tmp)/'report.pdf'))
        return Response(Path(path).read_bytes(),media_type='application/pdf',headers={'Cache-Control':'no-store'})


@router.get('')
def listing(q:str=Query('',max_length=150),offset:int=Query(0,ge=0),ctx=Depends(access),conn=Depends(get_db)):
    with conn.cursor(cursor_factory=RealDictCursor) as c:
        term='%'+q+'%'
        alternate='%'+q.lower().replace('sumer','somer')+'%'
        c.execute('''WITH legacy AS (SELECT g.id,g.draft_report_number,g.vessel_mv,g.client,g.status,g.updated_at,s.operacion '''+_DESKTOP+'''),
            web AS (SELECT w.id,w.report_number,w.vessel,w.client,w.status,w.revision,w.updated_at,w.results,s.operacion
                    FROM draft_web_reports w LEFT JOIN servicios s ON s.consec=w.service_id AND s.company_code=w.company_code
                    WHERE w.company_code=%s)
            SELECT COALESCE(w.id,g.id) AS id,COALESCE(w.report_number,g.draft_report_number) AS report_number,
                   COALESCE(w.vessel,g.vessel_mv) AS vessel,COALESCE(w.client,g.client) AS client,
                   COALESCE(w.status,g.status) AS status,w.revision,GREATEST(w.updated_at,g.updated_at) AS updated_at,
                   COALESCE(w.results,'{}') AS results,w.id IS NULL AS desktop,g.id AS desktop_id,g.status AS desktop_status,
                   COALESCE(w.operacion,g.operacion) AS operation
            FROM web w FULL JOIN legacy g ON g.draft_report_number=w.report_number
            WHERE CONCAT_WS(' ',w.report_number,g.draft_report_number,w.vessel,g.vessel_mv,w.client,g.client) ILIKE %s
               OR CONCAT_WS(' ',w.vessel,g.vessel_mv) ILIKE %s
            ORDER BY updated_at DESC NULLS LAST,desktop,id DESC LIMIT 51 OFFSET %s''',
            (ctx['company'],ctx['company'],term,alternate,offset))
        rows=c.fetchall()
        return dict(data=rows[:50],more=len(rows)>50)


@router.post('/create')
def create_report(body:Create,ctx=Depends(access),conn=Depends(get_db)):
    require(ctx,'create')
    try:
        with conn.cursor(cursor_factory=RealDictCursor) as c:
            c.execute("SELECT * FROM servicios WHERE consec=%s AND company_code=%s AND tipo='Buque'",(body.service_id,ctx['company']))
            service=c.fetchone()
            if not service or not str(service.get('num_informe') or '').strip():raise HTTPException(404,'Servicio no encontrado en esta empresa.')
            from services.report_selection import require_new
            require_new(c,ctx['company'],'draft',service['num_informe'])
            c.execute('SELECT pg_advisory_xact_lock(hashtext(%s))',('draft_web:'+ctx['company']+':'+service['num_informe'],))
            c.execute('SELECT id FROM draft_web_reports WHERE company_code=%s AND report_number=%s',(ctx['company'],service['num_informe']))
            if c.fetchone():raise HTTPException(409,'Ya existe este informe. Abralo desde la lista para continuar.')
            c.execute('SELECT 1 FROM general_draft_survey WHERE draft_report_number=%s',(service['num_informe'],))
            if c.fetchone():raise HTTPException(409,'Ya existe en Escritorio. Consulte Editar / revisar.')
            source=calc.new_workbook(service)
            workbook=calc.recalculate(source,allow_incomplete=True)
            view=calc.inspect(workbook,allow_incomplete=True)
            narrative={'word_survey_requested_by':service.get('cliente') or '', 'word_on_behalf_of':service.get('cliente') or '',
                       'word_port':service.get('puerto') or '', 'word_country':service.get('pais') or ''}
            c.execute('''INSERT INTO draft_web_reports(company_code,service_id,report_number,vessel,client,workbook,source_workbook,
                source_filename,narrative,results,created_by,updated_by) VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING *''',
                (ctx['company'],body.service_id,service['num_informe'],service['buque_contenedor'],service['cliente'],workbook,workbook,
                 'Draft Survey - plantilla inicial.xlsx',Json(narrative),Json(view['results']),ctx['user'],ctx['user']))
            result=public(c.fetchone(),True)
        conn.commit();return result
    except ValueError as exc:
        conn.rollback();raise HTTPException(422,str(exc)) from exc
    except Exception:
        conn.rollback();raise


@router.post('/import')
def import_report(service_id:int=Form(...),file:UploadFile=File(...),ctx=Depends(access),conn=Depends(get_db)):
    require(ctx,'create')
    raw=file.file.read(calc.MAX_BYTES+1)
    try:
        cleaned=calc.prepare_source(raw)
        calculated=calc.recalculate(cleaned)
        view=calc.inspect(calculated)
        differences=calc.compare_formula_results(cleaned,calculated)
        if differences:
            raise ValueError('El archivo tiene resultados guardados distintos al recalculo: '+'; '.join(differences[:5]))
        with conn.cursor(cursor_factory=RealDictCursor) as c:
            c.execute("SELECT * FROM servicios WHERE consec=%s AND company_code=%s AND tipo='Buque'",(service_id,ctx['company']))
            service=c.fetchone()
            if not service or not service.get('num_informe'):raise HTTPException(404,'Servicio no encontrado.')
            from services.report_selection import require_new
            require_new(c,ctx['company'],'draft',service['num_informe'])
            def norm(s):return ''.join(x for x in str(s).upper().replace('M/V','').removeprefix('MV') if x.isalnum())
            if norm(view['vessel'])!=norm(service['buque_contenedor']):raise ValueError('El buque del Excel no coincide con el servicio.')
            if view['report_number'].strip() and view['report_number'].strip()!=service['num_informe']:raise ValueError('El numero de informe del Excel no coincide con el servicio.')
            c.execute('SELECT pg_advisory_xact_lock(hashtext(%s))',('draft_web:'+ctx['company']+':'+service['num_informe'],))
            c.execute('SELECT id FROM draft_web_reports WHERE company_code=%s AND report_number=%s',(ctx['company'],service['num_informe']))
            if c.fetchone():raise HTTPException(409,'Ya existe una copia web. Abrala desde Revisar.')
            c.execute('SELECT COUNT(DISTINCT company_code) FROM servicios WHERE num_informe=%s',(service['num_informe'],))
            if c.fetchone()['count']!=1:raise ValueError('Numero de informe ambiguo entre empresas.')
            c.execute('SELECT * FROM draft_survey_word_report WHERE draft_report_number=%s ORDER BY id DESC LIMIT 1',(service['num_informe'],))
            old=c.fetchone() or {}
            narrative={k:str(v) if v is not None else '' for k,v in old.items() if k.startswith('word_')}
            c.execute('''INSERT INTO draft_web_reports(company_code,service_id,report_number,vessel,client,workbook,source_workbook,
                source_filename,narrative,results,created_by,updated_by) VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING *''',
                (ctx['company'],service_id,service['num_informe'],service['buque_contenedor'],service['cliente'],calculated,raw,
                 Path(file.filename or 'source.xlsx').name,Json(narrative),Json(view['results']),ctx['user'],ctx['user']))
            result=public(c.fetchone(),True)
        conn.commit();return result
    except ValueError as exc:
        conn.rollback();raise HTTPException(422,str(exc)) from exc
    except Exception:
        conn.rollback();raise


@router.get('/{rid}')
def detail(rid:int,ctx=Depends(access),conn=Depends(get_db)):
    with conn.cursor(cursor_factory=RealDictCursor) as c:return public(row(c,rid,ctx),True)


@router.patch('/{rid}')
def save(rid:int,body:Save,ctx=Depends(access),conn=Depends(get_db)):
    require(ctx,'edit')
    try:
        with conn.cursor(cursor_factory=RealDictCursor) as c:old=row(c,rid,ctx)
        if old['revision']!=body.revision:raise HTTPException(409,'El informe cambio. Sus cambios se conservan; recargue antes de guardar.')
        if old['status']=='Approved':raise HTTPException(409,'Rechace el informe aprobado antes de editarlo.')
        from services.draft_web_export import NARRATIVE_FIELDS
        if set(body.narrative)-set(NARRATIVE_FIELDS):raise ValueError('Campos narrativos no permitidos.')
        if any(not isinstance(v,str) or len(v)>6000 for v in body.narrative.values()):raise ValueError('Texto invalido.')
        updated=calc.recalculate(calc.patch_inputs(bytes(old['workbook']),body.edits),allow_incomplete=not body.submit)
        view=calc.inspect(updated,allow_incomplete=not body.submit)
        with conn.cursor(cursor_factory=RealDictCursor) as c:
            current=row(c,rid,ctx,True)
            if current['revision']!=body.revision:raise HTTPException(409,'Otro usuario guardo durante el calculo. Sus cambios no fueron aplicados.')
            archive(c,current,ctx['user'])
            narrative={**current['narrative'],**body.narrative}
            c.execute('''UPDATE draft_web_reports SET workbook=%s,narrative=%s,results=%s,status=%s,
                revision=revision+1,updated_at=NOW(),updated_by=%s WHERE id=%s RETURNING *''',
                (updated,Json(narrative),Json(view['results']),'Pending for review' if body.submit else 'Draft',ctx['user'],rid))
            result=public(c.fetchone(),True)
        conn.commit();return result
    except ValueError as exc:
        conn.rollback();raise HTTPException(422,str(exc)) from exc
    except Exception:
        conn.rollback();raise


def transient_calculation(rid, body, ctx, conn):
    with conn.cursor(cursor_factory=RealDictCursor) as c: item=dict(row(c,rid,ctx))
    if item['revision']!=body.revision:
        raise HTTPException(409,'El informe cambio. Sus datos permanecen en pantalla; revise la version antes de guardar.')
    if body.edits:
        require(ctx,'edit')
        if item['status']=='Approved':raise HTTPException(409,'No se puede modificar un informe aprobado.')
    try:
        from services.draft_web_export import NARRATIVE_FIELDS
        if set(body.narrative)-set(NARRATIVE_FIELDS):raise ValueError('Campos narrativos no permitidos.')
        if any(not isinstance(v,str) or len(v)>6000 for v in body.narrative.values()):raise ValueError('Texto invalido.')
        original=bytes(item['workbook'])
        baseline=calc.inspect(original,allow_incomplete=True)
        item['workbook']=calc.recalculate(calc.patch_inputs(original,body.edits),allow_incomplete=True) if body.edits else original
        view=calc.refresh_view(baseline,item['workbook']) if body.edits else baseline
        item['results']=view['results']
        item['narrative']={**item['narrative'],**body.narrative}
        with conn.cursor(cursor_factory=RealDictCursor) as c:
            if row(c,rid,ctx)['revision']!=body.revision:
                raise HTTPException(409,'Otro usuario guardo durante el calculo. Sus datos permanecen en pantalla.')
        return item,view
    except ValueError as exc:raise HTTPException(422,str(exc)) from exc


@router.post('/{rid}/calculate')
def calculate(rid:int,body:Save,ctx=Depends(access),conn=Depends(get_db)):
    item,view=transient_calculation(rid,body,ctx,conn)
    return dict(revision=item['revision'],results=view['results'],workbook_view=view)


@router.post('/{rid}/preview')
def preview(rid:int,body:Save,ctx=Depends(access),conn=Depends(get_db)):
    item,_=transient_calculation(rid,body,ctx,conn)
    from services.draft_web_export import build
    return Response(build(item,'excel'),media_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        headers={'Content-Disposition':f'attachment; filename="{item["report_number"]}_Draft_Preview.xlsx"'})


@router.post('/{rid}/open-excel')
def open_excel(rid:int,body:Save,ctx=Depends(access),conn=Depends(get_db)):
    item,view=transient_calculation(rid,body,ctx,conn)
    from services.draft_web_export import excel_preview_workbook
    workbook=excel_preview_workbook(item)
    token=secrets.token_urlsafe(32)
    with conn.cursor() as c:
        c.execute('DELETE FROM draft_excel_previews WHERE expires_at<=NOW()')
        c.execute('''DELETE FROM draft_excel_previews WHERE token_hash IN (
            SELECT token_hash FROM draft_excel_previews WHERE created_by=%s AND company_code=%s
            ORDER BY expires_at DESC OFFSET 2)''',(ctx['user'],ctx['company']))
        c.execute('''INSERT INTO draft_excel_previews(token_hash,report_id,company_code,created_by,workbook)
            VALUES(%s,%s,%s,%s,%s)''',(hashlib.sha256(token.encode()).hexdigest(),rid,ctx['company'],ctx['user'],workbook))
    conn.commit()
    return {'path':f'/informes/draft/office-preview/{token}/Draft-{token[:8]}.xlsx','expires_in':600,
            'workbook_view':view,'results':view['results']}


@router.api_route('/office-preview/{token}/{filename}',methods=['GET','HEAD'])
def office_preview(token:str,filename:str,conn=Depends(get_db)):
    # Excel cannot forward the browser's auth headers. This short-lived bearer
    # grants read-only access to one authorized snapshot, never the reports API.
    if len(token)!=43 or filename!=f'Draft-{token[:8]}.xlsx':raise HTTPException(404,'Previsualizacion no disponible.')
    with conn.cursor() as c:
        c.execute('SELECT workbook FROM draft_excel_previews WHERE token_hash=%s AND expires_at>NOW()',
                  (hashlib.sha256(token.encode()).hexdigest(),))
        item=c.fetchone()
    if not item:raise HTTPException(404,'Previsualizacion vencida. Vuelva a abrirla desde SOM.')
    return Response(bytes(item[0]),media_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
                    headers={'Content-Disposition':f'inline; filename="{filename}"','Cache-Control':'no-store',
                             'Referrer-Policy':'no-referrer','X-Content-Type-Options':'nosniff'})


@router.post('/{rid}/status')
def status(rid:int,body:Status,ctx=Depends(access),conn=Depends(get_db)):
    require(ctx,'approve')
    try:
        with conn.cursor(cursor_factory=RealDictCursor) as c:
            item=row(c,rid,ctx,True)
            if item['revision']!=body.revision:raise HTTPException(409,'El informe cambio.')
            if body.status=='Approved' and item['status']!='Pending for review':raise HTTPException(409,'Envie el informe a revision primero.')
            if body.status=='Approved':
                try:calc.inspect(bytes(item['workbook']))
                except ValueError as exc:raise HTTPException(422,str(exc)) from exc
            archive(c,item,ctx['user'])
            c.execute('UPDATE draft_web_reports SET status=%s,revision=revision+1,updated_by=%s,updated_at=NOW() WHERE id=%s RETURNING *',(body.status,ctx['user'],rid))
            result=public(c.fetchone(),True)
        conn.commit();return result
    except Exception:conn.rollback();raise


@router.get('/{rid}/export/{format}')
def export(rid:int,format:Literal['excel','word','presentation','pdf','complete','source'],ctx=Depends(access),conn=Depends(get_db)):
    with conn.cursor(cursor_factory=RealDictCursor) as c:item=dict(row(c,rid,ctx))
    from services.draft_web_export import build
    try:
        if format!='source':calc.inspect(bytes(item['workbook']))
        content=bytes(item['source_workbook']) if format=='source' else build(item,format)
    except ValueError as exc:raise HTTPException(422,str(exc)) from exc
    extension='xlsx' if format in ('excel','source') else 'docx' if format=='word' else 'pdf'
    media='application/pdf' if extension=='pdf' else 'application/vnd.openxmlformats-officedocument.'+('spreadsheetml.sheet' if extension=='xlsx' else 'wordprocessingml.document')
    return Response(content,media_type=media,headers={'Content-Disposition':f'attachment; filename="{item["report_number"]}_Draft_Survey.{extension}"'})
