import unittest
from unittest.mock import Mock

from moc_count_equivalence import VERSION,handle,key,lookup,reply


class ClassCounting(unittest.TestCase):
    def setUp(self):
        self.source="Eight fibers can supply three adjacent stripes. Which finishes are possible?"
        self.store=Mock()
        self.store.lookup_execution.side_effect=lambda k: dict(program=[VERSION,"0803","fibers","color","How many distinct colors should count?"]) if k==key(self.source) else None

    def test_digits_and_whole_source_are_part_of_contract(self):
        self.assertEqual(lookup(self.store,self.source)["slots"],3)
        for q in (self.source+" Except repeats.",self.source.replace("Eight","Six"), self.source.replace("three","two")):
            self.assertIsNone(lookup(self.store,q))

    def test_reply_must_bind_one_class_count(self):
        b=lookup(self.store,self.source)
        for prompt,n in (("1",1),("Six distinct colors",6),("8 colors.",8)):
            _,selection=reply(self.source,b,prompt)
            self.assertEqual((selection["choices"],selection["slots"]),(n,3))
        for prompt in ("0","9"):
            self.assertEqual(reply(self.source,b,prompt),(self.source,dict(prompt=self.source,invalid_class_count=int(prompt))))
        for prompt in ("2 colors and 3 fibers","6, but only use each once","I meant 3 dollars"):
            self.assertEqual(reply(self.source,b,prompt),(None,None))

    def test_inference_reads_the_durable_clarification(self):
        result={}
        self.assertTrue(handle(self.source,self.store,result,Mock(),Mock()))
        self.assertEqual(result["variant"],"learned_count_clarification")
        self.assertEqual(result["decode_rows"],0)
