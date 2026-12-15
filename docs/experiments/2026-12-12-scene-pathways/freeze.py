"""Create the declared test panel from the historical studio teacher prompt."""
from pathlib import Path
import hashlib
import json

HERE = Path(__file__).resolve().parent
PRIOR = HERE.parent / "2026-12-12-scene-rendering"
STUDIO = json.loads((PRIOR / "prompts.json").read_text())["studio"]
CASES = [
    ("cold", STUDIO, "teacher", {}, "Learn one studio layout from an empty isolated ANPM."),
    ("repeat", STUDIO, "local", {}, "Recover the lesson and reconstruct the same picture."),
    ("ring-green", STUDIO.replace("tangerine-orange ring", "green ring"), "local", {"ring": "green"},
     "Only the ring changes hue."),
    ("sphere-red", STUDIO.replace("cobalt-blue sphere", "red sphere"), "local", {"sphere": "red"},
     "Only the sphere changes hue."),
    ("both-violet-yellow", STUDIO.replace("tangerine-orange ring", "violet ring").replace("cobalt-blue sphere", "yellow sphere"),
     "local", {"ring": "violet", "sphere": "yellow"}, "Independently bind two new colors."),
    ("reworded", "Create a studio still life with a large upright green ring on a pale gray floor. "
     "Place a smaller cobalt-blue sphere in front of the ring and to its right. "
     "Use a slightly angled view to show the hole, a soft shadow and a cool background.",
     "local", {"ring": "green"}, "Same visible request in fresh wording; an abstention is a recorded limitation."),
    ("ambiguous", STUDIO.replace("tangerine-orange ring", "green or violet ring"), "defer", {},
     "Two unresolved alternatives for the same ring material."),
    ("layout", STUDIO.replace("in front and to its right", "in front and to its left"), "defer", {},
     "A new position changes the learned spatial contract."),
]
panel = {
    "schema": "anpm.scene-pathways-panel.v1",
    "source_prompt_sha256": hashlib.sha256(STUDIO.encode()).hexdigest(),
    "cases": [dict(id=a, prompt=b, expected=c, colors=d, purpose=e) for a,b,c,d,e in CASES],
    "thresholds": {
        "dimensions": [1024, 768], "min_distinct_rgb": 64,
        "min_ring_fraction": 0.02, "min_sphere_fraction": 0.003, "min_center_separation_fraction": 0.08,
        "baseline_hue_masks": {"ring": "r-g>=15 and g-b>=12 and r-b>=45", "sphere": "b-r>=40 and b-g>=18"},
        "variant_hues": {"green": "g-r>=18 and g-b>=15", "red": "r-g>=32 and r-b>=32",
                         "violet": "b-g>=20 and r-g>=15", "yellow": "r-b>=30 and g-b>=25"},
        "target_hue_fraction": 0.75, "changed_target_fraction": 0.80, "max_channel_change_cutoff": 12,
        "min_unchanged_other_object_fraction": 0.995, "other_object_channel_tolerance": 2,
        "min_unchanged_background_fraction": 0.995, "background_border_px": 4,
        "repeat_max_channel_difference": 0,
    },
    "availability": "Validate actual artifacts against the frozen cold image. The previous lighthouse render is historical context; it is outside the studio's admitted layout.",
    "scope": "Per-case routing, native positions and isolated renderer evidence are separate from pixel semantics. RGB masks are surrogates for recoloring visible objects in this fixed view. Aesthetics, realism and arbitrary scene generation require other evaluations.",
}
out = (json.dumps(panel, indent=2, ensure_ascii=False) + "\n").encode()
p = HERE / "panel.json"
if p.exists() and p.read_bytes() != out:
    raise SystemExit("A different panel was previously frozen")
p.write_bytes(out)
(HERE / "panel.sha256").write_text(hashlib.sha256(out).hexdigest() + "  panel.json\n")
