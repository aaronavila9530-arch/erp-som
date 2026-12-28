"""Web report pickers: explicit operation matching and existing-report exclusion."""
import re
import unicodedata
from fastapi import HTTPException
from services.certificate_web_fields import TYPES
from services.vessel_web_fields import VESSEL_TYPES
from services.grain_web_fields import SPEC as GRAIN
from services.bunker_web_fields import SPEC as BUNKER

PATTERNS = {
    'draft': r'\bdra(?:ft|ught|f)(?:s)?\b',
    'bunker': r'bunk|bunquer|\bbqs\b|\b(?:on|off)[ /-]*hire',
    'logistics': r'logistic|truck|camion|(?:loading|discharg|descarga|carga).*supervis|supervis.*(?:descarga|carga)',
    'port_captancy': r'port\s*capt|supercargo',
    'crane': r'crane|grua',
    'condition': r'vessel.*condition|condition.*vessel|hire.*condition|condition.*value|\bc&v\b',
    'cargo': r'cargo.*(?:condi|damage|inspection|contamin)|(?:damage|wet).*cargo|outturn|outrun|\bpre[\s_-]*discharg(?:e|ing)\b|\bcargo\s+discharg(?:e|ing)\s+supervision\b',
    'vessel': r'\bp\s*&\s*i\b|vessel.*survey|weather|wheather|mooring|morring|damage investigation',
    'container': r'container|contenedor|reefer|iso tank',
    'grain': r'sampl|muest',
    'sampling': r'sampl|muest',
    'weight': r'weight|peso|\bdraft\b',
    'holds': r'hold|bodega|hatch',
    'sealing': r'seal|sello|marchamo',
    'lashing': r'lash|trinca|flat.?rack|\bfrs\b',
}
GENERIC = {'vessel','condition','cargo','container','logistics','port_captancy','crane'}


def normalized(value):
    return ''.join(c for c in unicodedata.normalize('NFKD', str(value or '').lower())
                   if not unicodedata.combining(c))


def matches(service, kind):
    kind = 'cargo' if kind == 'cargo_condition' else kind
    if kind not in PATTERNS:
        raise HTTPException(422, 'Tipo de informe no valido')
    if kind in ('draft','bunker','logistics','port_captancy','crane') and service.get('tipo') and normalized(service['tipo']) != 'buque':
        return False
    text = normalized(service.get('operacion'))
    # Detail can contain a second contracted inspection, but vessel/client names
    # never classify a service. Cargo descriptions alone are not inferred.
    detail = normalized(service.get('detalle'))
    if kind == 'container' and normalized(service.get('tipo')) == 'contenedor':
        return not re.search(PATTERNS['draft']+'|'+PATTERNS['bunker']+'|'+PATTERNS['crane']+'|'+PATTERNS['port_captancy'], text)
    return bool(re.search(PATTERNS[kind], text+' '+detail))


def storage(kind, company):
    generic_kind = 'cargo' if kind == 'cargo_condition' else kind
    if company == 'MCI-CR' and generic_kind in GENERIC:
        return 'mci_generic_surveys', 'report_number', generic_kind
    if kind == 'draft':
        return 'draft_web_reports', 'report_number', None
    if kind == 'container':
        return 'container_reports', 'linked_report_number', None
    specs = {**TYPES, **VESSEL_TYPES, 'grain': GRAIN, 'bunker': BUNKER}
    if kind not in specs:
        raise HTTPException(422, 'Tipo de informe no valido')
    return specs[kind]['table'], specs[kind]['number'], None


def bunker_types(service):
    text=normalized(service.get('operacion'))+' '+normalized(service.get('detalle'))
    types=set()
    if re.search(r'on[ /-]*hire|off/on',text): types.add('ON_HIRE')
    if re.search(r'off[ /-]*hire|off/on',text): types.add('OFF_HIRE')
    if re.search(r'spot|detect',text): types.add('SPOT')
    return types or {'ON_HIRE','OFF_HIRE','SPOT'}


def bunker_filter(certificate):
    if certificate not in ('ON_HIRE','OFF_HIRE','SPOT'):
        raise HTTPException(422,'Tipo de Bunker no valido')
    return " AND REPLACE(REGEXP_REPLACE(UPPER(TRIM(REPLACE(COALESCE(r.certificate,''),'_',' '))),' CERTIFICATE$',''),' ','_')=%s"


