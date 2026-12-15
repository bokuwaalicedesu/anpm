from pathlib import Path
import hashlib
from time import perf_counter_ns
from statistics import median
import json
from qualify import gather
from moc_purchase_roles import compile_model,Reader,_chunks,tokens
from moc_admission import ram_admission_store
from moc_router_cycle import _save
store=ram_admission_store();m,err=compile_model(store,gather(store));assert not err
readers={
 "complete_sentences":Reader(m|dict(fact_chart=False)),
 "subclauses":Reader(m|dict(fact_chart=True,local_fact_scope=False)),
 "subclauses_and_role_scope":Reader(m)
}
heads=["I got five mats and two bowls, for $55.","I bought five mats and two bowls, for $55.","I got five mats and two bowls for $55.","Five mats and two bowls for $55.","The cafe bought five mats and two bowls, for $55.","The bill for all the goods is $55, and I bought two bowls and five mats.","I paid $55 for five mats and two bowls."]
units=["Mats were $5 apiece.","Each mat was $5.","For one unit, the mat is $5."]
goals=["What did one bowl cost?","What is the price of a single bowl?","How much was one bowl?","How much does each bowl cost?","Tell me the price of one bowl."]
manifest=[(h,u,g) for h in heads for u in units for g in goals]
sha=hashlib.sha256(json.dumps(manifest,separators=(",",":")).encode()).hexdigest()
rows=[]
for i,(h,u,g) in enumerate(manifest):
    prompt=f"{h} {u} {g}"
    readings={}
    for arm,reader in readers.items():
        start=perf_counter_ns();out=reader.read(prompt);elapsed=perf_counter_ns()-start
        if out and out[0]!=1500:raise ValueError((prompt,arm,out))
        readings[arm]=(dict(cents=out[0],bound=out[1]["ports"],owners=out[1]["items"],
                       source_ids=out[1]["source_ids"],elapsed_us=elapsed/1000) if out else
                       dict(cents=None,elapsed_us=elapsed/1000))
    rows.append(dict(id=f"factorial-{i+1:03d}",prompt=prompt,readings=readings))
summary={k:dict(correct=sum(r["readings"][k]["cents"]==1500 for r in rows),
                median_lookup_microseconds=median(r["readings"][k]["elapsed_us"] for r in rows)) for k in readers}
result=dict(design="Developer-only factorial recombination. Seven basket statements, three known unit-price statements, five target requests. A fixed positive price is used throughout; independent negative and numerical interventions are reported separately.",
            expected_cents=1500,source_id_count=len(set(row[0] for row in m["sentences"])),
            program_bytes=len(bytes.fromhex(m["code"])),ev_model_sha256=hashlib.sha256(json.dumps(m,sort_keys=True).encode()).hexdigest(),
            fixture_sha256=sha,counts=[len(heads),len(units),len(goals)],total=len(rows),
            answers=summary,timing="One observation per condition per reader, no Inkling or disk. Diagnostic Python read time; excluded from speed claims.",
            positive_selectors=len(m.get("verified_price_terms",{}).get("selectors",[])),
            properties=len(m.get("verified_price_terms",{}).get("properties",[])),rows=rows)
_save(Path(__file__).with_name("chart-final-ablation.json"),result)
print(summary)
