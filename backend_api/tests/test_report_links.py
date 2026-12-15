import sys
from pathlib import Path
from unittest import TestCase, main
from unittest.mock import MagicMock, patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from fastapi import FastAPI
from fastapi.testclient import TestClient
from routers import report_links as links


class Links(TestCase):
    def setUp(self):
        app=FastAPI()
        app.include_router(links.router)
        self.db=MagicMock()
        self.cur=self.db.cursor.return_value.__enter__.return_value
        app.dependency_overrides[links.get_db]=lambda:self.db
        self.client=TestClient(app)
        self.link=dict(id=5,company='MSL-CR',rid=91,target='draft',editable=False)
        self.cur.fetchone.return_value=self.link
        self.client.headers.update({'X-Report-Token':'a'*43,'X-Company-Code':'MCI-CR','X-Role':'master'})

    def test_admin_requires_real_session(self):
        self.assertEqual(self.client.get('/report-links/admin/recipients?category=Empleado').status_code,401)
        self.assertEqual(self.client.get('/report-links/admin').status_code,401)

    def test_catalog(self):
        for category,table in [('Empleado','empleados'),('Proveedor','proveedor'),('Surveyor','surveyor')]:
            links.recipients(category,links.context('MCI-CR'),self.db)
            query,args=self.cur.execute.call_args.args
            self.assertIn('FROM '+table+' WHERE company_code=%s',query)
            self.assertIn('COALESCE(activo,TRUE)',query)
            self.assertEqual(args,('MCI-CR',))

    def test_invalid(self):
        self.cur.fetchone.return_value=None
        self.assertEqual(self.client.get('/report-links/guest/report').status_code,401)
        sql,params=self.cur.execute.call_args.args
        self.assertIn('revoked_at IS NULL',sql)
        self.assertIn('expires_at>clock_timestamp()',sql)
        self.assertNotIn('a'*43,params)

    def test_scope(self):
        with patch.object(links.draft,'detail',return_value={'ok':True}) as fn:
            r=self.client.get('/report-links/guest/report?rid=9&company=MCI-CR')
            self.assertEqual(r.status_code,200)
            rid,ctx,_=fn.call_args.args
            self.assertEqual((rid,ctx['company']),(91,'MSL-CR'))
            self.assertFalse(ctx['permissions']['approve'])
        self.assertEqual(self.client.get('/report-links/guest/sheets/1').status_code,403)

    def test_save(self):
        url='/report-links/guest/report'
        self.assertEqual(self.client.patch(url,json={'revision':1}).status_code,403)
        self.link['editable']=True
        self.assertEqual(self.client.patch(url,json={'revision':1,'submit':True}).status_code,403)
        self.assertEqual(self.client.patch(url,json={'revision':1,'rid':33}).status_code,422)
        with patch.object(links.draft,'save',return_value={}) as fn:
            self.assertEqual(self.client.patch(url,json={'revision':1}).status_code,200)
            self.assertEqual(fn.call_args.args[0],91)

    def test_company(self):
        self.link['target']='mci:crane'
        self.assertEqual(self.client.get('/report-links/guest/report').status_code,403)


if __name__=='__main__':main()
