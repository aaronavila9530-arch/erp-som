import unittest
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
