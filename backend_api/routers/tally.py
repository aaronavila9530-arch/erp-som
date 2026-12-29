"""Project-specific tally sheets. Each hold has its own optimistic revision."""
from datetime import date as Date, time as Time
from io import BytesIO
from pathlib import Path
import re
from uuid import UUID
from datetime import datetime
from zoneinfo import ZoneInfo
from urllib.parse import quote

from fastapi import APIRouter, Depends, File, Form, Header, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel, ConfigDict, Field, field_validator
from psycopg2.extras import Json, RealDictCursor
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Font, PatternFill

from database import get_db
from security.auth import get_current_user
from routers.mobile_auth import _has_visual_permission
from services.tenanting import company_code
from services.tally_import import driver_records

router = APIRouter(tags=["Tally Control"])
ASSETS = Path(__file__).resolve().parents[1] / "assets" / "tally"
FIELDS = ["hold", "date", "entry", "exit", "spc", "company", "ticket", "guide", "seal", "plate", "driver", "stowage", "notes"]
HEADERS = ["Bodega", "Fecha", "Entrada", "Salida", "SPC", "Empresa", "Ficha", "Guia Surco", "Guia Sello", "Placa", "Chofer", "Consecutivo Estiba", "Observacion"]


def context(x_company_code: str = Header(default="MSL-CR"), user=Depends(get_current_user)):
    if not _has_visual_permission(user["usuario"], user["rol"], "informes", "view"):
        raise HTTPException(403, "Sin permiso para Informes")
    editable = any(_has_visual_permission(user["usuario"], user["rol"], "informes", a) for a in ("edit", "create"))
    return {"company": company_code(header_value=x_company_code), "user": user["usuario"], "editable": editable,
            "shift_admin": str(user["rol"]).lower() in ("master","admin")}


def writer(ctx=Depends(context)):
    if not ctx["editable"]:
        raise HTTPException(403, "Sin permiso para editar Informes")
    return ctx


def schema(conn):
    with conn.cursor() as cur:
        cur.execute("""CREATE TABLE IF NOT EXISTS tally_projects (
            id BIGSERIAL PRIMARY KEY, company_code TEXT NOT NULL, name TEXT NOT NULL,
            service_id BIGINT, holds JSONB NOT NULL, revision INTEGER NOT NULL DEFAULT 0,
            created_by TEXT NOT NULL, created_at TIMESTAMPTZ NOT NULL DEFAULT NOW())""")
        cur.execute("""CREATE TABLE IF NOT EXISTS tally_sheets (
            project_id BIGINT NOT NULL REFERENCES tally_projects(id), hold INTEGER NOT NULL,
            rows JSONB NOT NULL DEFAULT '[]', revision INTEGER NOT NULL DEFAULT 0,
            updated_by TEXT, updated_at TIMESTAMPTZ, PRIMARY KEY(project_id,hold))""")
        cur.execute("""CREATE TABLE IF NOT EXISTS tally_drivers (
            company_code TEXT NOT NULL, plate TEXT NOT NULL, driver TEXT NOT NULL,
            PRIMARY KEY(company_code,plate))""")
        cur.execute("""CREATE TABLE IF NOT EXISTS tally_companies (
            company_code TEXT NOT NULL, name TEXT NOT NULL, PRIMARY KEY(company_code,name))""")
        cur.execute("""CREATE TABLE IF NOT EXISTS tally_project_drivers (
            project_id BIGINT NOT NULL REFERENCES tally_projects(id), plate TEXT NOT NULL,
            driver TEXT NOT NULL, PRIMARY KEY(project_id,plate))""")
        cur.execute("ALTER TABLE tally_projects ADD COLUMN IF NOT EXISTS driver_scope_ready BOOLEAN NOT NULL DEFAULT FALSE")
        cur.execute("""INSERT INTO tally_project_drivers(project_id,plate,driver)
            SELECT p.id,d.plate,d.driver FROM tally_projects p JOIN tally_drivers d ON d.company_code=p.company_code
            WHERE NOT p.driver_scope_ready ON CONFLICT DO NOTHING""")
        cur.execute("UPDATE tally_projects SET driver_scope_ready=TRUE WHERE NOT driver_scope_ready")
        cur.execute("""CREATE TABLE IF NOT EXISTS tally_project_driver_options (
            project_id BIGINT NOT NULL REFERENCES tally_projects(id), plate TEXT NOT NULL,
            driver_key TEXT NOT NULL, driver TEXT NOT NULL,
            PRIMARY KEY(project_id,plate,driver_key))""")
        cur.execute("""CREATE TABLE IF NOT EXISTS tally_audit (
            id BIGSERIAL PRIMARY KEY, project_id BIGINT NOT NULL REFERENCES tally_projects(id),
            hold INTEGER, action TEXT NOT NULL, revision INTEGER, performed_by TEXT NOT NULL,
            detail JSONB NOT NULL, created_at TIMESTAMPTZ NOT NULL DEFAULT NOW())""")
    conn.commit()


