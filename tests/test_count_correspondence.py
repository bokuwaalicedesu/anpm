import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from moc_choice_role_forms import number_spans
from moc_count_clarification import resolve_reply
from moc_count_correspondence import contract,lookup,VERSION
from moc_ram import RamAdmissions


class CorrespondenceTests(unittest.TestCase):
    def test_only_the_verified_alternative_count_varies(self):
        q="A form has two places. Every wheel gets one of six settings. How many forms?"
        with TemporaryDirectory() as t:
            store=RamAdmissions(Path(t))
            slot=next(n for n in number_spans(q) if n["value"]==6)
            store.admit(contract(q,slot),[VERSION,"2","wheels","places","Does each wheel set one place?"],
                        {"teacher_request_id":"test","proof":"fixture"})
            bound=lookup(store,q)
            self.assertEqual(lookup(store,q.replace("six","eight"))["choices"],8)
            self.assertIsNone(lookup(store,q.replace("two","eight")))
            self.assertIsNone(lookup(store,q.replace("wheel","button")))
            self.assertTrue(resolve_reply((q,bound),"yes")[1]["confirmed"])
            self.assertFalse(resolve_reply((q,bound),"no")[1]["confirmed"])
            self.assertEqual(resolve_reply((q,bound),"yes, but one is optional"),(None,None))
            self.assertEqual(resolve_reply(None,"yes"),(None,None))
