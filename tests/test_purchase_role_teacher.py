"""Focused regressions for the purchase-scope learner and conversation handoff."""
from fractions import Fraction
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch
from tempfile import TemporaryDirectory
from moc_receipt_role_clarification import frame, generic_followup, selected_reply, teaching_examples
from moc_receipt_role_teacher import applicable, foreground_agrees, nominated, noun, sentence, quoted, matching_heads, literal_referent, repair_item_ownership

class PurchaseRoleTeacherTests(TestCase):
    def test_contrary_foreground_price_vetoes_reworked_price(self):
        self.assertFalse(foreground_agrees('The item costs **$8.00**.', 700))
        self.assertTrue(foreground_agrees('The item costs **$8.00**.', 800))
        self.assertFalse(foreground_agrees('',800))
        self.assertFalse(foreground_agrees('$27.00 divided by 3 = **$9.00**.', 800))
        self.assertTrue(foreground_agrees('$12.00 divided by 2 = $6.', 600))

    def test_qualification_candidate_requires_items_and_money(self):
        item=dict(prompt='I paid $30 for three bags and two boxes. One box cost $6. What did one bag cost?',
                  teacher_id='native',teacher_answer='Six dollars.',teacher_finish='eos')
        self.assertTrue(applicable(item))
        self.assertFalse(applicable({**item,'image_present':True}))
        self.assertFalse(applicable({**item,'teacher_finish':'limit'}))
        self.assertFalse(applicable({**item,'prompt':item['prompt'].replace('$30','nothing')}))

    def test_goal_nomination_distinguishes_a_command_from_facts(self):
        q='I bought three forks and two knives for $14. Each knife cost $4. Find the price per fork.'
        item=dict(prompt=q, teacher_finish='eos',teacher_id='native',teacher_answer='$2')
        self.assertTrue(applicable(item))
        with TemporaryDirectory() as folder, patch('moc_receipt_role_teacher.call') as teacher:
            teacher.return_value=('signed',{'task':'INDIVIDUAL_PURCHASE_PRICE','goal':'Find the price per fork.'})
            self.assertTrue(nominated(Path(folder),q))
            teacher.side_effect=[('whole',{'task':'NO_REQUEST','goal':''}),('last',{'output':'NO_REQUEST','item':''})]
            self.assertFalse(nominated(Path(folder),q.rsplit('. ',1)[0]+'.'))
            teacher.side_effect=[('whole',{'task':'OTHER','goal':'a paraphrase'}),('last',{'output':'PRICE_FOR_ONE','item':'fork'})]
            self.assertTrue(nominated(Path(folder),q))

    def test_joined_price_and_question_requires_agreement_on_one_item(self):
        question = 'how much was each map?'
        prompt = 'I bought two guides and three maps for $21. If each guide was $6, ' + question
        readings = [('whole', {'task':'INDIVIDUAL_PURCHASE_PRICE', 'goal':'Find the cost of each map'}),
                    ('last', {'output':'OTHER_REQUEST', 'item':'map'})]
        with TemporaryDirectory() as folder, patch('moc_receipt_role_teacher.call') as teacher:
            for result, item, expected in [('PRICE_FOR_ONE', 'map', True),
                                           ('PRICE_FOR_ONE', 'each map', True),
                                           ('PRICE_FOR_ONE', 'each guide', False),
                                           ('PRICE_FOR_ONE', 'all maps', False),
                                           ('PRICE_FOR_GROUP', 'map', False)]:
                teacher.side_effect = readings + [('part', {'output':result, 'item':item})]
                self.assertEqual(nominated(Path(folder), prompt), expected)
                self.assertEqual(teacher.call_args.args[3], question)
            # A conflicting item, monetary question, or group veto stops the third vote.
            for end in ['which guide?', 'was each map $8?', 'what, if anything, was the map?']:
                teacher.side_effect = readings
                self.assertFalse(nominated(Path(folder), prompt.replace(question, end)))
            teacher.side_effect = [readings[0], ('last', {'output':'PRICE_FOR_GROUP', 'item':'map'})]
            self.assertFalse(nominated(Path(folder), prompt))

    def test_item_phrase_requires_same_object_in_the_selected_clause(self):
        prompt='I took two boxes of tea. One mug cost $7.'
        region=sentence(prompt,quoted(prompt,'two'))
        self.assertEqual(noun(prompt,'tea box',region)['text'],'boxes of tea')
        self.assertIsNone(noun(prompt,'coffee box',region))
        self.assertIsNone(noun(prompt,'mug',region))

    def test_abbreviation_is_a_proposal_and_ambiguous_heads_are_rejected(self):
        def record(qty, use, key):
            return {'quantity':{'text':qty},key:{'text':use}}
        items={'known':record('seed packets','packets','unit_price'),'unknown':record('wood boxes','wood boxes','goal')}
        ref,=matching_heads(items)
        self.assertEqual(ref,{'source':'seed packets','target':'packets','relation':'unique_head','kind':'known'})
        items['unknown']=record('drink packets','drink packets','goal')
        with self.assertRaisesRegex(ValueError,'unique quantity'):
            matching_heads(items)
        q='The packets were sold separately.'
        self.assertEqual(literal_referent(q,'seed packets',{'start':0,'text':q})['text'],'packets')
        q='Packets and packets both appear in this statement.'
        self.assertIsNone(literal_referent(q,'seed packets',{'start':0,'text':q}))

    def test_conflicting_owner_repairs_constrain_the_teacher_to_the_actual_number(self):
        q='I paid $40 for four cups and two bowls. Each bowl cost $8. What did each cup cost?'
        obs=dict(prompt=q,source_id='example',teacher_id='test',cents=600,receipts=['ordinary'],
                 ports=dict(total='$40',known_quantity='two',known_unit_price='$8',unknown_quantity='four'),
                 quotes=dict(total='$40',known_quantity='four cups and two bowls',unknown_quantity='four cups',
                             known_unit_price='$8',goal='What did each cup cost?'),
                 items=dict(known_count_item='cups',known_price_item='bowls',
                            target_count_item='cups',target_goal_item='cups'))
        def pick(folder,name,instruction,prompt,schema):
            choices=schema['properties']['owner']['enum']
            correct='bowls' if '[two]' in prompt else 'cups'
            self.assertEqual(choices,[correct,'OTHER'])
            return name,{'owner':correct}
        with TemporaryDirectory() as d, patch('moc_receipt_role_teacher.call',side_effect=pick):
            out=repair_item_ownership(Path(d),obs)
        self.assertEqual(out['items']['known_count_item'],'bowls')
        self.assertEqual(obs['items']['known_count_item'],'cups')
        self.assertIn('repair-known_quantity',out['receipts'])

    def test_scope_key_varies_values_preserving_complete_source(self):
        q='This delivery cost $59. Three mugs were $7 each. The other two were flasks. What did one flask cost?'
        # “one” in the goal is an incidental numeral; this reader asks the teacher to handle the greater arity.
        self.assertIsNone(frame(q))
        q=q.replace('one flask','each flask')
        alt=q.replace('$59','$73.50').replace('Three','Five')
        self.assertEqual(frame(q)[0],frame(alt)[0]);self.assertEqual(frame(alt)[1][0][2],Fraction(147,2))
        for changed in (q+' Include a fuel charge.',q.replace('each.','as a bundle.'),q.replace('delivery','merchandise')):
            self.assertNotEqual(frame(q)[0],frame(changed)[0])

    def test_replies_bind_only_to_the_active_question_or_exact_learned_option(self):
        pending={'kind':'scope','source':'x','options':['it only covers transport']}
        self.assertEqual(selected_reply(pending,'it only covers transport')['choice'],'exclude')
        self.assertIsNone(selected_reply(pending,'no, actually I am not sure'))
        self.assertIsNone(selected_reply(pending,'$58'))
        self.assertIsNone(selected_reply(None,'yes'))
        self.assertEqual(selected_reply({'kind':'goods_total'},'$61.25')['amount'],'61.25')
        self.assertIsNone(selected_reply({'kind':'goods_total'},'it was $61 or $65'))

    def test_missing_total_asks_without_replaying_the_source_counts(self):
        self.assertEqual(generic_followup('What was the merchandise total or the cost for three bags and six mugs?'),
                         'What was the merchandise total?')
        self.assertEqual(generic_followup('What did the goods cost?'),'What did the goods cost?')

    def test_a_merely_hypothetical_fee_never_qualifies_as_clarification(self):
        q='I paid $59. Three mugs were $7 each. The other two were flasks. What was each flask worth?'
        with TemporaryDirectory() as folder, patch('moc_receipt_role_teacher.call') as teacher:
            with self.assertRaisesRegex(ValueError,'No confirmed ambiguous'):
                teaching_examples(Path(folder),{'prompt':q,'ports':{'total':'$59'},'cents':None},
                    {'finish':'eos','judgment':{'account_b':'NOT_ESTABLISHED','scope_quote':'I paid $59.'}})
            teacher.assert_not_called()