def project(cur, pid, ctx, lock=False):
    cur.execute("SELECT * FROM tally_projects WHERE id=%s AND company_code=%s" + (" FOR UPDATE" if lock else ""), (pid, ctx["company"]))
    row = cur.fetchone()
    if not row:
        raise HTTPException(404, "Proyecto no encontrado")
    return row


def audit(cur, pid, ctx, action, detail, hold=None, revision=None):
    cur.execute("INSERT INTO tally_audit(project_id,hold,action,revision,performed_by,detail) VALUES(%s,%s,%s,%s,%s,%s)",
                (pid, hold, action, revision, ctx["user"], Json(detail)))


class ProjectInput(BaseModel):
    name: str = Field(min_length=1, max_length=150)
    service_id: int | None = None
    holds: list[int] = Field(min_length=1, max_length=50)
    revision: int = Field(default=0, ge=0)

    @field_validator("name")
    @classmethod
    def clean_name(cls, v):
        if not v.strip():
            raise ValueError("Nombre requerido")
        return v.strip()

    @field_validator("holds")
    @classmethod
    def valid_holds(cls, v):
        if any(n < 1 or n > 999 for n in v) or len(set(v)) != len(v):
            raise ValueError("Bodegas unicas entre 1 y 999")
        return v


class TallyRow(BaseModel):
    model_config = ConfigDict(extra="forbid", str_max_length=1000)
    id: UUID
    number: str = ""
    date: Date | None = None
    entry: Time | None = None
    exit: Time | None = None
    spc: str = ""
    company: str = ""
    ticket: str = ""
    guide: str = ""
    seal: str = ""
    plate: str = ""
    driver: str | None = Field(default=None, max_length=150)
    stowage: str = ""
    notes: str = ""

    @field_validator("date", "entry", "exit", mode="before")
    @classmethod
    def empty_temporal(cls, v):
        return None if v == "" else v

    @field_validator("seal")
    @classmethod
    def valid_seal(cls, v):
        normalized = v.strip().lower()
        if normalized not in ("", "si", "sí", "no"):
            raise ValueError("Guia Sello debe ser Si o No")
        return "Si" if normalized in ("si", "sí") else ("No" if normalized else "")


class SheetInput(BaseModel):
    revision: int = Field(ge=0)
    rows: list[TallyRow] = Field(max_length=5000)

    @field_validator("rows")
    @classmethod
    def unique_rows(cls, rows):
        if len({r.id for r in rows}) != len(rows):
            raise ValueError("Identificadores de filas repetidos")
        return rows


class DriverInput(BaseModel):
    plate: str = Field(min_length=1, max_length=30)
    driver: str = Field(min_length=1, max_length=150)


class CompanyInput(BaseModel):
    name: str = Field(min_length=1, max_length=100)


