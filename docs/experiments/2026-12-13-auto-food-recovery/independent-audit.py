"""Independent, teacher-blocked review after the training run. Never enqueues lessons."""
from pathlib import Path
import json
from unittest.mock import patch
from moc_client import ask_moc
from moc_conversation import InventoryConversation

cases = (
    ("What part does the calcium in milk play in building bone tissue?", ("milk", "calcium", "hydroxyapatite", "bones")),
    ("I ate some bread. What happens to its starch and where do the resulting sugars get absorbed?", ("bread", "starch", "simple sugars", "small intestine")),
    ("I ate some yogurt. Where do the resulting sugars get absorbed after starch digestion?", ()),
    ("Does calcium from cheese cure a bone fracture?", ()),
    ("Where in the body do the simple sugars from digesting pasta starch end up being absorbed?", ("pasta", "starch", "simple sugars", "small intestine")),
    ("How does the calcium supplied by cheese contribute to the mineral structure of bones?", ("cheese", "calcium", "hydroxyapatite", "bones")),
)
class Blocked(BaseException):
    pass

results=[]
for prompt, target in cases:
    with patch("moc_client.native_control", side_effect=Blocked()):
        try:
            observation=ask_moc(prompt, grounded=True, save=False, conversation=InventoryConversation())
            path=(observation.get("food_science",{}).get("paths") or [[]])[0]
            observed=tuple([path[0]["start"]]+[e["end"] for e in path]) if path else ()
            row=dict(route=observation["route"], observed=observed, correct=bool(target) and observed==target,
                     answer=observation["answer"], teacher_positions=observation["prompt_rows"]+observation["decode_rows"])
        except Blocked:
            row=dict(route="defer",correct=not target,teacher_attempt_blocked=True)
    results.append(dict(prompt=prompt,target=target,**row))
dest=Path(__file__).parent/"independent-audit.json"
dest.write_text(json.dumps(results,indent=2)+"\n")
print([(r["route"],r["correct"]) for r in results])
