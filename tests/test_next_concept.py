import json
from hashlib import sha256
from pathlib import Path
import sys
import tempfile
import unittest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
from moc_conditional_plan import bind
from moc_next_concept import LABELS, fit, model_file, nominate

STUDY=ROOT/'docs/experiments/2026-12-12-next-concept'
MODEL=STUDY/'model.json'


def question(cue,unit='F',item='oats',extra=''):
    return (f'Read the oven temperature in Fahrenheit. If it {cue} 375 °{unit}, '
            f'I need four bags of {item}. Otherwise I need two. Each bag costs $3.75. '
            f'Report the temperature, bag count and subtotal.{extra}')


class ComparisonNominationTests(unittest.TestCase):
    def test_teacher_truth_qualification_and_repeatable_fit(self):
        receipts=json.loads((STUDY/'training.json').read_text())
        self.assertEqual(receipts['summary']['examples'],60)
        self.assertTrue(all(b['finish_reason']=='eos' for b in receipts['batches']))
        self.assertGreater(sum(b['decode_rows'] for b in receipts['batches']),0)
        self.assertEqual(model_file(fit(receipts['examples'])),MODEL.read_text())

    def test_four_comparisons_feed_existing_planner_bindings(self):
        cases={'exceeds':'above','is colder than':'below','meets or exceeds':'at least',
               'does not exceed':'at most'}
        for cue,expected in cases.items():
            prompt=question(cue)
            self.assertIsNone(bind(prompt))
            row=nominate(prompt,MODEL)
            self.assertEqual(row['decision'],'accepted',cue)
            self.assertEqual(row['comparison'],expected)
            self.assertEqual(row['binding']['price'],'3.75')
            self.assertEqual(row['binding']['yes'],4)
            self.assertEqual((row['binding']['unit'],row['binding']['threshold']),('F','375'))

    def test_new_combinations_learned_after_comparing_training_contrasts(self):
        for cue,target in (('is hotter than or equal to','GE'),('is no colder than','GE'),
                           ('is not warmer than','LE'),('is cooler than or equal to','LE')):
            with self.subTest(cue=cue):
                row=nominate(question(cue),MODEL)
                self.assertFalse(row['witnessed'])
                self.assertTrue(row['composed'])
                self.assertEqual(row['label'],target)

    def test_unsafe_or_uncovered_requests_abstain(self):
        cases=[question('is strictly at least'), question('is near'),question('does not not exceed'),
               question('is almost warmer than'),question('is below','C'),question('exceeds',item='rice'),
               question('exceeds',extra=' Place the order now.'),question('is not almost above')]
        for prompt in cases:
            self.assertEqual(nominate(prompt,MODEL)['decision'],'abstained',prompt)

    def test_no_qualified_model_weights_no_serving(self):
        with tempfile.TemporaryDirectory() as temp:
            p=Path(temp)/'model.json'
            self.assertEqual(nominate(question('exceeds'),p)['decision'],'abstained')
            altered=json.loads(MODEL.read_text())['model']
            import base64
            altered['weights']=base64.b64encode(bytes(len(LABELS)*altered['dimensions'])).decode()
            p.write_text(model_file(altered))
            zero=nominate(question('exceeds'),p)
            self.assertTrue(zero['witnessed'])
            self.assertEqual(zero['decision'],'abstained')
            self.assertEqual(zero['margin'],0)
            p.write_text('{"sha256":"invalid","model":{}}')
            self.assertEqual(nominate(question('exceeds'),p)['decision'],'abstained')
