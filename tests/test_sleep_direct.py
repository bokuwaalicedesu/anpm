from dataclasses import replace
from fractions import Fraction
from pathlib import Path
import sys
import tarfile
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"scripts"))
from moc_dendrite_numeric import NumericalRequest
from moc_native_arena import NativeArena, NativeRangeError
from moc_numeric_desktop import AMOUNT_EXAMPLE, EXAMPLE, bind_parts, evaluate_known, schedule, sections
from moc_ram import RamAdmissions
from moc_sleep import candidates, discover, load_roots, pack
from moc_sleep_direct import DirectImage


class DirectPackedTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp=tempfile.TemporaryDirectory()
        cls.path=Path(cls.temp.name)
        with tarfile.open(ROOT/"docs/experiments/2026-12-12-oven-retail-probe/execution-seed.tar.gz") as archive:
            archive.extractall(cls.path,filter="data")
        cls.store=RamAdmissions(cls.path)
        cls.roots=load_roots(cls.path)
        cls.groups=discover(cls.roots)
        cls.image_bytes=pack(cls.roots,cls.groups,cls.groups,True)[0]

    @classmethod
    def tearDownClass(cls):
        cls.temp.cleanup()

    def test_logical_identity_every_layout_and_root(self):
        for names,nested in candidates(self.groups):
            image=DirectImage(pack(self.roots,self.groups,names,nested)[0])
            self.assertIsNone(image.lookup_execution_id(bytes(32)))
            for root in self.roots:
                ordinary=self.store.lookup_execution(root.contract)
                direct=image.lookup_execution_id(root.key)
                self.assertEqual(direct["program"],ordinary["program"])
                if "graph" in ordinary:
                    self.assertEqual(list(direct["graph"]["nodes"]),ordinary["graph"]["nodes"])
                    self.assertEqual(direct["graph"]["output"],ordinary["graph"]["output"])

    def test_controls_and_transfers_preserve_full_trace(self):
        image=DirectImage(self.image_bytes)
        for prompt in (EXAMPLE,AMOUNT_EXAMPLE):
            req=NumericalRequest(self.store)
            parts=bind_parts(sections(prompt),self.store)
            local=bind_parts(sections(prompt),image)
            order=schedule(parts,req)
            paths=[parts[i] for i in order]
            direct=[local[i] for i in order]
            resolved=[l for group in req.by_target.values() for l in group]
            for equality in ("same","unit","rate","base"):
                inp=[p[0].copy() for p in paths]
                if equality!="same":
                    inp[-1][equality]={"unit":"kg","rate":"3","base":"719"}[equality]
                old=NativeArena().prepare(paths,resolved).run(inp)
                new=image.prepare([(b,c,g) for b,(_,c,g) in zip(inp,direct)],req.by_target,self.path)
                self.assertEqual(new.run(),old)
                self.assertGreater(new.descents.value,0)
                self.assertGreater(new.clock_runs(3),0)
                self.assertGreater(new.buffer_bytes(),0)
            link=next(l for l in resolved if l.parent==new.ids[0] and l.target==new.ids[-1])
            _,c,g=direct[0]; _,d,h=direct[-1]
            self.assertIsNotNone(image.ports(link,c,g,d,h))
            self.assertIsNone(image.ports(replace(link,input_type="fee"),c,g,d,h))
            self.assertIsNone(image.ports(replace(link,role=link.role[:-2]+"xx"),c,g,d,h))
            self.assertIsNone(image.ports(link,d,g,c,h))

    def test_rational_range_and_pinned_close(self):
        for root in self.roots:
            if not root.pattern:
                continue
            im=DirectImage(self.image_bytes)
            orig=self.store.lookup_execution(root.contract)["graph"]
            current=im.lookup_execution(root.contract)["graph"]
            usd=root.contract["domain"]=="purchase_adjustment"
            key="parameter" if usd else "rate"
            for x,y in [(0,0),(207,100),(Fraction(45,2),Fraction(1,3)),(2**62,199)]:
                b={"base":x,key:y,"unit":"USD" if usd else "litres"}
                old=NativeArena().prepare([(b,root.contract,orig)],[])
                direct=im.prepare([(b,root.contract,current)],{},self.path)
                try:
                    desired=old.run([b])
                except NativeRangeError:
                    with self.assertRaises(NativeRangeError):
                        direct.run()
                else:
                    self.assertEqual(direct.run(),desired)
            b={"base":3,key:2,"unit":"USD" if usd else "litres"}
            pinned=im.prepare([(b,root.contract,current)],{},self.path)
            desired=NativeArena().prepare([(b,root.contract,orig)],[]).run([b])
            im.close()
            im.close()
            self.assertEqual(pinned.run(),desired)
            self.assertEqual(list(current["nodes"]),orig["nodes"])
            with self.assertRaises(ValueError):
                im.lookup_execution(root.contract)

    def test_public_range_fallback_and_mixed_graph_reference(self):
        from moc_sleep_dispatch import DirectStore
        store=DirectStore(self.path,self.image_bytes,canonical=self.store)
        questions=sections(AMOUNT_EXAMPLE)
        old=bind_parts(questions,self.store)
        direct=bind_parts(questions,store)
        numbers=[1,2]
        for parts in (old,direct):
            parts[0][0]["base"]=str(2**70)
        expected=evaluate_known(questions,old,numbers,self.store,"python")
        for mode in ("python","auto"):
            new=evaluate_known(questions,direct,numbers,store,mode)
            self.assertEqual(new["answers"],expected["answers"])
            self.assertEqual(new["numeric_transfers"],expected["numeric_transfers"])
            if mode=="auto":
                self.assertEqual(new["numeric_backend"],"Python reference")
        mixed=[bind_parts(questions,store)[0],bind_parts(questions,self.store)[1]]
        new=evaluate_known(questions,mixed,numbers,store,"native")
        ref=evaluate_known(questions,bind_parts(questions,self.store),numbers,self.store,"native")
        self.assertEqual(new["visits"],ref["visits"])
        self.assertEqual(new["numeric_transfers"],ref["numeric_transfers"])

    def test_invalid_image_rejected(self):
        for blob in (b"", self.image_bytes[:8], bytes.fromhex("ffffffffffffffff")):
            with self.subTest(size=len(blob)), self.assertRaises(ValueError):
                DirectImage(blob)
