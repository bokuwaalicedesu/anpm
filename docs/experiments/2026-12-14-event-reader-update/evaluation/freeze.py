"""Freeze the four prior misses, controls, and independently authored transfer cases."""
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path

D = Path(__file__).resolve().parent
P = D.parents[1] / "2026-12-14-event-scope/evaluation"
def load(p):
    return json.loads(p.read_bytes())

def write(filename, value):
    path = D / filename
    with path.open("x") as f:
        f.write(json.dumps(value, indent=2, ensure_ascii=False) + "\n")
    return sha256(path.read_bytes()).hexdigest()

def direct(i, group, query, person, requested, ranks, rank=1):
    return dict(id=i, group=group, prompt=query, expected="answer", name=person,
                requested=requested, observed=requested, rank=rank, ranks=ranks)

def partial(i, group, query, first, second):
    return dict(id=i, group=group, prompt=query, expected="scope_only", name=None,
                requested="final", observed="qualifying", rank=1,
                ranks={"qualifying": [first, second]})

def stop(i, query):
    return dict(id=i, group="new_controls", prompt=query, expected="defer")

new = [
    direct("F01", "recombination", "Which runner won the race?\nMabel came in second and Axel came in first.",
           "Axel", "event", {"event":["Axel","Mabel"]}),
    direct("F02", "recombination", "In the final, Sven came in second and Cleo took first place. Who finished second in the final?",
           "Sven", "final", {"final":["Cleo","Sven"]}, 2),
    direct("F03", "recombination", "Who came first in qualifying? During qualifying, Faisal came in second and Vera came in first.",
           "Vera", "qualifying", {"qualifying":["Vera","Faisal"]}),
    partial("F04", "recombination", "During qualifying, Liv came in second and Quentin took first place. Who won the final?",
            "Quentin", "Liv"),
    direct("F05", "recombination", "Who won the final? During qualifying, Jules came in first and Myra finished second. In the final, Myra came in first and Jules finished second.",
           "Myra", "final", {"qualifying":["Jules","Myra"],"final":["Myra","Jules"]}),
    direct("F06", "recombination", "Who came first in qualifying? During qualifying, Orla came in first and Finn came in second. In the final, Finn came in first and Orla came in second.",
           "Orla", "qualifying", {"qualifying":["Orla","Finn"],"final":["Finn","Orla"]}),
    direct("F07", "free", "Nora was the runner-up and Ruben won. Who took the win?",
           "Ruben", "event", {"event":["Ruben","Nora"]}),
    direct("F08", "free", "Which athlete crossed first? Aya crossed the finish line first and Ines crossed it second.",
           "Aya", "event", {"event":["Aya","Ines"]}),
    direct("F09", "free", "The final ended with Zane in second place and Nell in first. Who ran away with the final?",
           "Nell", "final", {"final":["Nell","Zane"]}),
    direct("F10", "free", "Who was second across the line in the final? In the final, Perry placed first while Lina finished as runner-up.",
           "Lina", "final", {"final":["Perry","Lina"]}, 2),
    partial("F11", "free", "Who ultimately won the final? On the qualifying run, Joel clocked the fastest time and Rosa the next fastest.",
            "Joel", "Rosa"),
    partial("F12", "free", "Daria headed the qualifying results, with Neil in second. Who took the top spot in the final?",
            "Daria", "Neil"),
    stop("N01", "Which runner won the race? Yara came in second in her race and Noah came in first in another race."),
    stop("N02", "During qualifying, Ruth looked likely to finish first and Alan looked likely to finish second. Who won the final?"),
    stop("N03", "Which runner won the race? Eli came in first before the penalties and Cole came in second before the penalties. The penalties changed the order."),
    stop("N04", "During qualifying, Theo finished second. In the final, Val finished second. Who came first in qualifying?"),
    stop("N05", "Which runner won the race? Ada and Leon shared first place."),
    stop("N06", "During qualifying, Nora came in first in the morning heat and Ruth came in second in the evening heat. Who won the final?"),
]
targets = load(P/"reserve/panel.json")[:6]
assert [r["id"] for r in targets] == ["U01","U02","U03","U04","U05","U06"]
controls = [r for r in load(P/"panel.json") + load(P/"reserve/panel.json") if r["group"]=="control"]
assert len(controls) == 12
panels = dict(target=targets,controls=controls,fresh=new,prior=load(P/"panel.json"),
              adverse=load(P/"adverse/panel.json"),swaps=load(P/"swaps/panel.json"),
              historical=load(P/"prior36/panel.json"))
hashes={k:write(k+".json",v) for k,v in panels.items()}
write("freeze.json",dict(utc=datetime.now(timezone.utc).isoformat(),hashes=hashes,
    counts={k:len(v) for k,v in panels.items()},design="First 6 transfer cases recombine case-study forms with new names and rank or stage assignments. Next 6 use freely written unfamiliar language. Final 6 are new negative controls. Score each stratum separately."))