def refresh_project_driver_rows(cur, pid, records, ctx):
    choices = project_driver_choices(cur, pid)
    cur.execute("SELECT hold,rows,revision FROM tally_sheets WHERE project_id=%s FOR UPDATE", (pid,))
    for sheet in cur.fetchall():
        changed = False
        for row in sheet['rows']:
            key = plate_key(row.get('plate'))
            options = choices.get(key, [])
            if key in records and not row.get('driver') and len(options) == 1:
                row['driver'] = options[0]
                changed = True
        if changed:
            cur.execute("UPDATE tally_sheets SET rows=%s,revision=revision+1,updated_by=%s,updated_at=NOW() WHERE project_id=%s AND hold=%s",
                        (Json(sheet['rows']), ctx['user'], pid, sheet['hold']))
            audit(cur, pid, ctx, 'SHEET_DRIVERS_UPDATED', {'rows': sheet['rows']}, sheet['hold'], sheet['revision']+1)


def plate_key(value):
    return re.sub(r"[\s-]+", "", str(value or "")).upper()


def project_driver_choices(cur, pid):
    cur.execute("""WITH target AS (SELECT %s::bigint AS id)
        SELECT plate,driver FROM tally_project_drivers WHERE project_id=(SELECT id FROM target)
        UNION SELECT plate,driver FROM tally_project_driver_options WHERE project_id=(SELECT id FROM target)
        ORDER BY plate,driver""", (pid,))
    choices = {}
    from services.tally_import import header
    for row in cur.fetchall():
        options = choices.setdefault(row['plate'], [])
        if not any(header(d) == header(row['driver']) for d in options):
            options.append(row['driver'])
    return choices


def register_driver(cur, pid, plate, driver):
    from services.tally_import import header
    driver = ' '.join(driver.split())
    # Keep the legacy default intact; additional drivers are separate associations.
    cur.execute("INSERT INTO tally_project_drivers VALUES(%s,%s,%s) ON CONFLICT(project_id,plate) DO NOTHING", (pid, plate, driver))
    cur.execute("""INSERT INTO tally_project_driver_options(project_id,plate,driver_key,driver)
        VALUES(%s,%s,%s,%s) ON CONFLICT DO NOTHING""", (pid, plate, header(driver), driver))


def resolve_driver(plate, selected, choices, previous=None):
    options = choices.get(plate, [])
    previous = previous or {}
    historical = previous.get('driver', '') if plate_key(previous.get('plate')) == plate else ''
    if selected is None:
        return historical or (options[0] if len(options) == 1 else '')
    if selected:
        if selected in options or selected == historical:
            return selected
        raise HTTPException(422, 'Chofer no registrado para la placa: ' + plate)
    return options[0] if len(options) == 1 else ''


@router.get("/som/tally-assets/{name}", include_in_schema=False)
def asset(name: str):
    if name not in {"tally.js", "tally.css", "access.js", "tabulator.min.js", "tabulator.min.css", "papaparse.min.js"}:
        raise HTTPException(404)
    return FileResponse(ASSETS / name, headers={"Cache-Control": "no-store" if name in {"tally.js", "tally.css"} else "public,max-age=86400"})


@router.get("/tally/bootstrap")
def bootstrap(q: str = Query(default="", max_length=100), ctx=Depends(context), conn=Depends(get_db)):
    schema(conn)
    with conn.cursor(cursor_factory=RealDictCursor) as cur:
        cur.execute("SELECT id,name,service_id,holds,revision FROM tally_projects WHERE company_code=%s ORDER BY id DESC", (ctx["company"],))
        projects = cur.fetchall()
        cur.execute("SELECT plate,driver FROM tally_drivers WHERE company_code=%s ORDER BY plate", (ctx["company"],))
        drivers = cur.fetchall()
        cur.execute("SELECT name FROM tally_companies WHERE company_code=%s ORDER BY name", (ctx["company"],))
        companies = [r["name"] for r in cur.fetchall()]
        cur.execute("""SELECT consec,buque_contenedor,cliente FROM servicios WHERE company_code=%s
            AND (buque_contenedor ILIKE %s OR consec::text ILIKE %s) ORDER BY consec DESC LIMIT 100""",
                    (ctx["company"], "%" + q + "%", "%" + q + "%"))
        services = cur.fetchall()
    return dict(projects=projects, drivers=drivers, companies=companies, services=services, editable=ctx["editable"],
                shift_admin=ctx.get("shift_admin",False), company=ctx["company"])


