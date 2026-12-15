"""Publish the two-topic result after blinded offline runs and a frozen-rubric review."""
from collections import Counter
from run import HERE, inputs, read, save


def main():
    cases,panel=inputs()
    before=read(HERE/"before.json")["cases"]
    after=read(HERE/"after.json")["cases"]
    training=read(HERE/"learning.json")
    grades=read(HERE/"graded.json")
    output=[]
    for c,lesson in zip(cases,training["rows"],strict=True):
        probes=[]
        for test,b,a in zip(panel[c["id"]],before[c["id"]],after[c["id"]],strict=True):
            def arm(receipt,key):
                grade=grades[c["id"]][test["tier"]][key]
                return {**receipt, "correct":grade["correct"],"grade":grade["reason"],
                        "route":receipt["route"] if receipt["answered"] else "deferred (Inkling disconnected)"}
            probes.append({**test,"before":arm(b,"before"),"after":arm(a,"after")})
        result=lesson["result"]
        output.append({**c,"probes":probes,"teaching":{**result,"graph_id":c["graph_id"],
            "root_id":c["root_id"],"stored_graph":lesson["after"]["topics"].get(c["graph_id"]),
            "before_state_bytes":lesson["before"]["state_bytes"],"after_state_bytes":lesson["after"]["state_bytes"]}})
    draw=training["after"]
    b=training["before"]
    save("positive-control.json", {"cases":output,"status":"completed","frozen":read(HERE/"freeze.json"),
         "before":b,"after":draw,"added_topics":sorted(draw["topics"].keys()-b["topics"].keys()),
         "review_decisions":dict(Counter((i["decision"]+" "+i["kind"]) for r in training["reviews"] for i in r["report"].get("items",[]))),
         "distinct_from_first32":True})

if __name__=="__main__":
    main()
