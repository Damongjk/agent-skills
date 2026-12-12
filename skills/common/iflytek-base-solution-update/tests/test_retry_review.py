import sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'scripts'))
from retry_review import review


class RetryTests(unittest.TestCase):
    def test_isolation(self):
        a = dict(table_id='a',record_id='b',field='x',reason='1254060',status='write_failed_verified_unchanged')
        b = dict(a,field='y',reason='same',status='deferred_same_unsupported_rich_text_format')
        c = dict(a,field='z',status='unknown')
        state = {'pending_items':[a,b,c,dict(a,status='resolved'),dict(b,status='missing')]}
        r = review(state)
        self.assertEqual([t['field'] for t in r['hold']],['x','y'])
        self.assertEqual([t['field'] for t in r['read_back_first']],['z'])
        self.assertEqual(5, len(state['pending_items']))

    def test_incomplete(self):
        for state in [{'pending_items':[], 'write':{'error':'TextFieldConvFail'}},
                      {'pending_items':[{'reason':'1254060'}]}]:
            with self.assertRaises(ValueError):
                review(state)
