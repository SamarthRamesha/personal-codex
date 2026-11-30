"""Synthetic Office equations must not turn a fraction or power into concatenated digits."""
from pathlib import Path
import tempfile
import unittest
import zipfile
from app import attachment_extract
M='http://schemas.openxmlformats.org/officeDocument/2006/math'

class StudyMathTests(unittest.TestCase):
    def extract(self,suffix,body):
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/('synthetic'+suffix)
            member='word/document.xml' if suffix=='.docx' else 'ppt/slides/slide1.xml'
            with zipfile.ZipFile(path,'w') as z:
                z.writestr(member,f'<document xmlns:m="{M}"><p>{body}</p></document>')
            return attachment_extract.extract(path)

    def test_word_fraction_keeps_numerator_and_denominator(self):
        text=self.extract('.docx','<t>Worked example: </t><m:oMath><m:f><m:num><m:r><m:t>1</m:t></m:r></m:num><m:den><m:r><m:t>2</m:t></m:r></m:den></m:f></m:oMath>')
        self.assertIn('(1)/(2)',text)
        self.assertNotIn('example: 12',text)

    def test_slide_power_and_subscript_keep_structure_and_attribution(self):
        text=self.extract('.pptx','<m:oMath><m:sSup><m:e><m:r><m:t>x</m:t></m:r></m:e><m:sup><m:r><m:t>2</m:t></m:r></m:sup></m:sSup><m:sSub><m:e><m:r><m:t>a</m:t></m:r></m:e><m:sub><m:r><m:t>i</m:t></m:r></m:sub></m:sSub></m:oMath>')
        self.assertIn('[Slide 1]',text);self.assertIn('(x)^(2)',text);self.assertIn('(a)_(i)',text)

    def test_root_preserves_its_degree(self):
        text=self.extract('.docx','<m:oMath><m:rad><m:deg><m:r><m:t>3</m:t></m:r></m:deg><m:e><m:r><m:t>8</m:t></m:r></m:e></m:rad></m:oMath>')
        self.assertIn('root[3](8)',text)

    def test_unsupported_equation_is_explicit_instead_of_flattened(self):
        text=self.extract('.docx','<m:oMath><m:m><m:mr><m:e><m:r><m:t>42</m:t></m:r></m:e></m:mr></m:m></m:oMath>')
        self.assertIn('equation requires visual review',text)
