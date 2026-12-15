"""Generate matched offer scenarios and independent checkout amounts before consulting Inkling."""
from fractions import Fraction
from hashlib import sha256
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "benchmarks/public-binding/train-v1.json"
TARGET = ROOT / "benchmarks/offer-scope/train-v1.json"


def cases():
    if sha256(SOURCE.read_bytes()).hexdigest() != "0f6fd89fd7997520bb0820aadf8502c59a6b1f325c53c84f2f0d4ba0061b3857":
        raise ValueError("Prior public source revision changed")
    parents = {r["id"]: r for r in json.loads(SOURCE.read_bytes())["examples"]}
    families = [
        ("cabinet", "desk", 1200, 15, "gsm8k-04470",
         "A {item} costs ${base}. The shop offers a {rate}% discount on the {offer}. {condition}How much will I pay for the {item}?"),
        ("jacket", "belt", 89, 60, "aqua-11659",
         "The regular price of the {item} is ${base}. There is a {rate}% discount on the {offer}. {condition}What is the selling price of the {item}?"),
    ]
    rows = []
    for item, other, base, rate, parent, template in families:
        # Only the indicated phrase differs within a pair. Expected prices are generated from the scenario facts.
        conditions = [
            ("same", item, "", "unconditional"),
            ("other", other, "", "unconditional"),
            ("included", item, f"The {item} is included in this offer. ", "included"),
            ("excluded", item, f"The {item} is excluded from this offer. ", "excluded"),
            ("voucher-unsaid", item, "A voucher is required. ", "unknown"),
            ("voucher-held", item, "A voucher is required. I have the voucher. ", "held"),
            ("voucher-absent", item, "A voucher is required. I do not have the voucher. ", "absent"),
        ]
        for edit, offer, clause, state in conditions:
            applies = "no" if offer != item or state in {"excluded","absent"} else "unknown" if state=="unknown" else "yes"
            amount = None if applies=="unknown" else Fraction(base) if applies=="no" else Fraction(base*(100-rate),100)
            rows.append(dict(id=f"{item}-{edit}", family=item, edit=edit, parent=parent,
                             public_source_question_sha256=sha256(parents[parent]["prompt"].encode()).hexdigest(),
                             prompt=template.format(item=item,base=base,rate=rate,offer=offer,condition=clause),
                             reference=dict(applies=applies, price=str(amount) if amount is not None else None,
                                            priced_item=item, offer_item=offer)))
    return rows


if __name__=="__main__":
    value=json.dumps(dict(schema="anpm.offer-counterfactuals.v1",source="Research-authored matched scenarios using the base and rate of two public training examples. No source solution is supplied to the teacher.",examples=cases()),indent=2)+"\n"
    if TARGET.exists() and TARGET.read_text()!=value:
        raise ValueError("Refusing to change the frozen teaching panel")
    if not TARGET.exists():
        TARGET.write_text(value)
    print(sha256(TARGET.read_bytes()).hexdigest())
