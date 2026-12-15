from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
from moc_purchase_operator_lessons import _author, _check

class PurchaseOperatorTests(TestCase):
    def test_short_anchor_is_grounded_after_removing_its_item(self):
        result={c+'_'+k:v for c in 'abc' for k,v in {'text':'How much for one cup?',
             'anchor':'for one cup','contrary':'What is the bill for all the cups?'}.items()}
        with TemporaryDirectory() as d, patch('moc_purchase_operator_lessons.call',return_value=('signed',result)):
            rows=_author(Path(d),'goal',0)
            self.assertTrue(rows);self.assertEqual(rows[0]['anchors'],['for one'])
            self.assertEqual(rows[0]['slots'],{'target':'cup'})

    def test_changed_and_opposite_role_must_both_pass(self):
        row=dict(text='Each plate costs $5.',role='unit',contrary='All plates together cost $5.',author='t')
        with TemporaryDirectory() as d, patch('moc_purchase_operator_lessons._judge',side_effect=[
            ('a',1200),('b',1400),('c',1200)]),patch('moc_receipt_observations.money',return_value=('d',1200)):
            result=_check(Path(d),row)
            self.assertFalse(result['qualified'])
            self.assertEqual(result['checks'][-1]['expected'],1950)

    def test_positive_goal_alone_cannot_admit_a_changed_scope(self):
        row=dict(text='What did one cup cost?',role='goal',contrary='What did all the cups cost?',author='t')
        with TemporaryDirectory() as d, patch('moc_purchase_operator_lessons._judge',side_effect=[
            ('a',1200),('b',1400),('c',2400)]):
            result=_check(Path(d),row)
            self.assertTrue(result['qualified'])
            self.assertEqual(result['evidence'],['t','a','b','c'])