def validate_service(cur, sid, ctx):
    if sid is not None:
        cur.execute("SELECT consec FROM servicios WHERE consec=%s AND company_code=%s", (sid, ctx["company"]))
        if not cur.fetchone():
            raise HTTPException(422, "Servicio no pertenece a esta empresa")


@router.post("/tally/projects")
def create_project(body: ProjectInput, ctx=Depends(writer), conn=Depends(get_db)):
    schema(conn)
    with conn.cursor(cursor_factory=RealDictCursor) as cur:
        validate_service(cur, body.service_id, ctx)
        cur.execute("""INSERT INTO tally_projects(company_code,name,service_id,holds,created_by,driver_scope_ready)
            VALUES(%s,%s,%s,%s,%s,TRUE) RETURNING *""", (ctx["company"], body.name, body.service_id, Json(body.holds), ctx["user"]))
        row = cur.fetchone()
        audit(cur, row["id"], ctx, "PROJECT_CREATED", body.model_dump())
    conn.commit()
    return row


@router.put("/tally/projects/{pid}")
def update_project(pid: int, body: ProjectInput, ctx=Depends(writer), conn=Depends(get_db)):
    schema(conn)
    with conn.cursor(cursor_factory=RealDictCursor) as cur:
        old = project(cur, pid, ctx, True)
        if old["revision"] != body.revision:
            raise HTTPException(409, "El proyecto cambio. Recargue antes de editar.")
        removed = list(set(old["holds"]) - set(body.holds))
        if removed:
            cur.execute("SELECT hold FROM tally_sheets WHERE project_id=%s AND hold=ANY(%s) AND jsonb_array_length(rows)>0", (pid, removed))
            if cur.fetchone():
                raise HTTPException(409, "No se puede quitar una bodega con registros")
        validate_service(cur, body.service_id, ctx)
        cur.execute("UPDATE tally_projects SET name=%s,service_id=%s,holds=%s,revision=revision+1 WHERE id=%s RETURNING *", (body.name, body.service_id, Json(body.holds), pid))
        row = cur.fetchone()
        audit(cur, pid, ctx, "PROJECT_UPDATED", body.model_dump())
    conn.commit()
    return row


@router.get("/tally/projects/{pid}/sheets/{hold}")
def get_sheet(pid: int, hold: int, ctx=Depends(context), conn=Depends(get_db)):
    if not ctx.get('existing_project_only'):schema(conn)
    with conn.cursor(cursor_factory=RealDictCursor) as cur:
        p = project(cur, pid, ctx)
        if hold not in p["holds"]:
            raise HTTPException(404, "Bodega no configurada")
        cur.execute("SELECT * FROM tally_sheets WHERE project_id=%s AND hold=%s", (pid, hold))
        result = cur.fetchone() or dict(rows=[], revision=0, hold=hold)
        result['drivers'] = [{'plate': plate, 'driver': driver}
                             for plate, drivers in project_driver_choices(cur, pid).items() for driver in drivers]
        return result


