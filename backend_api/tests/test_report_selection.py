import unittest
from fastapi import HTTPException
from services.report_selection import matches, storage, available, require_new, bunker_types

class Cursor:
    def __init__(self, rows, existing=None): self.rows=rows; self.existing=existing; self.calls=[]
    def execute(self,sql,params): self.calls.append((sql,params))
    def fetchall(self): return self.rows
    def fetchone(self): return self.existing

class SelectionTests(unittest.TestCase):
    def test_vessel_alias(self):
        for q,alias in [('fAV','fab'),('Favolus Diva','fabulous Diva')]:
            c=Cursor([])
            available(c,'MCI-CR','cargo',q)
            self.assertEqual(c.calls[0][1][-2:],['%'+q+'%','%'+alias+'%'])

    def test_pre_discharge(self):
        for label in ('PRE DISCHARGING', 'Pre-Discharge Survey', 'Predischarging', 'CARGO DISCHARGE SUPERVISION'):
            self.assertTrue(matches(dict(tipo='Buque',operacion=label),'cargo'))
        self.assertFalse(matches(dict(operacion='Discharge supervision'),'cargo'))
        c=Cursor([])
        available(c,'MCI-CR','cargo')
        self.assertIn("s.estado='Confirmado'",c.calls[0][0])
        for company,kind in [('MCI-CR','draft'),('MSL-CR','cargo_condition')]:
            c=Cursor([])
            available(c,company,kind)
            self.assertNotIn("s.estado='Confirmado'",c.calls[0][0])

    def test_combined(self):
        row=dict(operacion='OFF Hire bunker & Condition - Draft Survey',tipo='Buque')
        for kind in ('draft','bunker','condition'): self.assertTrue(matches(row,kind))
        self.assertFalse(matches(row,'logistics'))

    def test_operation_not_vessel(self):
        self.assertFalse(matches(dict(buque_contenedor='DRAFT',operacion='LOGISTICS SUPERVISON'),'draft'))
        self.assertTrue(matches(dict(operacion='LOGISTICS SUPERVISON'),'logistics'))
        self.assertTrue(matches(dict(operacion='DRAF SURVEY AND CARGO CONDITION'),'draft'))
        self.assertTrue(matches(dict(operacion='Port Captaincy'),'port_captancy'))

    def test_container_bad_legacy_type(self):
        self.assertFalse(matches(dict(tipo='Contenedor',operacion='OFF HIRE BUNKER SURVEY'),'container'))
        self.assertTrue(matches(dict(tipo='Contenedor',operacion='Cargo Damage'),'container'))

    def test_company_storage(self):
        self.assertEqual(storage('logistics','MCI-CR'),('mci_generic_surveys','report_number','logistics'))
        self.assertEqual(storage('logistics','MSL-CR')[0],'vessel_truck_supervision_reports')
        self.assertEqual(storage('bunker','MCI-CR')[0],'vessel_bunker_reports')

    def test_pagination_after_matching(self):
        c=Cursor([dict(operacion='Bunker')]*80+[dict(operacion='Draft Survey',consec=i) for i in range(55)])
        result=available(c,'MCI-CR','draft',offset=50)
        self.assertEqual(len(result['data']),5)
        self.assertFalse(result['more'])
        self.assertIn('NOT EXISTS',c.calls[0][0])
        self.assertEqual(c.calls[0][1][:2],['MCI-CR','MCI-CR'])

    def test_duplicate_rejected(self):
        c=Cursor([dict(operacion='Draft Survey')],dict(id=1))
        with self.assertRaises(HTTPException) as exc: require_new(c,'MCI-CR','draft','1')
        self.assertEqual(exc.exception.status_code,409)

    def test_wrong_service_rejected(self):
        with self.assertRaises(HTTPException) as exc:
            require_new(Cursor([dict(operacion='Bunker')]),'MSL-CR','draft','1')
        self.assertEqual(exc.exception.status_code,422)

    def test_bunker_variants(self):
        self.assertEqual(bunker_types(dict(operacion='Off/On Hire')),{'ON_HIRE','OFF_HIRE'})
        self.assertEqual(bunker_types(dict(operacion='SPOT Detective Bunker')),{'SPOT'})
        c=Cursor([dict(operacion='OFF HIRE BUNKER',tipo='Buque')])
        self.assertEqual(available(c,'MCI-CR','bunker')['total'],0)
        self.assertEqual(available(c,'MCI-CR','bunker',certificate='OFF_HIRE')['total'],1)
        self.assertIn('OFF_HIRE',c.calls[-1][1])

if __name__=='__main__': unittest.main()
