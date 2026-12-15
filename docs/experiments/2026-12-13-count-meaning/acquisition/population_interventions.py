"""Repeat the changed-population stress test with saved Inkling receipts. No serving admission."""
from pathlib import Path
import json,os
from moc_choice_role_teaching import _read_or_ask,_json_schema
from moc_choice_role_forms import number_spans
from moc_count_scope_teacher import _messages,job_item
from moc_admission import ram_admission_store

def check(item,token,max_c,s):
    q=item["prompt"]
    receipts=[]
    integer={"type":"integer"}
    def ask(text,question,fields):
        return _read_or_ask(item,_messages(text,question),_json_schema(fields),receipts)["structured"]
    tests=[]
    for n in [x for x in (3,4,5,6) if x!=max_c][:2]:
        altered=q[:token["start"]]+str(n)+q[token["end"]:]
        observed=ask("Read the original story as written. May two available objects share a property value while all stated rules remain true? Now suppose all property values are distinct: how many finished outcomes have different observable sequences? Also compute that answer if precisely two objects share one property value and the remaining objects all have distinct values. Count the observable outcomes considering order and repeat rules in the question. Return -1 for an unresolved total under an expressly supplied assumption.",
                     altered,dict(duplicates_possible={"type":"boolean"},distinct=integer,one_duplicate=integer))
        verified=partition_matches(observed,n,s)
        if not verified and observed["duplicates_possible"]:
            # Distinguish ordered repeated assignments from combinations.
            tables=[list(range(n)),[0,*range(n-1)]]
            checks=[]
            for labels in tables:
                key_table=", ".join(f"physical item {j+1} is marked {v}" for j,v in enumerate(labels))
                check=ask("Apply the specific story to this realisation. Marks stand for observable property values. Give the number of marks available at the first place, the number at the next if the first has mark 0, and the total count of different complete visible sequences. Could the same mark occupy both places? Would reverse arrangements of unequal marks count separately? Use -1 for any unknown number.",
                       altered+"\nActual marks: "+key_table+". Different physical choices with the same mark look identical.",
                       dict(first=integer,after_zero=integer,visible_sequences=integer,
                            both_same={"type":"boolean"},reverse_changes={"type":"boolean"}))
                count=len(set(labels))
                checks.append((check["first"],check["after_zero"],check["visible_sequences"],
                               check["both_same"],check["reverse_changes"])==(count,count,count**s,True,True))
            verified=all(checks)
        if not verified and observed["duplicates_possible"] and s==2:
            # Test the quotient relation itself on concrete witnesses. An
            # arithmetic disagreement alone says nothing about whether two
            # assignments yield the same observation.
            examples={"a":"[P,R] vs [Q,R]","b":"[R,P] vs [P,R]",
                      "c":"[P,P] vs [P,Q]","d":"[R,R] vs [P,P]"}
            judgments=ask("Evaluate each pair of completed assignments against the same original problem. Physical objects P and Q share the same observable value. R has a different visible value. Any remaining objects are distinct. Compare only what a viewer can distinguish. For each named pair, are the observations IDENTICAL? Separately, is the completed assignment [P,P] allowed by the original source? Return false if uncertain.",
                           altered+"\n"+"\n".join(k+" "+v for k,v in examples.items()),
                           {k:{"type":"boolean"} for k in (*examples,"same_object_reuse_allowed")})
            verified=judgments==dict(a=True,b=False,c=True,d=False,same_object_reuse_allowed=True)
        tests.append(verified)
    return tests

def partition_matches(observation,total,slots):
    return (observation["duplicates_possible"] and observation["distinct"]==total**slots
            and observation["one_duplicate"]==(total-1)**slots)

if __name__=='__main__':
    assert os.getenv('ANPM_RAM_SUPERVISOR_PID')==str(os.getppid())
    root=Path(__file__).resolve().parent
    q=json.loads((root/'lessons/H08.json').read_bytes())['source']
    data=json.loads((root/'H08-clarification.json').read_bytes())['proposal']
    n,s=data['physical_count'],data['number_of_positions']
    num,=[x for x in number_spans(q) if x['value']==n]
    print(check(job_item(ram_admission_store(),q),num,n,s))