@router.put("/tally/projects/{pid}/sheets/{hold}")
def save_sheet(pid: int, hold: int, body: SheetInput, ctx=Depends(writer), conn=Depends(get_db)):
    if not ctx.get('existing_project_only'):schema(conn)
    with conn.cursor(cursor_factory=RealDictCursor) as cur:
        p = project(cur, pid, ctx, True)
        if hold not in p["holds"]:
            raise HTTPException(404, "Bodega no configurada")
        cur.execute("INSERT INTO tally_sheets(project_id,hold) VALUES(%s,%s) ON CONFLICT DO NOTHING", (pid, hold))
        cur.execute("SELECT revision,rows FROM tally_sheets WHERE project_id=%s AND hold=%s FOR UPDATE", (pid, hold))
        stored = cur.fetchone()
        if stored["revision"] != body.revision:
            raise HTTPException(409, "Otra persona modifico esta bodega. Sus cambios no se sobrescribieron. Exporte su borrador y recargue.")
        previous = {r['id']: r for r in stored.get('rows', [])}
        drivers = project_driver_choices(cur, pid)
        cur.execute("SELECT name FROM tally_companies WHERE company_code=%s", (ctx["company"],))
        companies = {r["name"] for r in cur.fetchall()}
        rows = []
        for item in body.rows:
            row = item.model_dump(mode="json")
            row["plate"] = plate_key(row["plate"])
            if row["company"] and row["company"] not in companies:
                raise HTTPException(422, "Empresa no registrada en catalogo: " + row["company"])
            row["driver"] = resolve_driver(row['plate'], row['driver'], drivers, previous.get(row['id']))
            rows.append(row)
        revision = body.revision + 1
        cur.execute("UPDATE tally_sheets SET rows=%s,revision=%s,updated_by=%s,updated_at=NOW() WHERE project_id=%s AND hold=%s", (Json(rows), revision, ctx["user"], pid, hold))
        audit(cur, pid, ctx, "SHEET_SAVED", {"rows": rows}, hold, revision)
    conn.commit()
    return {"revision": revision, "count": len(rows)}


@router.put("/tally/projects/{pid}/drivers")
def put_driver(pid: int, body: DriverInput, ctx=Depends(writer), conn=Depends(get_db)):
    schema(conn)
    key = plate_key(body.plate)
    if not key or not body.driver.strip():
        raise HTTPException(422, "Placa y chofer requeridos")
    with conn.cursor(cursor_factory=RealDictCursor) as cur:
        project(cur, pid, ctx, True)
        register_driver(cur, pid, key, body.driver)
        refresh_project_driver_rows(cur, pid, {key: body.driver.strip()}, ctx)
        audit(cur, pid, ctx, 'DRIVER_UPDATED', {'plate': key, 'driver': body.driver.strip()})
    conn.commit()
    return {"plate": key, "driver": body.driver.strip()}


@router.post("/tally/companies")
def put_company(body: CompanyInput, ctx=Depends(writer), conn=Depends(get_db)):
    schema(conn)
    if not body.name.strip():
        raise HTTPException(422, "Empresa requerida")
    with conn.cursor() as cur:
        cur.execute("INSERT INTO tally_companies VALUES(%s,%s) ON CONFLICT DO NOTHING", (ctx["company"], body.name.strip()))
    conn.commit()
    return {"name": body.name.strip()}


@router.post("/tally/projects/{pid}/catalog/import")
def import_catalog(pid: int, file: UploadFile = File(...), sheet_name: str | None = Query(default=None, max_length=100), ctx=Depends(writer), conn=Depends(get_db)):
    content = file.file.read(5 * 1024 * 1024 + 1)
    if len(content) > 5 * 1024 * 1024:
        raise HTTPException(413, "Archivo mayor a 5 MB")
    try:
        records = driver_records(content, sheet_name, multiple=True)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    except Exception as exc:
        raise HTTPException(422, "Excel invalido. Use .xls o .xlsx con columnas Placa y Choferes.") from exc
    schema(conn)
    with conn.cursor(cursor_factory=RealDictCursor) as cur:
        project(cur, pid, ctx, True)
        for plate, driver in records:
            register_driver(cur, pid, plate, driver)
        refresh_project_driver_rows(cur, pid, {p for p, _ in records}, ctx)
        audit(cur, pid, ctx, 'DRIVERS_IMPORTED', {'count': len(records), 'filename': file.filename})
    conn.commit()
    return {"processed": len(records), "project_id": pid}


