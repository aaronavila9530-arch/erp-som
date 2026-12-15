"""Short-lived recovery copies, never executable business commands."""
import hashlib
import logging
import secrets
from uuid import UUID

from fastapi import APIRouter, Cookie, Depends, Header, HTTPException, Response
from pydantic import BaseModel, Field

import database

router = APIRouter(prefix="/som/recovery")


def digest(token):
    return hashlib.sha256(token.encode()).hexdigest()


def issue(response, user, modules):
    # Failure here must not break sign-in.
    conn = None
    try:
        token = secrets.token_urlsafe(32)
        conn = database.get_conn()
        with conn, conn.cursor() as c:
            c.execute("SET LOCAL lock_timeout = '1s'")
            c.execute("""CREATE TABLE IF NOT EXISTS som_recovery_sessions (
                key_hash text PRIMARY KEY, owner_name text NOT NULL, modules text[] NOT NULL,
                expires timestamptz NOT NULL DEFAULT now()+interval '24 hours')""")
            c.execute("""CREATE TABLE IF NOT EXISTS som_recovery_forms (
                owner_name text NOT NULL, company text NOT NULL, module text NOT NULL,
                draft_id uuid NOT NULL, seq bigint NOT NULL, payload text NOT NULL,
                updated timestamptz NOT NULL DEFAULT now(),
                PRIMARY KEY(owner_name,company,module,draft_id))""")
            c.execute("DELETE FROM som_recovery_sessions WHERE expires < now()")
            c.execute("DELETE FROM som_recovery_forms WHERE updated < now()-interval '7 days'")
            c.execute("INSERT INTO som_recovery_sessions(key_hash,owner_name,modules) VALUES (%s,%s,%s)",
                      (digest(token),user,modules))
        response.set_cookie('som_recovery',token,max_age=86400,path='/som/recovery',
                            secure=True,httponly=True,samesite='strict')
    except Exception:
        logging.exception('Recovery storage unavailable')
    finally:
        if conn is not None:
            database.release_conn(conn)


class Copy(BaseModel):
    seq: int = Field(gt=0,le=9007199254740991)
    payload: str = Field(min_length=24,max_length=300000)


@router.put('/{module}/{draft_id}')
def store(module: str, draft_id: UUID, body: Copy, som_recovery: str = Cookie(''),
          x_user: str = Header(''), x_company_code: str = Header(''), conn=Depends(database.get_db)):
    if len(som_recovery)!=43 or not x_user or x_company_code not in ('MSL-CR','MCI-CR'):
        raise HTTPException(401)
    with conn, conn.cursor() as c:
        c.execute("""SELECT modules FROM som_recovery_sessions WHERE key_hash=%s
                     AND owner_name=%s AND expires>now()""",(digest(som_recovery),x_user))
        session=c.fetchone()
        if not session:
            raise HTTPException(401)
        if module not in session[0]:
            raise HTTPException(403)
        c.execute("""INSERT INTO som_recovery_forms(owner_name,company,module,draft_id,seq,payload)
            VALUES (%s,%s,%s,%s,%s,%s)
            ON CONFLICT(owner_name,company,module,draft_id) DO UPDATE SET
            seq=excluded.seq,payload=excluded.payload,updated=now()
            WHERE som_recovery_forms.seq < excluded.seq
            RETURNING seq""",(x_user,x_company_code,module,str(draft_id),body.seq,body.payload))
        if not c.fetchone():
            c.execute("""SELECT seq,payload FROM som_recovery_forms WHERE
                owner_name=%s AND company=%s AND module=%s AND draft_id=%s""",
                (x_user,x_company_code,module,str(draft_id)))
            if tuple(c.fetchone())!=(body.seq,body.payload):
                raise HTTPException(409)
    return {'id':str(draft_id),'seq':body.seq}


@router.get('/{module}/{draft_id}')
def retrieve(module: str, draft_id: UUID, response: Response, som_recovery: str = Cookie(''),
             x_user: str = Header(''), x_company_code: str = Header(''), conn=Depends(database.get_db)):
    response.headers['Cache-Control']='no-store'
    with conn, conn.cursor() as c:
        c.execute("""SELECT f.seq,f.payload FROM som_recovery_forms f
            JOIN som_recovery_sessions s ON s.owner_name=f.owner_name
            WHERE s.key_hash=%s AND s.expires>now() AND f.module=ANY(s.modules)
            AND f.owner_name=%s AND f.company=%s AND f.module=%s AND f.draft_id=%s
            AND f.updated>now()-interval '7 days'""",
            (digest(som_recovery),x_user,x_company_code,module,str(draft_id)))
        row=c.fetchone()
        if not row:
            raise HTTPException(404)
        return {'seq':row[0],'payload':row[1]}
