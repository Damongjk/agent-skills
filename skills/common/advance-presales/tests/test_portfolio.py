import unittest
from datetime import date
from pathlib import Path
import tempfile, sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'scripts'))
import portfolio as p


class PortfolioTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.base = Path(folder.name)
        self.path = self.base/'case A.md'
        self.text = """# 零售｜项目摘要
核对日 2026-05-05
| 投入 | 事项 | 责任角色 | 节点 | 完成依据 |
|---|---|---|---|---|
| 等待 | 授权 | 行方 | 待约 | 审批记录 |
| 优先 | 口径 | 双方 | 会前 | 纪要 |

| 日期 | 归属 | 状态 | 进展 | 依据 | 用途 |
|---|---|---|---|---|---|
| 2026-05-02 | 本人 | 已完成 | 明确基准 | 清单 | 评审 |
| 2026-05-02 | 本人 | 已完成 | 明确基准 | 清单 | 评审 |
| 2026-05-03 | 团队 | 已完成 | 交付 | 聊天 | 方案 |
| 2026-05-04 | 本人 | 已完成 | 通知 | 待核 | 方案 |
| 2026-05-06 | 本人 | 计划 | 启动 | 预约 | 试点 |
"""
        self.path.write_text(self.text)

    def test_separation_and_week(self):
        r = p.report([self.path,self.path], self.base, date(2026,5,2), date(2026,5,4))
        self.assertLess(r.index('口径'),r.index('授权'))
        self.assertEqual(1,r.count('明确基准'))
        self.assertIn('case%20A.md',r)
        self.assertNotIn('启动',r)
        self.assertNotIn('交付',r.split('## 背景')[0])
        self.assertNotIn('通知',r.split('## 背景')[0])
        self.assertEqual(self.path.read_text(),self.text)

    def test_invalid(self):
        for before, after in [('优先','自定'), ('计划','已完成'), ('归属','部门'), ('口径','')]:
            self.path.write_text(self.text.replace(before,after))
            with self.assertRaises(ValueError):
                p.report([self.path],self.base)

    def test_folder_and_missing_proof(self):
        for proof in ('暂无', '待补演示记录'):
            self.path.write_text(self.text.replace('清单', proof))
            r = p.report([Path(self.path.name)], self.base, date(2026,5,1), date(2026,5,9))
            self.assertNotIn('明确基准',r.split('## 背景')[0])
            self.assertIn('之后待补',r)

    def test_maintain_board(self):
        note=self.base/'项目摘要.md'
        note.write_text(self.text)
        board=self.base/'工作台.md'
        old='保留说明\n<!-- portfolio:start -->\n'+p.report([note],self.base)+'<!-- portfolio:end -->\n私人补充'
        board.write_text(old)
        self.assertEqual(p.from_board(board),old)
        note.write_text(self.text.replace('口径','口径变动'))
        self.assertIn('口径变动',p.from_board(board))
        self.assertEqual(board.read_text(),old)
        board.write_text(old.replace('<!-- portfolio:end -->',''))
        with self.assertRaises(ValueError):
            p.from_board(board)


class SampleTests(unittest.TestCase):
    def test_samples(self):
        from measure import HEAD, measure
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'metric.md'
            data='|'+'|'.join(HEAD)+'|\n'+'|---'*8+'|\n'
            path.write_text(data)
            self.assertEqual(measure(path),{})
            data+='|2026-01-01|会议|基线|A|90|1|通过|0|\n'
            path.write_text(data)
            self.assertNotIn('工时比_不代表质量',measure(path)['会议'])
            data+='|2026-01-02|会议|优化后|B|30|0|待核|待核|\n'
            path.write_text(data)
            result=measure(path)['会议']
            self.assertEqual(result['工时比_不代表质量'],3)
            self.assertIsNone(result['优化后']['首审通过率'])
            self.assertTrue(result['注意'])
            path.write_text(data.replace('待核|待核','退回|1'))
            self.assertTrue(measure(path)['会议']['注意'])
            path.write_text(data.replace('基线|A','基线|B'))
            self.assertRaises(ValueError,measure,path)