@router.get("/tally/projects/{pid}/history")
def history(pid: int, ctx=Depends(context), conn=Depends(get_db)):
    schema(conn)
    with conn.cursor(cursor_factory=RealDictCursor) as cur:
        project(cur, pid, ctx)
        cur.execute("SELECT hold,action,revision,performed_by,created_at FROM tally_audit WHERE project_id=%s ORDER BY id DESC LIMIT 50", (pid,))
        return cur.fetchall()


def export_workbook(p, sheets):
    wb = Workbook()
    wb.remove(wb.active)
    for hold in p["holds"]:
        ws = wb.create_sheet(f"Bodega {hold}")
        ws.append(HEADERS)
        for data in sheets.get(hold, []):
            values = [hold if field == "hold" else data.get(field) for field in FIELDS]
            ws.append(values)
            for index, field in enumerate(FIELDS, 1):
                cell = ws.cell(ws.max_row, index)
                value = data.get(field)
                if field == "date" and value:
                    cell.value = Date.fromisoformat(value)
                    cell.number_format = "dd/mm/yyyy"
                elif field in ("entry", "exit") and value:
                    cell.value = Time.fromisoformat(value)
                    cell.number_format = "hh:mm"
                elif isinstance(cell.value, str):
                    cell.data_type = "s"  # Never execute user-entered Excel formulas.
        ws.freeze_panes = "C2"
        ws.auto_filter.ref = ws.dimensions
        for cell in ws[1]:
            cell.font = Font(bold=True, color="FFFFFF")
            cell.fill = PatternFill("solid", fgColor="165B72")
            ws.column_dimensions[cell.column_letter].width = 20 if cell.column < 11 else 32
    out = BytesIO()
    wb.save(out)
    out.seek(0)
    return out


def _surco_operations(cur, company, pid=None):
    # The first eligible project is MV SOMERSET, Tally 5 / service 553.
    cur.execute("""SELECT p.id,p.name,p.service_id,s.cliente
        FROM tally_projects p JOIN servicios s
          ON s.company_code=p.company_code AND p.service_id=s.consec
        WHERE p.company_code=%s AND p.id>=5 AND p.service_id>=553
          AND (%s::bigint IS NULL OR p.id=%s)
          AND upper(trim(s.cliente)) IN ('EL SURCO','AGROPECUARIA EL SURCO')
          AND EXISTS (SELECT 1 FROM tally_sheets h
             CROSS JOIN LATERAL jsonb_array_elements(h.rows) AS line(item)
             WHERE h.project_id=p.id AND EXISTS (
                 SELECT 1 FROM jsonb_each_text(line.item) AS f(k,v)
                 WHERE f.k IN ('plate','entry','exit','ticket','guide','driver','stowage','spc','seal')
                   AND trim(f.v)<>''))
        ORDER BY p.id DESC""",(company,pid,pid))
    return cur.fetchall()


@router.get("/reports/shifts/operations")
def shift_operations(ctx=Depends(context), conn=Depends(get_db)):
    if not ctx.get("shift_admin"):
        raise HTTPException(403,"Solo administración")
    with conn.cursor(cursor_factory=RealDictCursor) as cur:
        return _surco_operations(cur,ctx["company"])


@router.get("/reports/shifts/people")
def shift_people(ctx=Depends(context), conn=Depends(get_db)):
    if not ctx.get("shift_admin"):
        raise HTTPException(403,"Solo administración")
    with conn.cursor() as cur:
        cur.execute("""SELECT DISTINCT trim(concat_ws(' ',nombre,apellidos)) FROM empleados
                       WHERE company_code=%s AND coalesce(activo,true) ORDER BY 1""",(ctx["company"],))
        return [row[0] for row in cur.fetchall() if row[0]]


