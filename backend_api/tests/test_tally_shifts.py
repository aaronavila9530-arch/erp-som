from datetime import date, datetime
from io import BytesIO
from pathlib import Path
import sys
import unittest

from openpyxl import Workbook, load_workbook

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from services.tally_shifts import build


class ShiftTests(unittest.TestCase):
    def test_general_roll_call_and_follow_up(self):
        chat = """23/12/2026, 00:59 - Ana: Ya en puesto
Ana Mora
Eva Ruiz
Luis Soto
23/12/2026, 01:00 - Coordinación: Ya en puesto
Ana Mora
Eva Ruiz
Luis Soto
23/12/2026, 06:03 - Coordinación: José Ruiz
Luz Díaz
Marta Soto
Quedan en puestos
23/12/2026, 07:16 - Coordinación: 3:José Ruiz
1: Luz Díaz
5:Marta Soto
Quedan en puestos
23/12/2026, 18:26 - Coordinación: Bodega 1
Ana Mora
18 a 06
Bodega 5
Eva Ruiz
18 a 06
Bodega #3
Luis Soto
De 18:00 a 6:00"""
        rows=build('Test',[('general.txt',chat.encode())],date(2026,12,23),date(2026,12,24),'',preview=True)['rows']
        self.assertEqual(len(rows),9)
        self.assertEqual({r[0]:r[1] for r in rows[3:6]}, {'José Ruiz':'B3','Luz Díaz':'B1','Marta Soto':'B5'})
        self.assertEqual(rows[0][2:4],['2026-12-23T01:00:00','2026-12-23T06:00:00'])
        self.assertEqual(rows[-1][3],'2026-12-24T06:00:00')

    def test_table_roundtrip(self):
        rows=[['Isa','B1','2026-01-01T18:00:00','2026-01-02T06:00:00','Principal','MSL'],
              ['Isa','B2','2026-01-01T19:00:00','2026-01-01T20:00:00','Doble','MSL']]
        args=date(2026,1,1),date(2026,1,2),''
        buf=build('Test',[],*args,edited=rows)
        book=load_workbook(buf)
        self.assertEqual(book['Factura']['D3'].value,12)
        self.assertEqual(book['Personal']['B3'].value,'MSL')
        self.assertEqual(build('Test',[('test.xlsx',buf.getvalue())],*args,preview=True)['rows'],rows)
        with self.assertRaisesRegex(ValueError,'superpuestos'):
            build('Test',[],*args,edited=rows+[rows[0]])

    def report(self, rows=(), chats=()):
        files=list(chats)
        if rows:
            book=Workbook()
            book.active.append(['Personal','Área','Puesto','Ingreso','Salida','Tipo'])
            for name,start,end,kind in rows:
                book.active.append([name,'Tolvas','B3',datetime(2026,1,1,start),datetime(2026,1,1,end),kind])
            buf=BytesIO()
            book.save(buf)
            files.append(('personal.xlsx',buf.getvalue()))
        return load_workbook(build('Prueba',files,date(2026,1,1),date(2026,1,2),'Ana'))

    def test_partial_and_double(self):
        book=self.report([('Ana',5,10,'Principal'),('Ana',6,9,'Doble'),('Isa',8,11,'Principal')])
        self.assertEqual(book['Factura']['D3'].value,1)
        self.assertEqual(book['Factura']['D4'].value,7)
        self.assertEqual(book['Control']['B7'].value,120)
        self.assertEqual(book['Personal']['B3'].value,'MSL')

    def test_overlap_blocked(self):
        with self.assertRaisesRegex(ValueError,'superpuestos'):
            self.report([('Ana',5,10,'Principal'),('ANA',9,12,'Principal')])

    def test_repeated_chat_and_midnight(self):
        chat=('grupo.txt',b'01/01/26, 6:05 p. m. - Ana: Quedo en puesto filtro 1 de 18 a 06')
        book=self.report(chats=[chat,chat])
        self.assertEqual(book['Factura']['D3'].value,12)
        self.assertEqual(book['Avisos'].max_row,3)
        self.assertEqual(self.report([('Ana',8,10,'Principal')],[chat])['Control']['B7'].value,30)

    def test_unpaired_double(self):
        with self.assertRaisesRegex(ValueError,'sin jornada'):
            self.report([('Ana',6,10,'Doble')])

    def test_separate_entry_and_end_preserves_seconds(self):
        chat=('Bodega 7.txt',b'01/01/26, 18:04:57 - A: Quedo en puesto Eva Mora\n02/01/26, 03:11:29 - A: Finaliza descarga')
        book=self.report(chats=[chat])
        self.assertAlmostEqual(book['Factura']['D3'].value*3600,9*3600+11*60+29)

    def test_no_end_no_charge(self):
        chat=('General.txt',b'01/01/26, 08:03 - Ana: Entro a digitar')
        book=self.report(chats=[chat])
        self.assertEqual(book['Control']['B7'].value,0)

    def test_digitacion_relay(self):
        chat=('Avisos.txt',b'01/01/26, 20:05 - Ana: Entro a digitar\n02/01/26, 07:56 - Ana: Salida de digitar')
        book=self.report(chats=[chat])
        self.assertEqual(book['Control']['B7'].value,180)

    def test_roster_not_charged_to_sender(self):
        chat=('roles.txt',b'01/01/26, 18:10 - Coordinacion: Turno 18 a 06\nB2\nEva Mora\nB3\nLuis Soto')
        book=self.report(chats=[chat])
        self.assertEqual(book['Factura']['D3'].value,24)
        self.assertEqual(book['Personal']['A3'].value,'Eva Mora')
        self.assertEqual(book['Personal']['A4'].value,'Luis Soto')

    def test_signed_shift_and_roster_count_once(self):
        group=('general.txt',b'01/01/26, 18:10 - Equipo: Turno 18 a 06\nB3\nEva Mora')
        post=('b3.txt',b'01/01/26, 18:03 - +506 0000 0000: Quedo en puesto bodega #3\nEva Mora\nDe 18:00 a 06:00')
        book=self.report(chats=[post,group])
        self.assertEqual(book['Factura']['D3'].value,12)
        self.assertEqual(book['Personal']['A3'].value,'Eva Mora')
