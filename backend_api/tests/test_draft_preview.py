import unittest
import hashlib
from io import BytesIO
from openpyxl import Workbook,load_workbook
from unittest.mock import patch,MagicMock
from fastapi import HTTPException
from routers import draft_web as api

class PreviewTests(unittest.TestCase):
    def test_manual_decimal_and_blank_inputs(self):
        book=Workbook();book.active.title='Draft';book['Draft']['A8']=11.42
        output=BytesIO();book.save(output);raw=output.getvalue()
        for value,expected in [('13,2500',13.25),('13.2500',13.25),('',None),('0',0)]:
            with patch.object(api.calc,'input_schema',return_value={('Draft','A8'):'Port'}),patch.object(api.calc,'numeric_input',return_value=True):
                changed=api.calc.patch_inputs(raw,[dict(sheet='Draft',address='A8',value=value)])
            self.assertEqual(load_workbook(BytesIO(changed))['Draft']['A8'].value,expected)

    def setUp(self):
        self.item=dict(id=1,company_code='MCI-CR',report_number='1',revision=2,status='Draft',workbook=b'original',narrative={})
        self.ctx=dict(company='MCI-CR',user='test-user',permissions={'edit':True})
        self.conn=MagicMock()

    def test_preview_same_engine_without_writes(self):
        view={'results':{'survey_figure':123},'calculation_pending':True}
        body=api.Save(revision=2,edits=[dict(sheet='Draft',address='A8',value='12')])
        with patch.object(api,'row',return_value=self.item),patch.object(api.calc,'patch_inputs',return_value=b'patched') as inputs,patch.object(api.calc,'recalculate',return_value=b'calculated') as recalc,patch.object(api.calc,'inspect',return_value=view),patch.object(api.calc,'refresh_view',return_value=view):
            item,result=api.transient_calculation(1,body,self.ctx,self.conn)
        inputs.assert_called_once_with(b'original',body.edits)
        recalc.assert_called_once_with(b'patched',allow_incomplete=True)
        self.assertEqual(item['workbook'],b'calculated')
        self.assertEqual(result,view)
        self.assertEqual(self.item['workbook'],b'original')
        self.conn.commit.assert_not_called()
        self.conn.cursor.return_value.__enter__.return_value.execute.assert_not_called()

    def test_stale_revision(self):
        with patch.object(api,'row',return_value=self.item):
            with self.assertRaises(HTTPException) as e:api.transient_calculation(1,api.Save(revision=1),self.ctx,self.conn)
        self.assertEqual(e.exception.status_code,409)

    def test_approved_inputs_rejected(self):
        self.item['status']='Approved'
        with patch.object(api,'row',return_value=self.item):
            with self.assertRaises(HTTPException) as e:api.transient_calculation(1,api.Save(revision=2,edits=[{}]),self.ctx,self.conn)
        self.assertEqual(e.exception.status_code,409)

    def test_concurrent_save_rejected(self):
        with patch.object(api,'row',side_effect=[self.item,{**self.item,'revision':3}]),patch.object(api.calc,'inspect',return_value={'results':{}}):
            with self.assertRaises(HTTPException) as e:api.transient_calculation(1,api.Save(revision=2),self.ctx,self.conn)
        self.assertEqual(e.exception.status_code,409)

    def test_native_excel_link_is_scoped_snapshot(self):
        with patch.object(api,'transient_calculation',return_value=(self.item,{'results':{}})),patch('services.draft_web_export.excel_preview_workbook',return_value=b'xlsx'):
            result=api.open_excel(1,api.Save(revision=2),self.ctx,self.conn)
        token=result['path'].split('/')[-2]
        self.assertEqual(len(token),43)
        args=self.conn.cursor.return_value.__enter__.return_value.execute.call_args.args[1]
        self.assertEqual(args,(hashlib.sha256(token.encode()).hexdigest(),1,'MCI-CR','test-user',b'xlsx'))
        self.assertEqual(result['expires_in'],600)
        self.conn.commit.assert_called_once()

    def test_native_excel_expired_or_unknown_link(self):
        self.conn.cursor.return_value.__enter__.return_value.fetchone.return_value=None
        with self.assertRaises(HTTPException) as e:api.office_preview('x'*43,'Draft-xxxxxxxx.xlsx',self.conn)
        self.assertEqual(e.exception.status_code,404)
        sql=self.conn.cursor.return_value.__enter__.return_value.execute.call_args.args[0]
        self.assertIn('expires_at>NOW()',sql)

    def test_native_excel_read_only_response(self):
        self.conn.cursor.return_value.__enter__.return_value.fetchone.return_value=(b'xlsx',)
        result=api.office_preview('x'*43,'Draft-xxxxxxxx.xlsx',self.conn)
        self.assertEqual(result.body,b'xlsx')
        self.assertEqual(result.headers['cache-control'],'no-store')
        self.assertTrue(result.headers['content-disposition'].startswith('inline'))
        self.conn.commit.assert_not_called()

if __name__=='__main__':unittest.main()
