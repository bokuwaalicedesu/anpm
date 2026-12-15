"""A bracketed token can lead to a clarification only inside an admitted complete construction."""
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from moc_ram import RamAdmissions
from moc_missing_slot import parts,contract,handle,qualify

SOURCE='Describe the railway history of [city_name].'
NEW='Give the main rail milestones for [city_name].'
ANSWER='I need the city name to describe that railway history.'
PROPOSAL=dict(missing=True,field='city',quote='I need the city name',alias='[municipality]',replacement='Tokyo',paraphrase=NEW)

class MissingSlotTests(TestCase):
    def setUp(self):
        tmp=TemporaryDirectory();self.addCleanup(tmp.cleanup)
        self.store=RamAdmissions(tmp.name)

    def lesson(self,decisions):
        def ask(item,messages,schema,cache):
            structured=decisions[len(cache)]
            row=dict(id='probe-'+str(len(cache)),structured=structured)
            cache.append(row)
            return row
        with patch('moc_choice_role_teaching._read_or_ask',ask):
            return qualify(dict(store=str(self.store.path),teacher_id='source',prompt=SOURCE,
                        teacher_finish='eos',teacher_answer=ANSWER),self.store,'UNCLEAR')

    @staticmethod
    def actions():
        return [dict(action='ask',field='city')]*3+[dict(action='filled',field=''),dict(value='Tokyo'),dict(action='preserve',field='')]

    def response(self,prompt):
        run={}
        handle(prompt,self.store,run,lambda *a,**kw:None,lambda *a,**kw:None)
        return run.get('answer')

    def test_ownership_and_composition(self):
        self.assertIsNone(self.response(SOURCE))
        result=self.lesson([PROPOSAL,*self.actions()])
        self.assertEqual(result['decision'],'admitted')
        self.store=RamAdmissions(self.store.path)
        self.assertEqual(self.response(NEW.replace('city_name','municipality')),'Which city should I use?')
        for q in [SOURCE.replace('[city_name]','Kyoto'),SOURCE+' Keep the literal marker.',
                  SOURCE.replace('city_name','year'),SOURCE+' Also use [year].','Define [city_name].']:
            self.assertIsNone(self.response(q))

    def test_bad_quote_and_failed_counterexample(self):
        for decisions in [[{**PROPOSAL,'quote':'This sentence never appears.'}],
                          [PROPOSAL,*self.actions()[:-1],dict(action='ask',field='city')]]:
            self.assertEqual(self.lesson(decisions)['decision'],'withheld')
            self.assertIsNone(self.store.lookup_execution(contract(parts(SOURCE)[0])))
