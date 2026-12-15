"""Compare normal app, blocked Python decision/storage helpers, and standalone C++ on identical bytes."""
from contextlib import ExitStack
from hashlib import sha256
import json, os
from pathlib import Path
import shutil, socket, subprocess, sys
from tempfile import TemporaryDirectory
from unittest.mock import patch

D=Path(__file__).resolve().parent
def load(p):return json.loads(p.read_bytes())
def digest(p):return sha256(p.read_bytes()).hexdigest()
def signature(t):
    return {k:t.get(k) for k in ("outcome","answer","requested_rank","requested_scope","observed_scope","requested_basis","observed_basis","value","selected_span","facts")}
def main(arm, storepath, binary):
    assert socket.if_nameindex()==[(1,"lo")] and arm in ('no-lesson','after')
    assert not (D/arm/"native-audit.json").exists()
    os.environ.update(ANPM_TEACHER_ADAPTER="disconnected",ANPM_AUTO_SLEEP="off",ANPM_ROUTER_TEACHING="off")
    from moc_client import ask_moc, TEACHER_BLOCKED
    from moc_conversation import InventoryConversation
    from moc_ram import RamAdmissions
    from moc_context_links import contract_id
    from moc_event_scope import key,select_key
    TEACHER_BLOCKED.set(True)
    net=[]
    def observe(event,args):
        if event=="socket.connect" and args[0].family in (socket.AF_INET,socket.AF_INET6):
            net.append(str(args[1]));raise AssertionError(net)
    sys.addaudithook(observe)
    queries=[]
    for panel in ('target','controls','fresh','basis-controls','regression'):
        queries.extend(load(D/arm/(panel+".json"))["rows"])
    with TemporaryDirectory() as tmp:
        root=shutil.copytree(storepath,Path(tmp)/"pathways")
        os.environ["ANPM_CHECKPOINT_DIR"]=str(root)
        store=RamAdmissions(root)
        raceids={contract_id(k) for k in (key(), select_key())}
        for f in (root/"context-links").glob("*.acl"):
            from moc_context_links import Link
            e=Link.unpack(f.read_bytes())
            if e.parent==contract_id(key()):raceids.add(e.target)
        attempted=[]
        def fail(*_,**__):
            attempted.append("Python semantic evaluation")
            raise AssertionError(attempted)
        def wrap(original):
            def guard(self,k,*args,**kw):
                if (isinstance(k,dict) and k.get('domain')=='event_scope') or isinstance(k,str) and k in raceids:
                    attempted.append("Python race record "+str(k));raise AssertionError(attempted)
                return original(self,k,*args,**kw)
            return guard
        input_bytes=b"".join(r["case"]["prompt"].encode()+b"\0" for r in queries)
        proc=subprocess.run([str(binary),str(root)],input=input_bytes,capture_output=True,check=True)
        report=json.loads(proc.stderr.decode())
        replies=[]
        for line in proc.stdout.decode().splitlines():
            flag,data=line.split("\t",1); replies.append((int(flag),json.loads(data)))
        outcomes=[]
        with ExitStack() as stack:
            for method in ('lookup_execution','lookup_execution_id','lookup','lookup_id'):
                stack.enter_context(patch.object(RamAdmissions,method,wrap(getattr(RamAdmissions,method))))
            for method in ('moc_event_scope.evaluate','moc_event_scope._reader','moc_event_updates.try_extensions','moc_event_updates.load_model'):
                stack.enter_context(patch(method,side_effect=fail))
            for row,(flag,cpp) in zip(queries,replies,strict=True):
                c=row["case"]
                response=ask_moc(c["prompt"],grounded=True,admissions_path=store,conversation=InventoryConversation(),save=False)
                trace=next((s["details"] for s in response["stages"] if s["name"]=="event_scope"),{})
                recorded=next((s["details"] for s in row["stages"] if s["name"]=="event_scope"),{})
                assert (row["status"]=="local")==(response["route"]=="moc")==bool(flag),(c,flag,response,recorded)
                assert row.get("answer")==response.get("answer") and not response.get("native")
                if flag:
                    assert trace.get("native_backend")=="cpp-event-v1" and cpp.get("native_backend")=="cpp-event-v1",(c,trace,cpp)
                    assert signature(cpp)==signature(trace)==signature(recorded),(c,trace,cpp,recorded)
                outcomes.append(dict(id=c["id"],status=row["status"],answer=row["answer"],native_backend=cpp.get("native_backend")))
        maps={line.split()[-1] for line in Path("/proc/self/maps").read_text().splitlines() if "libanpm_race.so" in line}
        assert len(maps)==1 and not net and not attempted
        lib=Path(maps.pop()).resolve()
        dependencies=subprocess.check_output(['ldd',str(binary)],text=True)
        assert str(lib) in dependencies and 'libpython' not in dependencies
        assert report['requests']>=len(replies) and report['builds']==1 and report['reader_available'] and report['index_bytes']>0,report
        result=dict(arm=arm,process_id=os.getpid(),network_namespace=os.readlink('/proc/self/ns/net'),socket_attempts=net,
                    blocked_python_attempts=attempted,standalone_binary_sha256=digest(binary),linked=dependencies,library=str(lib),
                    library_sha256=digest(lib),checkpoint_count=len(list(root.glob('*.apm'))),standalone_stats=report,cases=outcomes)
        (D/arm/'native-audit.json').write_text(json.dumps(result,indent=2)+"\n")
        print(arm,len(outcomes),report)
if __name__=="__main__":
    main(sys.argv[1],Path(sys.argv[2]),Path(sys.argv[3]))
