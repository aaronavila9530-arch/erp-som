"""Single-report capabilities. Guest requests never supply the target or company."""
import hashlib
import secrets
from datetime import datetime
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, Depends, Header, HTTPException, Response
from fastapi.responses import FileResponse
from psycopg2.extras import RealDictCursor
from pydantic import BaseModel, Field, ValidationError
from database import get_db
from security.gmail_access import require_gmail_admin
from routers import certificates_web as cert, container_web as containers, draft_web as draft
from routers import logra_web as logra, mci_surveys_web as mci, tally

router = APIRouter(prefix='/report-links')
assets = Path(__file__).resolve().parents[1]/'assets'/'report_links'


@router.get('')
def page():
    return FileResponse(assets/'guest.html', headers={'Cache-Control':'no-store',
        'Referrer-Policy':'no-referrer','X-Robots-Tag':'noindex',
        'Content-Security-Policy':"default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; frame-ancestors 'none'; base-uri 'none'; form-action 'none'"})


@router.get('/assets/{name}')
def script(name: Literal['admin.js','guest.js']):
    return FileResponse(assets/name,media_type='text/javascript',headers={'Cache-Control':'no-cache'})


def context(company, edit=False, user='admin'):
    return dict(company=company,user=user,editable=edit,permissions=dict(view=True,edit=edit,create=False,approve=False))


def admin(principal=Depends(require_gmail_admin),conn=Depends(get_db)):
    if principal['company'] not in ('MCI-CR','MSL-CR'):
        raise HTTPException(403)
    with conn.cursor() as cur:
        cur.execute("""CREATE TABLE IF NOT EXISTS report_access_links(
            id BIGSERIAL PRIMARY KEY, digest TEXT UNIQUE NOT NULL, company TEXT NOT NULL,
            target TEXT NOT NULL, rid BIGINT NOT NULL, label TEXT NOT NULL,
            recipient TEXT NOT NULL, category TEXT NOT NULL, editable BOOLEAN NOT NULL,
            issuer TEXT NOT NULL, created_at TIMESTAMPTZ DEFAULT now(),
            expires_at TIMESTAMPTZ NOT NULL, revoked_at TIMESTAMPTZ, revoked_by TEXT);
            CREATE TABLE IF NOT EXISTS report_access_events(
            id BIGSERIAL PRIMARY KEY, link_id BIGINT REFERENCES report_access_links,
            occurred_at TIMESTAMPTZ DEFAULT clock_timestamp(), action TEXT NOT NULL)""")
    conn.commit()
    return context(principal['company'],user=principal['user'])


def types(ctx):
    options={'draft':'Draft Survey','containers':'Contenedores (clásico)','tally':'Tally','logra':'LOGRA (compartido)'}
    options.update({'cert:'+k:v['title'] for k,v in cert.bootstrap(ctx)['types'].items()})
    if ctx['company']=='MCI-CR':
        options.update({'mci:'+k:v for k,v in zip(
            ('container','vessel','condition','cargo','logistics','port_captancy','crane'),
            ('Container Survey','Vessel Survey','Vessel Condition','Cargo Condition','Logistics Supervision','Port Captancy','Crane Inspections'))})
    return options


@router.get('/admin')
def listing(ctx=Depends(admin),conn=Depends(get_db)):
    with conn.cursor(cursor_factory=RealDictCursor) as cur:
        cur.execute("""SELECT id,label,recipient,category,editable,issuer,expires_at,revoked_at,
            expires_at>now() AND revoked_at IS NULL AS active FROM report_access_links
            WHERE company=%s ORDER BY id DESC""",(ctx['company'],))
        return dict(types=types(ctx),links=cur.fetchall())


@router.get('/admin/search')
def search(target:str,q:str='',offset:int=0,ctx=Depends(admin),conn=Depends(get_db)):
    if target not in types(ctx) or len(q)>150 or offset<0:raise HTTPException(422)
    family,_,kind=target.partition(':')
    if family=='tally':
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute('SELECT id,name FROM tally_projects WHERE company_code=%s AND name ILIKE %s ORDER BY id DESC LIMIT 50 OFFSET %s',
                        (ctx['company'],'%'+q+'%',offset))
            rows=cur.fetchall()
    else:
        fn={'draft':draft,'containers':containers,'cert':cert,'mci':mci,'logra':logra}[family]
        args={'cert':dict(kind=kind,status=''),'containers':dict(status=''),'mci':dict(kind=kind),'logra':dict(kind='all')}
        rows=fn.listing(q=q,offset=offset,ctx=ctx,conn=conn,**args.get(family,{}))['data']
    return [dict(id=r['id'],label=' · '.join(dict.fromkeys(str(r[k]) for k in
        ('id','name','title','number','report_number','linked_report_number','report_no','cert_no','vessel','client','customer','requested_by','status') if r.get(k)))) for r in rows]


