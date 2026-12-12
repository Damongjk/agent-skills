import sys, unittest, tempfile
from pathlib import Path
from zipfile import ZipFile
sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'scripts'))
import deck_check as dc
try:
    from select_slides import select, pages
except ModuleNotFoundError:
    select=None


def mock_pptx(path, bad=False):
    rel="http://schemas.openxmlformats.org/officeDocument/2006/relationships"
    with ZipFile(path, 'x') as z:
        z.writestr('[Content_Types].xml','<Types/>')
        z.writestr('_rels/.rels','<Relationships><Relationship Id="r" Type="o/main" Target="ppt/presentation.xml"/></Relationships>')
        z.writestr('ppt/presentation.xml',f'<p:presentation xmlns:p="{dc.P[1:-1]}" xmlns:r="{rel}"><p:sldIdLst><p:sldId id="257" r:id="b"/><p:sldId id="256" r:id="a"/></p:sldIdLst></p:presentation>')
        z.writestr('ppt/_rels/presentation.xml.rels','<Relationships><Relationship Id="a" Type="o/slide" Target="slides/slide1.xml"/><Relationship Id="b" Type="o/slide" Target="slides/slide2.xml"/></Relationships>')
        for i,text in enumerate(['Agree the baseline and owner','Validate performance over 3–6 months'],1):
            z.writestr('ppt/slides/slide%d.xml'%i,f'<p:sld xmlns:p="{dc.P[1:-1]}" xmlns:a="{dc.A[1:-1]}"><a:p><a:r><a:t>{text}</a:t></a:r></a:p></p:sld>')
            extra='<Relationship Id="v" Type="o/video" Target="../media/lost.mp4"/>' if i==2 and bad else ''
            z.writestr('ppt/slides/_rels/slide%d.xml.rels'%i,'<Relationships><Relationship Id="l" Type="o/slideLayout" Target="../slideLayouts/layout.xml"/>'+extra+'</Relationships>')
        z.writestr('ppt/slideLayouts/layout.xml',f'<p:sldLayout xmlns:p="{dc.P[1:-1]}"/>')
        z.writestr('ppt/slideLayouts/_rels/layout.xml.rels','<Relationships><Relationship Id="m" Type="o/slideMaster" Target="../slideMasters/master.xml"/></Relationships>')
        z.writestr('ppt/slideMasters/master.xml',f'<p:sldMaster xmlns:p="{dc.P[1:-1]}"/>')


class CheckTests(unittest.TestCase):
    def setUp(self):
        folder=tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.p=Path(folder.name)/'in.pptx'
        mock_pptx(self.p)
        self.rows=dc.read(self.p)

    def test_order_ranges_mapping(self):
        self.assertEqual(dc.facts('5%-10%'),['5..10%'])
        self.assertEqual(dc.facts('12-week pilot'),['12w'])
        self.assertEqual(dc.facts('−3%'),['-3%'])
        self.assertEqual(self.rows[0]['facts'],['3..6mo'])
        self.assertEqual(dc.facts('2 - 4 周，30～90 天 0.54个百分点'),dc.facts('2–4 weeks 30–90 days 0.54 percentage points'))
        self.assertNotEqual(dc.facts('90 天'),dc.facts('30–90 days'))
        self.assertTrue(dc.compare(self.rows,self.rows[:1])['needs_mapping'])
        self.assertEqual(dc.compare(self.rows,self.rows[:1],[[1,1]])['unmapped_left'],[2])
        self.assertRaises(ValueError,dc.compare,self.rows,self.rows,[[1,2],[2,2]])
        self.assertTrue(dc.compare(self.rows,self.rows[::-1])['review'])

    def test_reuse(self):
        self.assertEqual(dc.matches(self.rows,self.rows[::-1])[0][1],[2])
        self.assertEqual(dc.matches(self.rows,self.rows+self.rows)[0][1],[1,3])
        self.assertFalse(dc.matches([dict(page=1,text='')],self.rows)[0][1])

    def test_speech(self):
        path=self.p.with_suffix('.md')
        path.write_text('## 01 · Validate performance\n9 days\n## 03 · Later\n')
        r=dc.speech(self.rows,path)
        self.assertIn([2,'missing'],r['review'])
        self.assertEqual(r['out_of_range'],[3])
        self.assertIn([1,'verify_spoken_values',['9d']],r['review'])

    def test_missing(self):
        path=self.p.with_name('lost.pptx')
        mock_pptx(path,True)
        self.assertEqual(dc.read(path)[0]['missing'],['v'])

    @unittest.skipUnless(select,'requires lxml')
    def test_subset(self):
        output=self.p.with_name('out.pptx')
        original=self.p.read_bytes()
        select(self.p,output,pages('2'))
        self.assertEqual(dc.read(output)[0]['text'],self.rows[1]['text'])
        with ZipFile(output) as z:
            self.assertNotIn('ppt/slides/slide2.xml',z.namelist())
        self.assertRaises(ValueError,select,self.p,output,[1])
        self.assertRaises(ValueError,pages,'1-2,2')
        self.assertEqual(original,self.p.read_bytes())

    @unittest.skipUnless(select,'requires lxml')
    def test_broken_master(self):
        damaged=self.p.with_name('damaged.pptx')
        with ZipFile(damaged,'x') as new, ZipFile(self.p) as old:
            for name in old.namelist():
                if not name.endswith('/layout.xml.rels'):
                    new.writestr(name,old.read(name))
        self.assertRaises(ValueError,select,damaged,self.p.with_name('draft.pptx'),[1])


class CalculationTests(unittest.TestCase):
    header = '| 核算项 | 分子 | 分母 | 标示比例 |\n|---|---:|---:|---:|\n'

    def test_rounding(self):
        from check_ratios import check
        rows = '|甲|1|32|3.13%|\n|乙|-1|1,000|-0.10个百分点|\n|丙|1|3|33.4%|'
        result = check(self.header + rows)
        self.assertTrue(result['甲']['matches'] and result['乙']['matches'])
        self.assertFalse(result['丙']['matches'])
        self.assertEqual(result['丙']['computed'], '33.3%')

    def test_incomplete_proof(self):
        from check_ratios import check
        for rows in ['', '|甲|1|0|0%|', '|甲|1,22|3|0%|', '|甲|1|3|0|', '|甲|1|3|0%|\n' * 2]:
            self.assertRaises(ValueError, check, self.header + rows)
