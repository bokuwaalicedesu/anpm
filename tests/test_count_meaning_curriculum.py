"""A teacher-created contrast must survive independent solution and role changes."""
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from moc_count_meaning_curriculum import _qualification

class CheckedPair(unittest.TestCase):
    yes='Fill all 3 slots from 4 marks. Order matters. Reuse is free. Count the codes.'
    no='Fill all 3 slots from 4 marks. Order matters. Reuse is forbidden. Count the codes.'

    def call(self,role_error=False,counter_error=False):
        def answer(folder,name,system,prompt,schema):
            if name=='writer':
                data={'reusable':self.yes,'nonreusable':self.no}
            elif name.endswith('annotation'):
                positive=name=='reusable-annotation'
                data=dict(choices=4,slots=3,choices_span='4',slots_span='3',ordered=True,filled=True,
                          independent_reuse=positive,total_count=True,ordered_evidence='Order matters',
                          filled_evidence='Fill all',total_count_evidence='Count the codes',
                          independent_reuse_evidence='Reuse is free' if positive else 'Reuse is forbidden')
            elif name=='nouns':
                data={'choices_noun':'marks','slots_noun':'slots','outcomes_noun':'codes'}
            else:
                values={'reusable-oracle':64,'nonreusable-oracle':64 if counter_error else 24,
                        'change-choices':64 if role_error else 125,'change-slots':256}
                data={'result':values[name]}
            return name,data
        return answer

    def test_both_readings_and_both_changed_operands(self):
        with patch('moc_count_meaning_curriculum.call',self.call()):
            rows,_=_qualification(Path('.'),4,3,'fixture')
        self.assertEqual([r['qualified'] for r in rows],[True,False])
        self.assertEqual([x['actual'] for x in rows[0]['changes']],[125,256])
        self.assertEqual(rows[0]['spans']['slots']['text'],'3')

    def test_counterexample_cannot_be_silently_classed_as_positive(self):
        with patch('moc_count_meaning_curriculum.call',self.call(counter_error=True)):
            rows,receipt=_qualification(Path('.'),4,3,'fixture')
        self.assertEqual(rows,[])
        self.assertEqual(receipt['checks']['nonreusable']['actual'],64)

    def test_constant_answer_to_changed_number_invalidates_pair(self):
        with patch('moc_count_meaning_curriculum.call',self.call(role_error=True)):
            rows,receipt=_qualification(Path('.'),4,3,'fixture')
        self.assertEqual(rows,[])
        self.assertIn('intervention',receipt['reason'])
