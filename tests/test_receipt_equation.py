import unittest
from fractions import Fraction

from moc_receipt_algebra import alternatives,encode,evaluate,rebind,run
from moc_receipt_ports import compile_frame,interpret


class ReceiptEquationTests(unittest.TestCase):
    source=("I need 4 history books and 4 music books. A music book costs $x and a history book costs $3.50. "
            "The total is 40. What is the value of x?")
    work=r"\(4(3.50)+4x=40\)"
    evidence=dict(agreed=True,slots=dict(known=0,missing=1),
                  first=dict(known_quantity="4 history books",missing_quantity="4 music books"))

    def test_equal_counts_need_independent_role_evidence(self):
        both=alternatives(self.work,self.source,"x")
        self.assertEqual(len(both),2)
        self.assertEqual({run(encode(t),[4,4,'3.50',40]) for t in both},{Fraction('6.50')})
        self.assertEqual({run(encode(t),[2,5,'3.00',41]) for t in both},{Fraction(7),Fraction(13)})

    def test_unknown_or_unreferenced_quantities_cannot_enter_a_program(self):
        self.assertEqual(alternatives(r"\(4x*x + 4(3.50)=40\)",self.source,"x"),[])
        self.assertEqual(alternatives(r"\(4(3.50)+4x+1=40\)",self.source,"x"),[])

    def test_quantities_follow_items_when_declarations_exchange_order(self):
        original=next(t for t in alternatives(self.work,self.source,'x') if evaluate(t,[2,5,3,41])==7)
        frame=compile_frame(self.source,self.evidence,encode(original),'x')
        prompt=rebind(self.source,[2,5,3,41])
        swapped=prompt.replace('2 history books and 5 music books','5 music books and 2 history books')
        self.assertEqual(interpret(frame,swapped),700)
        self.assertIsNone(interpret(frame,swapped.replace('5 music books','5 history books')))
        self.assertIsNone(interpret(frame,swapped.replace('The total is','The discounted total is')))
        self.assertIsNone(interpret(frame,rebind(self.source,[2,3,3,11])))
        self.assertIsNone(interpret(frame,rebind(self.source,[2,0,3,11])))
        self.assertIsNone(interpret(frame,rebind(self.source,['2.5',5,2,20])))

    def test_only_the_unknown_item_can_enter_the_named_price_question(self):
        original=next(t for t in alternatives(self.work,self.source,'x') if evaluate(t,[2,5,3,41])==7)
        frame=compile_frame(self.source,self.evidence,encode(original),'x')
        frame.update(original_question='What is the value of x?',head='book',goals=['What does one lantern cost?'])
        self.assertEqual(interpret(frame,self.source.replace(frame['original_question'],'What does one music book cost?')),650)
        self.assertIsNone(interpret(frame,self.source.replace(frame['original_question'],'What does one history book cost?')))
        self.assertIsNone(interpret(frame,self.source.replace(frame['original_question'],'What do all the music books cost?')))
