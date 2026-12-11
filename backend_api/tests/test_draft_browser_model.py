import unittest
from services import draft_browser_model as browser
from services import draft_web_workbook as calc


class BrowserModelTests(unittest.TestCase):
    def test_model_contains_active_formulas_and_input_contract(self):
        raw=calc.new_workbook({'buque_contenedor':'TEST','num_informe':'TEST'})
        model=browser.build(raw)
        active=calc.formula_values(raw)
        formulas={(s,a):c['f'] for s,cells in model['workbook']['Sheets'].items() for a,c in cells.items() if 'f' in c}
        self.assertEqual(set(formulas),set(active))
        for key,(formula,_) in active.items():
            if formula:self.assertEqual(formulas[key],formula)
        self.assertTrue(all(isinstance(f,str) and f for f in formulas.values()))
        self.assertEqual({(i['sheet'],i['address']) for i in model['inputs']},set(calc.input_metadata(raw)[0]))
        self.assertTrue(any(n['Name'].upper()=='TABLAS' for n in model['workbook']['Workbook']['Names']))
        self.assertNotIn(('Draft','J8'),{(i['sheet'],i['address']) for i in model['inputs']})


if __name__=='__main__':unittest.main()
