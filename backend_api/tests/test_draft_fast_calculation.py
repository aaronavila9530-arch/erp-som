"""Integration: run with DRAFT_ENGINE_TESTS=1 and LibreOffice installed."""
import os
from pathlib import Path
import unittest
from unittest.mock import patch
from services import draft_web_workbook as calc
from services import draft_calc_runtime as runtime


@unittest.skipUnless(os.environ.get('DRAFT_ENGINE_TESTS')=='1','LibreOffice integration opt-in')
class FastCalculationTests(unittest.TestCase):
    def test_warm_engine_matches_isolated_conversion(self):
        folder=Path(__file__).resolve().parents[2]/'tmp/draft-audit-20261209'
        for name in ('AMIS TREASURE','LADY LITEL','SPAR ELECTRA'):
            raw=(folder/(name+'.xlsx')).read_bytes()
            for value in ('','13.25'):
                with self.subTest(vessel=name,input=value):
                    changed=calc.patch_inputs(raw,[dict(sheet='Draft',address='A8',value=value)])
                    calc.recalculate.cache_clear()
                    with patch.object(runtime,'convert',return_value=False):
                        cold=calc.recalculate(changed,True)
                    calc.recalculate.cache_clear()
                    warm=calc.recalculate(changed,True)
                    self.assertEqual(calc.compare_formula_results(cold,warm),[])
                    self.assertEqual(calc.refresh_view(calc.inspect(raw,True),warm),calc.inspect(warm,True))
        runtime.stop()
