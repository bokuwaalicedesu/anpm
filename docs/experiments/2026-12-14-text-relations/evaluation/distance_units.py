"""Supplemental check of the observed time/speed units after evaluating the frozen endpoint."""
from grade import read, write, HERE


def verify(role, text, rate, speed, next_role):
    unit=role["unit"]
    assert unit in (speed if rate else ("hour","hours"))
    if "literal" in role:
        start,end=role["unit_start"],role["unit_end"]
        assert text[start:end]==role["literal"] and not text[role["end"]:start].strip()
        if role["inherited"]:
            assert role["literal"]=="and" and rate and next_role["literal"]==unit
            assert not text[end:next_role["start"]].strip()
        else:
            assert role["literal"]==unit
    else:
        assert text[role["end"]:].lstrip().startswith(unit)


def main():
    passed={}
    for group in ["distance","distance-last","distance-combine"]:
        for path in (HERE/group).glob("*.grades.json"):
            ids=[]
            for result in read(path):
                if not result["local"] or not result["correct"]:
                    continue
                c=result["question"]
                rates={"mile":["mph","miles per hour"], "km":["km/h","kilometers per hour"]}[c["unit"]]
                ordered=sorted(result["observation"]["roles"].values(), key=lambda x:x["start"])
                for i,port in enumerate(ordered):
                    verify(port,c["prompt"],i<2,rates, ordered[i+1] if i<2 else None)
                ids.append(c["id"])
            passed[str(path.relative_to(HERE))]=ids
    write(HERE/"distance"/"unit-audit.json",passed)
    print(passed)


if __name__=="__main__":
    main()
