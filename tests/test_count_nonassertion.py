import unittest
from unittest.mock import patch
from moc_count_scope import enforce_asserted_scope
from moc_count_scope_recheck import recheck

class NonassertionTests(unittest.TestCase):
    def test_quoted_permission_inside_an_unresolved_alternative_never_verifies(self):
        q="The arrangement is numbered. We have not decided whether items may be reused. How many can we make?"
        row=dict(prompt=q,qualified=True,annotation={"ordered":True,"filled":True,"independent_reuse":True,"total_count":True})
        with patch('moc_count_scope_recheck._read_or_ask',side_effect=AssertionError('Unasserted alternatives may not be overridden')):
            out=recheck(None,{},dict(source=q,examples=[row]))["examples"][0]
        self.assertFalse(out["qualified"])
        self.assertIn("unasserted_scope",out)
        self.assertTrue(enforce_asserted_scope({**row,"prompt":"The instructions require reuse. How many?"})["qualified"])
