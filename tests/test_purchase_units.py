"""Regressions for teacher-qualified amounts, adjacent roles and split unit owners."""
import unittest

from moc_purchase_roles import Reader
from moc_receipt_algebra import encode


def reader(**options):
    program=("divide",("subtract",("v3",),("multiply",("v0",),("v2",))),("v1",))
    model = dict(
        code=encode(program).hex(), graph_key={"name":"unit-test"}, relations=[],
        operand_order=["known_quantity","unknown_quantity","known_unit_price","total"],
        denominations={"cent":100,"dollar":1}, container_links=[["of"]],
        item_inflections={"loaves":"loaf"},
        sentences=[
            ["A",False,["@Sbuyer","paid","$","@T","for","@Q0","@I0","and","@Q1","@I1"]],
            ["B",False,["@C","is","$","@P","a","@E"]],
            ["C",False,["a","@C","is","$","@P"]],
            ["D",False,["each","@C","costs","$","@P"]],
            ["E",True,["price","of","one","@D"]],
            ["F",True,["if","a","@C","is","$","@P",",","request","a","@D"]],
        ],
        fact_chart=True, qualified_subclauses=True
    )
    return Reader(model | options)


class TestReceiptUnits(unittest.TestCase):
    def test_offline_amounts_preserve_original_distinct_spans(self):
        model=reader()
        text="Mary paid forty-two dollars for twenty-one bowls and twenty-one cups."
        a,b,c=model.measures(text)
        self.assertEqual(a[0],"money")
        self.assertEqual([a[1]["value"],b[1]["value"],c[1]["value"]],["42.00",21,21])
        self.assertNotEqual(b[1]["start"],c[1]["start"])
        for _,span in (a,b,c):
            self.assertEqual(text[span["start"]:span["end"]],span["text"])
        self.assertFalse(any(k=="money" for k,_ in reader(denominations={}).measures(text)))

    def test_currency_scaling_is_not_singular_count_promotion(self):
        prompt="Casey paid four dollars for five apples and two buns. Each apple costs sixty cents. Price of one bun?"
        cents,proof=reader().read(prompt)
        self.assertEqual(cents,50)
        self.assertEqual(proof["ports"]["known_unit_price"]["value"],"0.60")
        self.assertEqual(proof["ports"]["known_unit_price"]["text"],"sixty cents")
        for quote in ("sixty","sixty pennies","0.10 cent","sixty cents off","$60 cents"):
            with self.subTest(quote=quote):
                self.assertIsNone(reader().read(prompt.replace("sixty cents",quote)))

    def test_two_piece_price_requires_both_the_content_and_measure(self):
        prompt="Ava paid $17 for three jars of jam and two spoons. Jam is $5 a jar. Price of one spoon?"
        amount,binding=reader().read(prompt)
        self.assertEqual(amount,100)
        self.assertEqual(binding['price_unit']['text'],'jar')
        self.assertEqual(binding['items']['known']['unit_price']['text'],'Jam')
        for replacement in ("Jam is $5 a cup","Sauce is $5 a jar","Each jam costs $5"):
            with self.subTest(replacement=replacement):
                self.assertIsNone(reader().read(prompt.replace("Jam is $5 a jar",replacement)))
        self.assertIsNone(reader(container_links=[]).read(prompt))

    def test_condition_requires_a_complete_individually_priced_predicate(self):
        prompt="Sasha paid $15 for three pans and two pots. If each pan costs $3, price of one pot?"
        self.assertEqual(reader().read(prompt)[0],300)
        self.assertIsNone(reader(qualified_subclauses=False).read(prompt))
        for edit in (prompt.replace("If","Unless"),prompt.replace("each pan","both pans"),
                     prompt.replace("one pot","both pots"),prompt+" Exclude one pan."):
            self.assertIsNone(reader().read(edit))

    def test_irregular_inflection_is_limited_to_its_signed_item(self):
        prompt="Luca paid $28 for two loaves and two jars. A loaf is $5. Price of one jar?"
        self.assertEqual(reader().read(prompt)[0],900)
        self.assertIsNone(reader(item_inflections={}).read(prompt))
        self.assertFalse(reader().compatible_item("leaves","leaf"))
