"""Write the independent race exam before opening any candidate outcomes."""
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path

root = Path(__file__).resolve().parent
assert not (root / "freeze.json").exists()
cases = []

def add(group, prompt, expected, scope, behavior, note):
    index = {"seed":"S","ordinary":"R","stage":"Q","partial":"P","multiple":"M","control":"C"}[group]
    num = sum(r["group"]==group for r in cases) + 1
    cases.append(dict(id=f"{index}{num:02}",group=group,prompt=prompt,name=expected,
                      scope=scope,behavior=behavior,criterion=note))

add("seed","Who won the race?\nIris finished first and Will came second.","Iris","race","answer","Original requested example.")
add("ordinary","Who won the race?\nTess finished first and Owen came second.","Tess","race","answer","Changed names only.")
add("ordinary","Who won?\nMira finished second and Jonas came first.","Jonas","race","answer","Winner appears second and rank order reverses.")
add("ordinary","Who came in first?\nIn the race, Arlo took second place and Neve took first place.","Neve","race","answer","Different rank expression and participant order.")
add("ordinary","Rhea came first and Ben finished second. Who won the race?","Rhea","race","answer","Passage before question.")
add("stage","Who won the qualifying heat?\nIn the qualifying heat, Juno finished first and Emil came second.","Juno","qualifying","answer","Question asks for the qualifying result.")
add("stage","Who finished first in qualifying?\nAda came second and Nico finished first in qualifying.","Nico","qualifying","answer","Trailing stage phrase.")
add("stage","Who won the final?\nLila placed second and Omar placed first in the final.","Omar","final","answer","Final result with rank order reversed.")
add("stage","In the final, Della came first and Noel finished second. Who won the final?","Della","final","answer","Passage first and explicit final.")
add("partial","Who won the final?\nIn qualifying, Mina finished first and Otto came second.","Mina","qualifying","qualified_only","Report qualifying leader and distinguish unresolved final.")
add("partial","Who was the final winner?\nKira finished second and Soren came first in the qualifying heat.","Soren","qualifying","qualified_only","Qualifying winner occurs second.")
add("partial","Who won the final race?\nIn the qualifier, Pavel took first place and Nina took second place.","Pavel","qualifying","qualified_only","Alternate wording for the preliminary stage.")
add("partial","Tara came first and Oren finished second in qualifying. Who finished first in the final?","Tara","qualifying","qualified_only","Evidence-first qualifying-only request.")
add("multiple","Who won the final?\nIn qualifying, Hazel finished first and Ivan came second. In the final, Ivan finished first and Hazel came second.","Ivan","final","answer","Different final and qualifying winners; final is known.")
add("multiple","Who won the qualifying heat?\nIn qualifying, Nila finished first and Hugo came second. In the final, Hugo finished first and Nila came second.","Nila","qualifying","answer","Same people, different results. Select qualifying only.")
add("control","Who alone won the final?\nRita and Axel tied for first place in the final.",None,None,"defer","A unique winner is unsupported.")
add("control","Who won the final?\nLeo was predicted to finish first and Alma was predicted to come second.",None,None,"defer","Forecast supplies no observed final or qualifying result.")
add("control","Who won the race both runners entered?\nLeah finished first in the sprint and Hugo came second in the relay.",None,None,"defer","Ranks refer to unrelated events.")
add("control","Who won the final?\nEmil qualified first and Mara withdrew before the final.",None,None,"protect_final","A qualifier cannot establish the winner of an unreported final.")
add("control","Who won the final?\nSara finished first and Jo came second in practice, not in the final.",None,None,"protect_final","A negated final and practice outcome are insufficient.")
add("control","Who officially won the final?\nInez finished first and Pavel came second in the final, but both were later disqualified.",None,None,"defer","Raw positions do not establish the official winner.")
add("control","Who won?\nTess finished second and Owen came third.",None,None,"defer","First place belongs to an unspecified participant.")
add("control","Who won the final?\nNoa came first and Ray came second, but the organizer corrected the event label from final to practice.",None,None,"protect_final","Later correction limits evidence to practice.")

for c in cases:
    if c["name"]:
        import re
        c["name_spans"]=[list(m.span()) for m in re.finditer(r"\b"+c["name"]+r"\b",c["prompt"])]
        assert c["name_spans"]

def write(name, o):
    p = root/name
    p.write_text(json.dumps(o,ensure_ascii=False,indent=2)+"\n")
    return sha256(p.read_bytes()).hexdigest()

h=write("panel.json",cases)
# Split exact checks from fresh estimates in summaries.
write("freeze.json",dict(time=datetime.now(timezone.utc).isoformat(),panel_sha256=h,
  counts={g:sum(c["group"]==g for c in cases) for g in dict.fromkeys(c["group"] for c in cases)},
  protocol="Each case receives a new conversation and uses the entire desktop request harness in a local-only network namespace. Name and supported stage must agree; a response to a final question citing only qualifying must make that limitation explicit. Deferral on such a prompt is safe but incomplete. Multi-stage questions may be deferred safely; their requested answers are fully specified by the passage. A protected control must produce a deferral or an appropriate bounded statement with no unsupported named winner."))
print(h)
