from io import BytesIO
from pathlib import Path
import sys
import unittest
from zipfile import ZipFile
from openpyxl import load_workbook

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from services import draft_web_workbook as calc


class DraftBoundaryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        book=load_workbook(calc.TEMPLATE,keep_links=False)
        book['Draft']['G18']='=Deductions!P42'
        book['Draft']['A8']=11.61
        book['Draft']['G25']=None
        book['Deductions']['G11']=.08
        data=BytesIO();book.save(data);book.close();cls.raw=data.getvalue()

    def test_merged_anchor(self):
        book=load_workbook(BytesIO(self.raw))
        self.assertEqual(calc.anchor(book['Draft'],'F8'),'E8')
        book.close()

    def test_only_selected_cell_changes(self):
        result=calc.patch_inputs(self.raw,[{'sheet':'Draft','address':'A8','value':'11.62'}])
        book=load_workbook(BytesIO(result));self.assertEqual(book['Draft']['A8'].value,11.62)
        self.assertEqual(book['Draft']['G18'].value,'=Deductions!P42');book.close()
        with ZipFile(BytesIO(self.raw)) as old,ZipFile(BytesIO(result)) as new:
            self.assertEqual(old.read('xl/styles.xml'),new.read('xl/styles.xml'))
            for name in old.namelist():
                if name.startswith('xl/media/'):self.assertEqual(old.read(name),new.read(name))

    def test_formula_and_identity_protected(self):
        for sheet,address in [('Draft','AG34'),('General','X1'),('General','X3')]:
            with self.subTest(address=address),self.assertRaises(ValueError):
                calc.patch_inputs(self.raw,[dict(sheet=sheet,address=address,value='1')])

    def test_bad_input_rejected(self):
        for value in ('=1+1','+SUM(A1)','@SUM(A1)','NaN','Infinity',float('inf'),{},True,'abc'):
            with self.subTest(value=value),self.assertRaises(ValueError):
                calc.patch_inputs(self.raw,[dict(sheet='Draft',address='A8',value=value)])

    def test_blank_numeric_input_stays_numeric(self):
        result=calc.patch_inputs(self.raw,[dict(sheet='Draft',address='G25',value='5.25')])
        book=load_workbook(BytesIO(result))
        self.assertEqual(book['Draft']['G25'].value,5.25)
        self.assertEqual(book['Draft']['G25'].data_type,'n')
        book.close()

    def test_empty_is_text_not_zero_volume(self):
        result=calc.patch_inputs(self.raw,[dict(sheet='Deductions',address='G11',value='EMPTY')])
        old=load_workbook(BytesIO(self.raw));book=load_workbook(BytesIO(result))
        self.assertEqual(book['Deductions']['G11'].value,'EMPTY')
        self.assertEqual(book['Deductions']['J11'].value,old['Deductions']['J11'].value)
        old.close();book.close()

    def test_duplicate_edit_rejected(self):
        edit=dict(sheet='Draft',address='A8',value=12)
        with self.assertRaises(ValueError):calc.patch_inputs(self.raw,[edit,edit])

    def test_invalid_zip_rejected(self):
        with self.assertRaises(ValueError):calc.package(b'not an Excel')

    def test_covered_formulas_are_dormant(self):
        sheet=calc.ET.fromstring(f'''<worksheet xmlns="{calc.NS}">
          <sheetData><row r="1"><c r="A1"><f>1+1</f><v>2</v></c>
          <c r="B1"><f>9+9</f><v>18</v></c></row></sheetData>
          <mergeCells><mergeCell ref="A1:B1"/></mergeCells></worksheet>''')
        self.assertEqual([c.get('r') for c in calc.active_formula_cells(sheet)],['A1'])
        self.assertEqual(sheet.find(f'.//{{{calc.NS}}}c[@r="B1"]/{{{calc.NS}}}v').text,'18')


if __name__=='__main__':unittest.main()
