"""Publish the targeted buyer experiment as its own post-exam study."""
import sys
from json import loads
from publish import COHORTS, HERE, ROOT, NAMES, make_study, metric, add_group, add_memory, write

NAMES["prospective"] = "Opened eight"
NAMES["second"] = "Four held out"


def main(label):
    study=make_study("Purchases · Does learning buyer categories help?",
        "Use another four sealed purchases to test the new buyer reader after the first exam was opened.",
        ["Earlier buyer reader","After buyer teaching"])
    groups = ("second", *COHORTS)
    summary = {group:add_group(study, HERE, group, {}, "final", label) for group in groups}
    def correct(group,run):
        return summary[group][run]["prices"]["correct"]
    original=correct("prospective",label)
    before,after=correct("second","final"),correct("second",label)
    controls=sum(v[label]["controls"]["correct"] for v in summary.values())
    study["metrics"].append(metric("All changed conditions",f"{controls}/48",
        "36 earlier controls, eight from the first opening, and four new controls."))
    add_memory(study, ROOT/"types"/"memory.json")
    approved = loads((ROOT/"types/guarded.json").read_bytes())
    first = loads((ROOT/"teaching/linked.json").read_bytes())
    study["metrics"].append(metric("Compressed reader generation",
        f"{first['qualification']['raw_bytes']:,} B → {approved['qualification']['raw_bytes']:,} B",
        "Each active compressed reader. Older generations remain separately stored."))
    study["metrics"].append(metric("Recognized buyer categories",", ".join(c["name"] for c in approved["classes"]),
        "A licensed purchase action and a verified noun category are both required. Category membership is supplied by WordNet."))
    study["pairs"].sort(key=lambda v: not (v["id"].startswith("R") and len(v["id"])==3 and v["candidate"]["grade"]=="Price + roles"))
    study["cases"].sort(key=lambda v: v["details"]["case_id"]!=study["pairs"][0]["id"])
    study["overview"]=dict(
        purpose="After finding unfamiliar buyer references in the first exam, test whether the revised reader can recognize buyers in new purchases.",
        architecture="The reader checks a prospective buyer’s grammatical role and noun category before binding a complete transaction. The price calculation is shared.",
        baseline="The four earlier purchase lessons have been admitted. The initial independent score was 5/8.",
        candidate="The new buyer reader. Its candidacy was frozen before the four targeted questions were opened.",
        method="Test four fresh purchases and changed scope alongside all 86 earlier requests. Require exact owners, amounts, requested outputs and source offsets.",
        result=f"The four new questions went from {before}/4 to {after}/4. The opened eight went from 5/8 to {original}/8. {controls}/48 changed conditions were protected.",
        limits="Only the four new questions were held out from this round. Findings from reusing the first exam measure recovery on opened questions.")
    study["method"]=[
        dict(label="First sealed exam", value="The preceding experiment measured all eight before and after the four targeted lessons."),
        dict(label="Buyer categories",value="Where a new category is used, the Cases tab gives the original subject text, category and supporting evidence."),
        dict(label="Controls",value="A missing price for the relevant buyer, a different counting basis and a partial purchase require protection."),
    ]
    write(HERE/(label+"-scores.json"),summary)
    write(HERE/"desktop-study.json",study)
    print(study["overview"]["result"])


if __name__=="__main__":
    main(sys.argv[1])
