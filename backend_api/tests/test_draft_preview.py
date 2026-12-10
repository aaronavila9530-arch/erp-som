import unittest
from unittest.mock import patch,MagicMock
from fastapi import HTTPException
from routers import draft_web as api

class PreviewTests(unittest.TestCase):
    def setUp(self):
        self.item=dict(id=1,company_code='MCI-CR',report_number='1',revision=2,status='Draft',workbook=b'original',narrative={})
        self.ctx=dict(company='MCI-CR',permissions={'edit':True})
        self.conn=MagicMock()

    def test_preview_same_engine_without_writes(self):
        view={'results':{'survey_figure':123},'calculation_pending':True}
        body=api.Save(revision=2,edits=[dict(sheet='Draft',address='A8',value='12')])
        with patch.object(api,'row',return_value=self.item),patch.object(api.calc,'patch_inputs',return_value=b'patched') as inputs,patch.object(api.calc,'recalculate',return_value=b'calculated') as recalc,patch.object(api.calc,'inspect',return_value=view):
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

if __name__=='__main__':unittest.main()
