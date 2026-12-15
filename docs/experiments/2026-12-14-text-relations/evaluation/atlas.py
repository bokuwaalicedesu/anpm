"""Produce the native pipeline scene and matching printable image from one definition."""
import json
from pathlib import Path
import sys

DEST=Path(__file__).resolve().parents[2]/"2026-12-12-prompt-flow"
sys.path.insert(0,str(DEST))
from render import validate, draw, Graphics

WH=(190,74)
ASK=["hit","defer","hybrid"]
YES=["hit"]
MISS=["hybrid","defer"]
ENGINE=["control",*MISS]
TEACH=["hybrid"]


def make():
    nodes=[]
    edges=[]
    def box(key,x,y,lines,kind,detail,routes,**extra):
        nodes.append(dict(id=key,x=x,y=y,w=WH[0],h=WH[1],label=lines,kind=kind,
                          detail=detail,routes=routes,**extra))
    def wire(source,target,routes,*path,**extra):
        edges.append({"from":source,"to":target,"routes":routes,"points":path,**extra})
    box("request",26,58,"Question + sentence","io",
        "A request supplies the question and a separate sentence with two names. Role selection needs both.",["control",*ASK])
    box("names",257,58,"Locate two names\nKeep both spans","anpm",
        "Store the two character ranges for this request. The evidence used for matching replaces the names with positions.",ASK)
    box("read",489,58,"Question + event\nBoth recognized?","anpm",
        "Check the complete wording against the same topic reader. It must assign one code to the question and one to the evidence.",ASK)
    box("table",721,58,"Choose table entry\nFirst or second?","anpm",
        "Two codes locate one of four bits in a learned selection table. The chosen bit identifies the name by position.",YES)
    box("span",953,58,"Return the name\nat its original span","io",
        "Read the selected text directly from the current prompt. Different names can use the same table.",YES)
    box("model",26,218,"Inkling 2 Mini\nRead both lines","engine",
        "Bypass uses the ordinary engine. When ANPM cannot determine the answer, Inkling can answer the whole request. With Inkling disconnected the test records a deferral.",ENGINE,drill="engine")
    box("answer",257,218,"Return Inkling’s\nvisible answer","io",
        "This answer is available before any background lesson is evaluated. A bypass never trains ANPM.",ENGINE)
    box("propose",489,218,"Propose related\nquestions + evidence","learn",
        "On an eligible fallback the teacher proposes how the first and second names answer opposite questions.",TEACH)
    box("verify",721,218,"Swap the names\nCheck both roles","learn",
        "Challenge the proposed instructions with changed names and reversed roles. Withhold templates whose answers disagree with the relation.",TEACH)
    box("save",953,218,"Admit reader + link\nor leave unchanged","storage",
        "Only qualified mappings become available for future requests. A wording record is linked to its table for selecting a name.",TEACH)
    wire("request","names",ASK,[216,95],[257,95])
    wire("names","read",ASK,[447,95],[489,95])
    wire("read","table",YES,[679,95],[721,95])
    wire("table","span",YES,[911,95],[953,95])
    wire("request","model",["control"],[78,132],[78,218],label="bypass",lx=115,ly=166)
    wire("names","model",MISS,[352,132],[352,161],[171,161],[171,218],label="unclear names",lx=258,ly=149)
    wire("read","model",MISS,[584,132],[584,187],[193,187],[193,218],label="unfamiliar or conflicting wording",lx=432,ly=177)
    wire("model","answer",ENGINE,[216,255],[257,255])
    wire("answer","propose",TEACH,[447,255],[489,255],style="dashed")
    wire("propose","verify",TEACH,[679,255],[721,255])
    wire("verify","save",TEACH,[911,255],[953,255])
    return dict(id="text-relations",title="Who did what? Selecting a name from evidence",
        subtitle="The reader determines which person the question asks for. A small table selects a name from the current sentence.",
        width=1170,height=324,nodes=nodes,edges=edges,
        lanes=[dict(x=11,y=12,w=1146,h=128,label="ANPM   /   QUESTION, EVIDENCE AND NAME SELECTION",color="#eef4ed"),
               dict(x=461,y=192,w=696,h=116,label="BACKGROUND   /   TEACH AFTER AN ELIGIBLE MISS",color="#fff8ed")],
        sample_heading="Example for this route",
        examples_by_route={
            "all":"Who received the file?\nMira handed the file to Hugo.\nA complete reading should select Hugo.",
            "hit":"Hugo is the second name. The table uses both the direction of the handover and which person the question asks for.",
            "control":"The complete question and evidence go to Inkling. The teacher bypass records no lesson.",
            "hybrid":"An unfamiliar event can be proposed for teaching after the first answer. Subsequent requests can use it only after validation.",
            "defer":"A negated or uncertain event cannot reuse a known affirmative handover. Offline testing stops at the deferral."})


def main():
    path=DEST/"atlas.json"
    atlas=json.loads(path.read_bytes())
    scene=make()
    others=[s for s in atlas["scenes"] if s["id"]!=scene["id"]]
    atlas["scenes"]=[*others,scene]
    validate(atlas)
    path.write_text(json.dumps(atlas,indent=2,ensure_ascii=False)+"\n")
    g=Graphics()
    try:draw(g,atlas,scene,"all",DEST)
    finally:g.close()


if __name__=="__main__":
    main()