Category=Literal['Empleado','Proveedor','Surveyor']


@router.get('/admin/recipients')
def recipients(category:Category,ctx=Depends(admin),conn=Depends(get_db)):
    table={'Empleado':'empleados','Proveedor':'proveedor','Surveyor':'surveyor'}[category]
    fallback="NULLIF(TRIM(nombrecomercial),'')" if category=='Proveedor' else 'NULL'
    with conn.cursor(cursor_factory=RealDictCursor) as cur:
        cur.execute(f"""SELECT codigo::text AS code,
            COALESCE(NULLIF(TRIM(CONCAT_WS(' ',nombre,apellidos)),''),{fallback},codigo::text) AS name
            FROM {table} WHERE company_code=%s AND COALESCE(activo,TRUE)
            AND NULLIF(TRIM(codigo::text),'') IS NOT NULL ORDER BY name,code""",(ctx['company'],))
        return cur.fetchall()


class Issue(BaseModel):
    target:str
    rid:int=Field(gt=0)
    category:Category
    recipient_code:str=Field(min_length=1,max_length=150)
    editable:bool
    expires_at:datetime
    q:str=''
    offset:int=0


@router.post('/admin')
def issue(body:Issue,response:Response,ctx=Depends(admin),conn=Depends(get_db)):
    rows=search(body.target,body.q,body.offset,ctx,conn)
    label=next((r['label'] for r in rows if r['id']==body.rid),None)
    matches=[r for r in recipients(body.category,ctx,conn) if r['code']==body.recipient_code]
    if len(matches)!=1:raise HTTPException(422,'Seleccione un destinatario activo de Master Data.')
    recipient=matches[0]['name']+' ('+body.recipient_code+')'
    if not label or not body.expires_at.tzinfo:raise HTTPException(422,'Revise el informe y vencimiento.')
    token=secrets.token_urlsafe(32)
    with conn.cursor() as cur:
        cur.execute("""INSERT INTO report_access_links(digest,company,target,rid,label,recipient,category,editable,issuer,expires_at)
            SELECT %s,%s,%s,%s,%s,%s,%s,%s,%s,%s WHERE %s>clock_timestamp() RETURNING id""",
            (hashlib.sha256(token.encode()).hexdigest(),ctx['company'],body.target,body.rid,
             types(ctx)[body.target]+' · '+label,recipient,body.category,body.editable,ctx['user'],body.expires_at,body.expires_at))
        if not cur.fetchone():raise HTTPException(422,'El vencimiento debe ser futuro.')
    conn.commit()
    response.headers['Cache-Control']='no-store'
    return {'path':'/report-links#'+token}


@router.delete('/admin/{lid}')
def revoke(lid:int,ctx=Depends(admin),conn=Depends(get_db)):
    with conn.cursor() as cur:
        cur.execute('UPDATE report_access_links SET revoked_at=now(),revoked_by=%s WHERE id=%s AND company=%s AND revoked_at IS NULL',
                    (ctx['user'],lid,ctx['company']))
        if not cur.rowcount:raise HTTPException(404)
    conn.commit()
    return {'ok':True}


@router.get('/admin/{lid}/events')
def events(lid:int,ctx=Depends(admin),conn=Depends(get_db)):
    with conn.cursor(cursor_factory=RealDictCursor) as cur:
        cur.execute("""SELECT occurred_at,action FROM report_access_events e JOIN report_access_links l
            ON e.link_id=l.id WHERE l.company=%s AND l.id=%s ORDER BY e.id DESC LIMIT 100""",(ctx['company'],lid))
        return cur.fetchall()


def guest(response:Response,x_report_token:str=Header(default=''),conn=Depends(get_db)):
    response.headers['Cache-Control']='no-store'
    if len(x_report_token)!=43:raise HTTPException(401)
    with conn.cursor(cursor_factory=RealDictCursor) as cur:
        cur.execute("""SELECT id,company,target,rid,recipient,editable,expires_at,label FROM report_access_links
            WHERE digest=%s AND revoked_at IS NULL AND expires_at>clock_timestamp() FOR SHARE""",
            (hashlib.sha256(x_report_token.encode()).hexdigest(),))
        link=cur.fetchone()
    if not link:raise HTTPException(401,'Enlace vencido o revocado.')
    ctx=context(link['company'],link['editable'],'link-'+str(link['id']))
    # Tally's normal schema initializer commits. Keep the link lock and audit
    # in the save transaction for projects already provisioned by SOM.
    ctx['existing_project_only']=True
    if link['target'] not in types(ctx):raise HTTPException(403)
    return link,ctx


def event(conn,link,action):
    with conn.cursor() as cur:
        cur.execute('INSERT INTO report_access_events(link_id,action) VALUES (%s,%s)',(link['id'],action))


