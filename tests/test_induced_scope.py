"""Local scope checks use invented labels and require no teacher or test corpus."""
import unittest

from moc_induced_scope import validate_scope


class InducedScope(unittest.TestCase):
    def test_supported_quantity_and_order_clauses(self):
        fixtures = [
            ("Each tray holds six pins. Every order includes four bonus pins.", "six pins","four bonus pins"),
            ("Each tray holds six pins, and add four free pins once per order.", "six pins","four free pins"),
            ("An order gets four extra pins; a tray consists of six regular pins.", "six regular pins","four extra pins"),
            ("Twenty-one rods per kit, plus two extra rods per purchase.", "Twenty-one rods","two extra rods"),
            ("For each package, pack eight pegs. Once per order, add two additional pegs.", "eight pegs","two additional pegs"),
            ("The named container is a bundle of four wires. Each order gets a bonus of three wires.", "four wires","three wires"),
            ("A dax contains five shapes.", "five shapes",""),
            ("A driss is a basket of four pale clips.", "four pale clips",""),
            ("A vum denotes a canister of nine marbles.", "nine marbles",""),
            ("Five buttons in each packet.", "Five buttons",""),
        ]
        for source,unit,order in fixtures:
            with self.subTest(source=source):
                self.assertIsNone(validate_scope(source,unit,order))

    def test_identical_counts_and_distinct_nouns_do_not_bypass_ownership(self):
        cases=[
            ("Each tray holds six pins. Every order gets four bonus pins.", "four bonus pins","six pins"),
            ("Every order gets four bonus nuts and each tray holds six long pins.", "four bonus nuts","six long pins"),
            ("Per bag there are three green beads, plus three white beads per order.", "three white beads","three green beads"),
            ("Each bundle has two rods. Include one bonus peg in each bundle.", "two rods","one bonus peg"),
            ("A bundle has two rods. Orders are busy. Give three pegs.", "two rods","three pegs"),
            ("A bundle has two rods. Each order contains seven rods.", "two rods","seven rods"),
            ("Two rods exist. Add three pegs once per order.", "Two rods","three pegs"),
            ("Each bag holds three bolts. Ship three bolts per order.", "three bolts","three bolts"),
            ("Each crate is empty and the warehouse holds five rods.", "five rods",""),
            ("A driss is a photograph of four pale clips.", "four pale clips",""),
            ("A driss is a diagram of four pale clips.", "four pale clips",""),
            ("A driss is a discount of four cents.", "four cents",""),
            ("Per day a shipment has three pegs.", "three pegs",""),
        ]
        for args in cases:
            with self.subTest(args=args), self.assertRaises(ValueError):
                validate_scope(*args)

    def test_negative_or_conditional_order_scope(self):
        for text in ("remove three pins", "deduct three pins", "subtract three pins", "leave out three pins",
                     "supply −3 pins", "supply -3 pins", "supply +3 pins", "supply three fewer pins",
                     "add three pins unless it rains", "add three pins if it rains", "never add three pins"):
            source=f"Each tray holds six pins. Per order, {text}."
            quote=next((p for p in ("three fewer pins","three pins","3 pins") if p in source),"three pins")
            with self.subTest(source=source), self.assertRaises(ValueError):
                validate_scope(source,"six pins",quote)

    def test_five_additional_counterexamples(self):
        cases = [
            ("A pum is a sketch of nine pins.", "nine pins", ""),
            ("A vek is a warranty of nine months.", "nine months", ""),
            ("Each parcel has five clips. Three extra tags arrive per buyer.", "five clips", "Three extra tags"),
            ("Each crate holds six bearings. Deduct two extra bearings per order.", "six bearings", "two extra bearings"),
            ("Each crate is empty whereas the warehouse holds seven bearings.", "seven bearings", ""),
        ]
        for example in cases:
            with self.subTest(example=example), self.assertRaises(ValueError):
                validate_scope(*example)

    def test_literal_span_limits(self):
        source="A tray contains fourteen pins."
        for quote in ("four", "teen pins", "Fourteen pins", "fourteen pins.", "", "x"*520):
            with self.subTest(quote=quote), self.assertRaises(ValueError):
                validate_scope(source,quote,"")
