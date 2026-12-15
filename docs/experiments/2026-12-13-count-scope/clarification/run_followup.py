from pathlib import Path
import os,json,socket,sys,tempfile,shutil,subprocess
from time import perf_counter
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parents[3]/"scripts"))
from inkling import save_report
from moc_ram_guard import require_headroom

def main():
    isolated="--offline" in sys.argv
    installed="--with-count" in sys.argv
    quoted="--quoted" in sys.argv
    if not isolated and os.getenv("ANPM_RAM_SUPERVISOR_PID")!=str(os.getppid()):
        raise SystemExit("Use the RAM supervisor.")
    root=Path(json.loads((HERE/"profile.json").read_bytes())["profile"])/"pathways"
    prompts=json.loads((HERE/"frozen.json").read_bytes())
    connections=[]
    if isolated:
        if socket.if_nameindex()!=[(1,"lo")]: raise SystemExit("Run offline with an isolated network.")
        def guard(event,args):
            if event=="socket.connect" and args[0].family in (socket.AF_INET,socket.AF_INET6):
                connections.append(str(args[1]));raise RuntimeError("Blocked teacher call")
        sys.addaudithook(guard)
    with tempfile.TemporaryDirectory() as temp:
        copy=shutil.copytree(root,Path(temp)/"pathways")
        os.environ.update(ANPM_CHECKPOINT_DIR=str(copy),XDG_STATE_HOME=str(Path(temp)/"state"),
                          ANPM_TEACHER_ADAPTER="disconnected" if isolated else "native",ANPM_ROUTER_TEACHING="manual")
        if installed:
            # Reuse an independently teacher-admitted numerical record only inside this test copy.
            from moc_context_links import contract_id
            from moc_repeated_choices import CONTRACT
            installation=HERE.parents[1]/"2026-12-13-choice-role-teaching/acquisition/backfill-installation/manifest.json"
            earlier=Path(json.loads(installation.read_bytes())["store"])
            filename=contract_id(CONTRACT)+".apm"
            shutil.copy2(earlier/filename,copy/filename)
        from moc_client import TEACHER_BLOCKED,ask_moc
        from moc_admission import ram_admission_store
        from moc_conversation import InventoryConversation
        TEACHER_BLOCKED.set(isolated);mem=ram_admission_store(copy)
        rows=[]
        checks=(("repeat-changed","Yes, allow reuse."),("repeat-changed","Yes, allow reuse except in the last position.")) if quoted else (
            ("order-changed","1"),("repeat-changed","2"),("repeat-changed","Yes, repeats are allowed"),("repeat-changed","Yes"))
        for name,select in checks:
            session=InventoryConversation()
            prompt=next(row["prompt"] for row in prompts if row["id"]==name)
            for q in (prompt,select):
                require_headroom();start=perf_counter()
                r=ask_moc(q,grounded=True,conversation=session,admissions_path=mem,save=False)
                rows.append(dict(case=name,turn=session.turn,input=q,answer=r.get("answer"),reason=r.get("reason"),
                                 route=r["route"],variant=r["variant"],resolved=r["conversation"].get("resolved_question"),
                                 typed_handoff=r.get("clarified_count"),teacher_id=(r.get("native") or {}).get("id"),ms=(perf_counter()-start)*1000))
        save_report(HERE/(("dialogue-quoted-" if quoted else "dialogue-graph-" if installed else "dialogue-empty-")+("offline.json" if isolated else "connected.json")),dict(rows=rows,connections=connections))
    if not isolated:
        subprocess.run(["unshare","-Urn","--",sys.executable,__file__,"--offline",*(["--with-count"] if installed else []),*(["--quoted"] if quoted else [])],check=True)
if __name__=="__main__":main()

