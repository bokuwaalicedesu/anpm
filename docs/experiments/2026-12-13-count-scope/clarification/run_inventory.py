"""Exercise cross-item conversation state through the desktop's ask_moc entry point."""
import json,os,sys,socket,time,subprocess
from pathlib import Path
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parents[3]/"scripts"))
from inkling import save_report
from moc_ram_guard import require_headroom

def main():
    root=Path(json.loads((HERE/"profile.json").read_bytes())["profile"])/"pathways"
    os.environ.update(ANPM_CHECKPOINT_DIR=str(root),XDG_STATE_HOME=str(root.parent/"state"))
    offline="--offline" in sys.argv
    attempts=[]
    if offline:
        if socket.if_nameindex()!=[(1,"lo")]: raise SystemExit("Isolate the offline network.")
        def guard(event,args):
            if event=="socket.connect" and args[0].family in (socket.AF_INET,socket.AF_INET6):
                attempts.append(str(args[1]));raise RuntimeError("Blocked teacher network")
        sys.addaudithook(guard)
        os.environ.update(ANPM_TEACHER_ADAPTER="disconnected",ANPM_ROUTER_TEACHING="manual",ANPM_AUTO_SLEEP="off")
    elif os.getenv("ANPM_RAM_SUPERVISOR_PID")!=str(os.getppid()):
        raise SystemExit("Run under the 10% RAM supervisor.")
    from moc_client import ask_moc,TEACHER_BLOCKED
    from moc_admission import ram_admission_store
    from moc_conversation import InventoryConversation
    import tempfile,shutil
    with tempfile.TemporaryDirectory() as temp:
        if offline:
            root=shutil.copytree(root,Path(temp)/"pathways")
            os.environ["ANPM_CHECKPOINT_DIR"]=str(root)
            TEACHER_BLOCKED.set(True)
        mem=ram_admission_store(root)
        session=InventoryConversation()
        prompts=json.loads((HERE/"frozen.json").read_bytes())
        q=next(r["prompt"] for r in prompts if r["id"]=="known-other-item")
        rows=[]
        for action,p in (("missing item without history",q),("establish requested balance","I have 6 apples."),
                         ("known independent balance",q),("read updated peaches","How many peaches do I have now?")):
            require_headroom()
            start=time.perf_counter()
            r=ask_moc(p,grounded=True,conversation=session,admissions_path=mem,save=False)
            rows.append(dict(action=action,prompt=p,route=r["route"],answer=r["answer"],variant=r["variant"],
                             conversation=r["conversation"],calls=r.get("foreground_teacher_calls"),
                             ms=(time.perf_counter()-start)*1000))
        save_report(HERE/("inventory-offline.json" if offline else "inventory-connected.json"),dict(rows=rows,socket_attempts=attempts))
        print([(r["route"],r["answer"]) for r in rows],flush=True)
    if not offline:
        subprocess.run(["unshare","-Urn","--",sys.executable,__file__,"--offline"],check=True)
if __name__=="__main__": main()

