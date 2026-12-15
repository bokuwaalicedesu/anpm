"""Paired warm desktop-entry and native-endpoint diagnostic on a disposable store."""
from pathlib import Path
import cProfile, hashlib, io, json, os, pstats, shutil, socket, statistics, tempfile, time
from moc_ram import RamAdmissions
from moc_client import TEACHER_BLOCKED, ask_moc
from moc_conversation import InventoryConversation
from moc_race_native_store import session

assert socket.if_nameindex()==[(1,"lo")]
here=Path(__file__).resolve().parent
study=Path("docs/experiments/2026-12-14-race-wording")
prompt=json.loads((study/"evaluation/target.json").read_text())[0]["prompt"]
os.environ.update(ANPM_AUTO_SLEEP="off",ANPM_ROUTER_TEACHING="off",ANPM_TEACHER_ADAPTER="disconnected")
TEACHER_BLOCKED.set(True)
with tempfile.TemporaryDirectory(prefix="anpm-warm-race-") as tmp:
    root=shutil.copytree(Path.home()/".local/state/anpm/pathways",Path(tmp)/"store")
    os.environ["ANPM_CHECKPOINT_DIR"]=str(root)
    store=RamAdmissions(root)
    native=session(store)
    def application():
        result=ask_moc(prompt,admissions_path=store,grounded=True,save=False,conversation=InventoryConversation())
        assert result["route"]=="moc" and not result.get("native")
        return result["answer"]
    def endpoint():
        return native.ask(prompt)["answer"]
    fns={"application":application,"endpoint":endpoint}
    for fn in fns.values():
        assert fn()=="Ruben"
    times={k:[] for k in fns}
    for i in range(21):
        for k in (tuple(fns) if i%2 else tuple(reversed(fns))):
            start=time.perf_counter_ns()
            answer=fns[k]()
            times[k].append((time.perf_counter_ns()-start)/1e6)
            assert answer=="Ruben"
    profiler=cProfile.Profile()
    profiler.enable()
    for _ in range(10):
        application()
    profiler.disable()
    buf=io.StringIO()
    pstats.Stats(profiler,stream=buf).sort_stats("cumulative").print_stats(44)
    (here/"profile.log").write_text(buf.getvalue())
    current=store.measure()
    archived=json.loads((study/"memory/after.json").read_text())["python"]
    result={"prompt":prompt,"teacher_positions":0,"paired_medians_ms":{k:statistics.median(nums) for k,nums in times.items()},"samples_ms":times,
            "after_profile":native.measure(),
            "canonical_accumulator_after_serving":current["breakdown"],"archived_study_39_after_reopening":archived["breakdown"]}
    (here/"paired-profile.json").write_text(json.dumps(result,indent=2)+"\n")
    print(result["paired_medians_ms"])
