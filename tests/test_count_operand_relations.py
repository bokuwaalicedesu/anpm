import unittest

from moc_choice_role_forms import number_spans
from moc_count_operand_relations import anchored,learn_anchors,rank,train


def verified(source,group):
    n=number_spans(source)
    return dict(prompt=source,source_group=group,label_id=group,qualified=True,spans={'slots':n[0],'choices':n[-1]})


class OperandInterventions(unittest.TestCase):
    def test_two_ports_need_independent_source_evidence(self):
        sources=[verified('There are four named booths; choose from five colors.','one'),
                 verified('There are six named shelves; choose from three coatings.','two')]
        self.assertFalse(learn_anchors([sources[0],sources[0]]))
        m=learn_anchors(sources)
        q='There are eight named baskets; choose from three labels.'
        dims,spans=anchored(m,q)
        self.assertEqual((dims.choices,dims.slots),(3,8))
        self.assertEqual(q[slice(spans['choices']['start'],spans['choices']['end'])],'three')
        self.assertIsNone(anchored(m,q+' There are four more exceptions.'))

    def test_entities_can_only_propose(self):
        q='There are seven named spaces; choose from three letters.'
        self.assertIsNone(rank(train([]),q))
        # Meaning outside these operand spans is for the separate scope verifier.
        rows=[verified('There are four named booths; choose from five colors.','one'),
              verified('There are six named shelves; choose from three coatings.','two')]
        dims,_=anchored(learn_anchors(rows),q+' No repeats.')
        self.assertEqual((dims.choices,dims.slots),(3,7))
