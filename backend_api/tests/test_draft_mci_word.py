import unittest
from io import BytesIO
from zipfile import ZipFile
from lxml import etree as ET
from services.draft_mci_word import render, TEMPLATE, NS


class MCIDraftTemplateTests(unittest.TestCase):
    def test_parts_and_dynamic_values(self):
        data={'word_vessel':'TEST VESSEL','draft_report_number':'TEST-123',
              'word_location':'Test Port','word_draft_figures':'51273.85',
              'word_difference':'-6.15','word_surveyor':'TEST SURVEYOR',
              'word_initial_draft_date':'2026-11-25','word_initial_draft_time':'02:55:00'}
        for part,table_count in [('complete',2),('cover',1),('report',1)]:
            with ZipFile(BytesIO(render(data,part))) as z:
                tree=ET.fromstring(z.read('word/document.xml'))
                text=''.join(tree.xpath('//w:t/text()',namespaces=NS))
                self.assertNotIn('{word_',text)
                self.assertNotIn('SPAR ELECTRA',text)
                self.assertNotIn('MSL SURVEYOR',text)
                self.assertNotIn('Marine Surveyors & Logistics Group',text)
                self.assertNotIn('(BY )',text)
                self.assertEqual(len(tree.xpath('/w:document/w:body/w:tbl',namespaces=NS)),table_count)
                if part!='cover':
                    self.assertIn('51273.85',text);self.assertIn('-6.15',text)
                    self.assertIn('November 25, 2026 02:55 LT.',text)
                with ZipFile(TEMPLATE) as original:
                    for name in original.namelist():
                        if name.startswith('word/media/'):
                            self.assertEqual(original.read(name),z.read(name))


if __name__=='__main__':unittest.main()
