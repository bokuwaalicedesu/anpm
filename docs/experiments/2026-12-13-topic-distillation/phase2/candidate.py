"""Inspect the numerical fit without registering a rejected lesson."""
from moc_induced_program import describe, evaluate, synthesize
from moc_induced_teaching import CHALLENGE_INPUTS, DEMO_INPUTS

from pilot import HERE, save
import json


def inspect(folder):
    def read(name):
        return json.loads((folder/(name+".json")).read_bytes())
    demo, challenge=read("demonstrations")["structured"],read("challenges")["structured"]
    program, search=synthesize([(i,demo[f"value_{i}"]) for i in DEMO_INPUTS],
                               [(i,challenge[f"value_{i}"]) for i in CHALLENGE_INPUTS],minimum=1,maximum=64)
    actual=[evaluate(program,x) for x in range(1,65)]
    expected=[5*x+2 for x in range(1,65)]
    return dict(operation=describe(program),code_hex=program.hex(),bytes=len(program),
                checks=sum(v==w for v,w in zip(actual,expected,strict=True)),count=len(expected),actual=actual,
                search=search,admission=read("result"),source=read("source-audit")["structured"])


if __name__=="__main__":
    pairs=(("pilot-store","inkling-topic-kelvo-initial"),("repair-store","inkling-topic-kelvo-source-repair"))
    reports=[inspect(HERE/store/"example-induction-v1"/"jobs"/key) for store,key in pairs]
    save(HERE/"candidate-diagnostic.json",dict(method="Post hoc synthesis of teacher observations, independently scored against the frozen formula. No graph was published by this diagnostic.",fits=reports))
    print([(r["code_hex"],r["checks"],r["count"],r["admission"]["status"]) for r in reports])