def vessel_alias(q):
    # Keep literal matches too: the alternate spelling only searches vessel names.
    return re.sub(r'(?i)\bfav(?:olus|ulous)?\b',
                  lambda m: 'fab' if len(m[0]) == 3 else 'fabulous', q.strip())


def available(cur, company, kind, q='', offset=0, certificate='ON_HIRE', *, importing=False):
    table, number, generic_kind = storage(kind, company)
    extra = ' AND r.company_code=%s' if table in ('mci_generic_surveys','draft_web_reports') else ''
    params = [company]
    if extra: params.append(company)
    if generic_kind:
        extra += ' AND r.kind=%s'
        params.append(generic_kind)
    if kind=='bunker':
        extra += bunker_filter(certificate)
        params.append(certificate)
    numbered = """NULLIF(TRIM(s.num_informe),'') IS NOT NULL
        AND (SELECT COUNT(*) FROM servicios other WHERE other.num_informe=s.num_informe)=1"""
    if kind=='draft' and not importing:
        numbered += " AND NOT EXISTS (SELECT 1 FROM general_draft_survey g WHERE g.draft_report_number=s.num_informe)"
    if company=='MCI-CR' and generic_kind=='cargo':
        numbered = f"""(({numbered}) OR (s.estado='Confirmado' AND s.tipo='Buque'
            AND NULLIF(TRIM(s.num_informe),'') IS NULL))"""
    params.append('%'+q+'%')
    alias_sql=''
    if company=='MCI-CR' and generic_kind=='cargo' and vessel_alias(q)!=q.strip():
        alias_sql=' OR s.buque_contenedor ILIKE %s'
        params.append('%'+vessel_alias(q)+'%')
    cur.execute(f'''SELECT s.consec,s.num_informe,s.cliente,s.buque_contenedor,s.tipo,
        s.operacion,s.detalle,s.continente,s.pais,s.puerto,s.contacto,s.fecha_inicio,s.hora_inicio,s.estado
        FROM servicios s WHERE COALESCE(NULLIF(TRIM(s.company_code),''),'MSL-CR')=%s
        AND {numbered}
        AND NOT EXISTS(SELECT 1 FROM {table} r WHERE r.{number}=s.num_informe {extra})
        AND (CONCAT_WS(' ',s.num_informe,s.cliente,s.buque_contenedor,s.operacion,s.puerto) ILIKE %s{alias_sql})
        ORDER BY s.fecha_inicio DESC NULLS LAST,s.consec DESC''', params)
    rows = [dict(r) for r in cur.fetchall() if matches(r, kind)
            and (kind!='bunker' or certificate in bunker_types(r))]
    return dict(data=rows[offset:offset+50], more=len(rows)>offset+50, total=len(rows))


def require_new(cur, company, kind, report_number, certificate='ON_HIRE'):
    table, number, generic_kind = storage(kind, company)
    cur.execute('SELECT pg_advisory_xact_lock(hashtext(%s))',
                ('report_selection:'+company+':'+kind+':'+str(report_number),))
    cur.execute("""SELECT operacion,detalle,tipo FROM servicios WHERE num_informe=%s
        AND COALESCE(NULLIF(TRIM(company_code),''),'MSL-CR')=%s""", (report_number,company))
    services = cur.fetchall()
    if len(services)!=1 or not matches(services[0],kind):
        raise HTTPException(422,'El servicio no corresponde a este tipo de informe. Revise su operacion en Servicios.')
    if kind=='bunker' and certificate not in bunker_types(services[0]):
        raise HTTPException(422,'El tipo de Bunker no corresponde a la operacion contratada.')
    where = f'{number}=%s'
    params = [report_number]
    if table in ('mci_generic_surveys','draft_web_reports'):
        where += ' AND company_code=%s'
        params.append(company)
    if generic_kind:
        where += ' AND kind=%s'
        params.append(generic_kind)
    if kind=='bunker':
        where += bunker_filter(certificate)
        params.append(certificate)
    cur.execute(f'SELECT id FROM {table} r WHERE {where} LIMIT 1',params)
    if cur.fetchone():
        raise HTTPException(409,'Ya existe este informe. Abralo en Editar / revisar.')