@router.get('/guest')
def open_link(pair=Depends(guest),conn=Depends(get_db)):
    link,ctx=pair
    family,_,kind=link['target'].partition(':')
    rid=link['rid']
    if family=='tally':
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute('SELECT id,name,holds,revision FROM tally_projects WHERE id=%s AND company_code=%s',(rid,ctx['company']))
            project=cur.fetchone()
            if not project:raise HTTPException(404)
            cur.execute('SELECT name FROM tally_companies WHERE company_code=%s',(ctx['company'],))
            boot=dict(projects=[project],companies=[r['name'] for r in cur.fetchall()],services=[],drivers=[],
                      restricted=True,editable=ctx['editable'],company=ctx['company'],username=ctx['user'])
    elif family=='cert':
        boot=cert.bootstrap(ctx)
        boot['types']={kind:boot['types'][kind]}
    elif family=='mci':boot=mci.bootstrap(kind,ctx,conn)
    elif family=='draft':boot=draft.bootstrap(ctx,conn)
    elif family=='logra':boot=logra.bootstrap(ctx)
    else:boot=containers.bootstrap(ctx)
    event(conn,link,'Apertura')
    conn.commit()
    return dict(link=link,boot=boot)


@router.post('/guest/portia-text')
def guest_portia(body: cert.Proposal,pair=Depends(guest),conn=Depends(get_db)):
    link,ctx=pair
    if not link['editable'] or link['target']=='tally':
        raise HTTPException(403)
    event(conn,link,'PORTIA')
    conn.commit()
    return cert.propose(body,ctx)


@router.get('/guest/report')
def detail(pair=Depends(guest),conn=Depends(get_db)):
    link,ctx=pair
    family,_,kind=link['target'].partition(':')
    rid=link['rid']
    if family=='cert':return cert.detail(kind,rid,ctx,conn)
    if family=='tally':raise HTTPException(404)
    data={'mci':mci,'containers':containers,'draft':draft,'logra':logra}[family].detail(rid,ctx,conn)
    if family=='mci' and data['data']['kind']!=kind:raise HTTPException(403)
    return data


@router.get('/guest/status')
def status(pair=Depends(guest)):
    return {'active':True}


@router.patch('/guest/report')
def save(body:dict,pair=Depends(guest),conn=Depends(get_db)):
    link,ctx=pair
    family,_,kind=link['target'].partition(':')
    if not ctx['editable'] or family=='tally':raise HTTPException(403)
    module,model={'cert':(cert,cert.SaveInput),'containers':(containers,containers.SaveInput),
                  'draft':(draft,draft.Save),'mci':(mci,mci.SurveySave),'logra':(logra,logra.Save)}[family]
    try:data=model.model_validate(body)
    except ValidationError:raise HTTPException(422,'Revise los datos del informe.')
    if getattr(data,'submit',False) or (family=='mci' and data.kind!=kind):raise HTTPException(403)
    # The editor commits the audit event in the same transaction as its changes.
    fields=[]
    if family=='draft':
        fields=[str(e.get('sheet'))+'!'+str(e.get('address')) for e in data.edits]
    elif family in ('cert','containers'):
        before=detail(pair,conn)['data']
        fields=[key for key,value in data.fields.items() if before.get(key)!=value]
    elif family=='mci':
        before=detail(pair,conn)['data']['content']
        fields=[key for key,value in data.content.model_dump(mode='json').items() if before.get(key)!=value]
    elif family=='logra':
        fields=[a.item_key for a in data.answers]
    event(conn,link,'Guardado'+(' · '+', '.join(fields)[:1500] if fields else ''))
    rid=link['rid']
    if family=='cert':return cert.update(kind,rid,data,ctx,conn)
    if family=='draft':return draft.save(rid,data,ctx,conn)
    return module.update(rid,data,ctx,conn)


@router.get('/guest/sheets/{hold}')
def sheet(hold:int,pair=Depends(guest),conn=Depends(get_db)):
    link,ctx=pair
    if link['target']!='tally':raise HTTPException(403)
    return tally.get_sheet(link['rid'],hold,ctx,conn)


@router.post('/guest/calculate')
def calculate(body:dict,pair=Depends(guest),conn=Depends(get_db)):
    link,ctx=pair
    try:
        if link['target']=='cert:bunker':
            return cert.bunker_calculate(cert.SaveInput.model_validate(body),ctx)
        if link['target']=='draft':
            return draft.calculate(link['rid'],draft.Save.model_validate(body),ctx,conn)
    except ValidationError:raise HTTPException(422,'Datos inválidos.')
    raise HTTPException(403)


@router.put('/guest/sheets/{hold}')
def write_sheet(hold:int,body:tally.SheetInput,pair=Depends(guest),conn=Depends(get_db)):
    link,ctx=pair
    if link['target']!='tally' or not ctx['editable']:raise HTTPException(403)
    event(conn,link,f'Guardado · bodega {hold}')
    return tally.save_sheet(link['rid'],hold,body,ctx,conn)
