from io import BytesIO
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from pypdf import PdfReader, PdfWriter
from pypdf._page import PageObject
from reportlab.pdfgen.canvas import Canvas
from backend_api.services import draft_web_export as export


class DraftPDFMergeTests(unittest.TestCase):
    def test_footer_is_merged_on_writer_owned_pages(self):
        for company in ('MCI-CR', 'MSL-CR'):
            with self.subTest(company=company), tempfile.TemporaryDirectory() as tmp:
                folder=Path(tmp)
                def make(name, labels):
                    target=folder/name
                    canvas=Canvas(str(target))
                    for label in labels:
                        canvas.drawString(60,700,label);canvas.showPage()
                    canvas.save()
                    return target
                cover=make('cover.pdf',['Cover'])
                report=make('report.pdf',['Report'])
                certificates=make('certificates.pdf',['INITIAL SURVEY','FORM "E"','FORM "D1"','FORM "D2"'])
                original_merge=PageObject.merge_page
                def checked_merge(page, overlay, *args, **kwargs):
                    self.assertIsInstance(page.indirect_reference.pdf, PdfWriter)
                    return original_merge(page,overlay,*args,**kwargs)
                with patch.object(export,'word',return_value=folder/'mock.docx'), \
                     patch.object(export,'convert',side_effect=[cover,report,certificates]), \
                     patch.object(export,'branded_workbook',return_value=b'workbook'), \
                     patch.object(PageObject,'merge_page',checked_merge):
                    result=export.build({'company_code':company},'complete')
                pdf=PdfReader(BytesIO(result))
                self.assertEqual(len(pdf.pages),6)
                for i,page in enumerate(pdf.pages[2:],1):
                    self.assertIn(f'Page {i} of 4',page.extract_text())
                self.assertNotIn('Page 1 of 4',PdfReader(certificates).pages[0].extract_text())


if __name__=='__main__':unittest.main()
