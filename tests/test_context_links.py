from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from moc_context_links import contract_id, inventory, remember, resolve
from moc_memory import Projection, Record


class ContextLinksTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name)
        self.parent = {"domain":"oven","format":"readout"}
        self.target = {"domain":"temperature","format":"fahrenheit"}
        self.fields = self.parent, "reading", self.target, "celsius", "fahrenheit"

    def test_persistent_link_is_directional_idempotent_and_fails_closed(self):
        self.assertFalse(resolve(self.path,*self.fields))
        with ThreadPoolExecutor(4) as pool:
            links = list(pool.map(lambda _: remember(self.path,*self.fields), range(8)))
        self.assertEqual(inventory(self.path), ([links[0]], []))
        self.assertTrue(resolve(self.path,*self.fields))
        self.assertFalse(resolve(self.path,self.target,"reading",self.parent,"fahrenheit","celsius"))
        self.assertFalse(resolve(self.path,self.parent,"reading",self.target,"fahrenheit","fahrenheit"))
        f, = (self.path/"context-links").glob("*.acl")
        f.write_bytes(f.read_bytes()[:-1])
        self.assertFalse(resolve(self.path,*self.fields))
        self.assertEqual(len(inventory(self.path)[1]),1)
        with self.assertRaises(ValueError):
            remember(self.path,*self.fields)

    def test_graph_draws_certified_links_only_for_matching_records(self):
        parent = Record(self.parent,["read_ocr"],{})
        target = Record(self.target,["convert"],{})
        link = remember(self.path,*self.fields)
        edge = (contract_id(self.parent),contract_id(self.target),"Calls Reading")
        self.assertIn(edge,Projection([target,parent],[link]).edges)
        self.assertNotIn(edge,Projection([parent],[link]).edges)
        self.assertNotIn(edge,Projection([target,parent]).edges)