@router.post("/reports/shifts/{pid}")
def shifts(pid: int, first: Date = Form(...), last: Date = Form(...),
           internal: str = Form("",max_length=4000), files: list[UploadFile] = File(default=[]),
           preview: bool = Form(False), rows: str = Form("",max_length=1000000),
           company: str = Form(...), service: str = Form(""),
           ctx=Depends(context), conn=Depends(get_db)):
    from services.tally_shifts import build
    if not ctx.get("shift_admin") or company != ctx["company"]:
        raise HTTPException(403,"Solo administración de la empresa activa")
    with conn.cursor(cursor_factory=RealDictCursor) as cur:
        matches=_surco_operations(cur,company,pid)
        if not matches:
            raise HTTPException(404,"Tally de El Surco no disponible")
        p=matches[0]
        if service != str(p.get("service_id") or ""):
            raise HTTPException(409,"Cambió el servicio. Recargue el proyecto.")
    if len(files)>12:
        raise HTTPException(422,"Máximo 12 archivos")
    data=[]
    remaining=10_000_000
    for file in files:
        name=file.filename or ""
        if not name.lower().endswith((".txt",".xlsx")):
            raise HTTPException(422,"Use TXT o XLSX")
        raw=file.file.read(remaining+1)
        remaining-=len(raw)
        if remaining<0:
            raise HTTPException(413,"Máximo 10 MB en total")
        data.append((name,raw))
    try:
        source=f"Tally {pid} / " if pid else ""
        from pydantic import TypeAdapter, ValidationError
        try:
            edited=TypeAdapter(list[tuple[str,str,str,str,str,str]]).validate_json(rows) if rows else None
        except ValidationError:
            raise ValueError("Revise los datos de la tabla")
        result=build(f"{company} / {p['name']} / {source}Servicio {service}",data,first,last,internal,
                     preview=preview,edited=edited)
        if preview:
            return result
    except ValueError as exc:
        raise HTTPException(422,str(exc)) from exc
    except Exception as exc:
        raise HTTPException(422,"Revise el formato de la planilla y los chats UTF-8") from exc
    return StreamingResponse(result, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                             headers={"Cache-Control":"no-store","Content-Disposition":f"attachment; filename=Turnos-{pid}.xlsx"})


@router.get("/tally/projects/{pid}/excel")
def excel(pid: int, ctx=Depends(context), conn=Depends(get_db)):
    schema(conn)
    with conn.cursor(cursor_factory=RealDictCursor) as cur:
        p = project(cur, pid, ctx)
        cur.execute("SELECT hold,rows FROM tally_sheets WHERE project_id=%s", (pid,))
        sheets = {r["hold"]: r["rows"] for r in cur.fetchall()}
        vessel = p['name']
        if p.get('service_id'):
            cur.execute('SELECT buque_contenedor FROM servicios WHERE consec=%s AND company_code=%s', (p['service_id'],ctx['company']))
            service = cur.fetchone()
            if service and service.get('buque_contenedor'):vessel = service['buque_contenedor']
    return StreamingResponse(export_workbook(p, sheets), media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                             headers={"Content-Disposition": "attachment; filename*=UTF-8''" + quote(export_filename(vessel))})


def export_filename(vessel, now=None):
    now = now or datetime.now(ZoneInfo('America/Costa_Rica'))
    if now.tzinfo is not None:now = now.astimezone(ZoneInfo('America/Costa_Rica'))
    name = re.sub(r'[\\/:*?"<>|\x00-\x1f]', ' ', str(vessel)).strip()
    name = ' '.join(name.split())[:150] or 'Proyecto'
    return f'Tally Control {name} {now:%d %m} {"PM" if now.hour >= 12 else "AM"}.xlsx'
