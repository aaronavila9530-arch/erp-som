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

    def test_final_fresh_water_uses_only_the_approved_total(self):
        for address in ['AI54','AI42']:
            book=load_workbook(BytesIO(self.raw))
            book['Draft']['AS19']='=Deductions!'+address
            stream=BytesIO()
            book.save(stream)
            if address=='AI54':calc.prepare_source(stream.getvalue())
            else:
                with self.assertRaisesRegex(ValueError,'Draft!AS19'):
                    calc.prepare_source(stream.getvalue())

    def test_merged_anchor(self):
        book=load_workbook(BytesIO(self.raw))
        self.assertEqual(calc.anchor(book['Draft'],'F8'),'E8')
        book.close()

    def test_additional_tank_formulas_are_row_local(self):
        book=load_workbook(BytesIO(self.raw))
        for r in (27,28,29,40,52):
            book['Deductions'][f'P{r}']=f'=+M{r}*J{r}'
            book['Deductions'][f'AI{r}']=f'=+AF{r}*AC{r}'
        raw=BytesIO();book.save(raw)
        calc.validate_source(raw.getvalue())
        book.close()
        book=load_workbook(BytesIO(raw.getvalue()))
        book['Deductions']['P27']='=M26*J27'
        raw=BytesIO();book.save(raw)
        with self.assertRaisesRegex(ValueError,'Deductions!P27'):
            calc.validate_source(raw.getvalue())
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

    def test_loading_options_are_mutually_exclusive(self):
        with self.assertRaises(ValueError):
            calc.patch_inputs(self.raw,[dict(sheet='Draft',address=a,value='X') for a in ('AN3','AN4')])
        result=calc.patch_inputs(self.raw,[dict(sheet='Draft',address='AN3',value=''),dict(sheet='Draft',address='AN4',value='X')])
        book=load_workbook(BytesIO(result));self.assertIsNone(book['Draft']['AN3'].value)
        self.assertEqual(book['Draft']['AN4'].value,'X');book.close()

    def test_invalid_zip_rejected(self):
        with self.assertRaises(ValueError):calc.package(b'not an Excel')

    def test_blank_numeric_schema_and_dates_remain_editable(self):
        raw=calc.new_workbook(dict(buque_contenedor='MV NEW',num_informe='NEW-TEST',cliente='Client',puerto='Caldera',pais='Costa Rica'))
        book=load_workbook(BytesIO(raw))
        self.assertEqual(book['General']['X1'].value,'MV NEW')
        for address in ('A8','M29','BH27','BB3'):
            self.assertIsNone(book['Draft'][address].value)
            self.assertIn(('Draft',address),calc.input_schema(book))
            self.assertTrue(calc.numeric_input(book,'Draft',address))
        book.close()
        updated=calc.patch_inputs(raw,[dict(sheet='Draft',address='BB3',value='4000.5'),dict(sheet='Draft',address='T2',value='2026-12-02')])
        book=load_workbook(BytesIO(updated))
        self.assertEqual(book['Draft']['BB3'].value,4000.5)
        self.assertEqual(book['Draft']['T2'].value.year,2026)
        self.assertEqual(book['Draft']['G18'].value,'=Deductions!P42')
        book.close()

    def test_covered_formulas_are_dormant(self):
        sheet=calc.ET.fromstring(f'''<worksheet xmlns="{calc.NS}">
          <sheetData><row r="1"><c r="A1"><f>1+1</f><v>2</v></c>
          <c r="B1"><f>9+9</f><v>18</v></c></row></sheetData>
          <mergeCells><mergeCell ref="A1:B1"/></mergeCells></worksheet>''')
        self.assertEqual([c.get('r') for c in calc.active_formula_cells(sheet)],['A1'])
        self.assertEqual(sheet.find(f'.//{{{calc.NS}}}c[@r="B1"]/{{{calc.NS}}}v').text,'18')

    def test_layout_preserves_editable_cells_and_formula_values(self):
        from openpyxl import Workbook
        book=Workbook();sheet=book.active;sheet.title='Draft'
        sheet['A1']='Long label';sheet['D1']='=1+1';sheet['A2']='Label'
        sheet.merge_cells('B2:C3');sheet['A3']='Other label'
        before=BytesIO();book.save(before)
        layout=calc.sheet_layout(sheet,lambda name,address:2 if address=='D1' else sheet[address].value,'A1:F3',{('Draft','C1')})
        cells={c['address']:c for row in layout['rows'] for c in row['cells']}
        self.assertEqual(cells['A1']['colspan'],2)
        self.assertIn('C1',cells)
        self.assertTrue(cells['D1']['formula'])
        self.assertEqual(cells['D1']['value'],2)
        self.assertEqual(cells['A3']['colspan'],1)
        self.assertEqual(sheet['D1'].value,'=1+1')
        self.assertEqual(sheet['A1'].value,'Long label')
        book.close()


if __name__=='__main__':unittest.main()
