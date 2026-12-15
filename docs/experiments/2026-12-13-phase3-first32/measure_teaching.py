"""Join teacher and review receipts to actual native completion events by unique ID."""
from collections import Counter, defaultdict
from pathlib import Path
import json
import sys
from acquire import CACHE, HERE, STORE, condensed, read, save, sha

from moc_admission import ram_admission_store
from moc_packed_index import PackedIndex
from path_native_client import journal_path


def main():
    results = read(HERE / "results.json")
    review = STORE / "router-teaching-v1/done"
    measured_reviews = {i["id"] for file in (HERE/"review").glob("batch-*.json")
                        for i in read(file)["report"].get("items", [])}
    events = {}
    records = {}
    def record(identity, index, role, scheduler=None):
        entry = {"id":identity,"index":index,"role":role,"scheduler":scheduler}
        if identity in records:
            if records[identity]["index"] != index:
                raise ValueError("An original native teacher receipt belongs to two inputs")
            return
        records[identity] = entry
    for row in results["rows"]:
        index = row["index"]
        for folder in ("rows","recovery","visible"):
            file = HERE/folder/f"{index:02}.json"
            if not file.exists():
                continue
            attempt = read(file)
            for teacher in attempt["teacher_calls"]:
                native = teacher.get("visible_recovery",{}).get("attempts") or [teacher]
                for call in native:
                    record(call["id"],index,folder)
        for item in row["reviews"]:
            packet = read(review/(item["id"]+".json"))
            how = "scheduled batch" if item["id"] in measured_reviews else "independent foreground-store worker"
            for probe in packet.get("probes",[]):
                record(probe["request_id"],index,"router verification",how)
            for identity in packet.get("teacher_request_ids",[]):
                record(identity,index,"five-W inquiry",how)
    with journal_path().open("rb") as stream:
        for raw in stream:
            if b'"finish"' not in raw and b'"route"' not in raw[:25]:
                continue
            event = json.loads(raw)
            identity = event.get("request_id")
            if identity in records and event.get("kind") in ("route","finish"):
                events.setdefault(identity,{})[event["kind"]] = event
    for identity,data in records.items():
        event = events[identity]
        start,end = event["route"],event["finish"]
        metadata = end["anpm"]
        data.update(prompt_positions=metadata["prompt_rows"],decode_positions=metadata["decode_rows"],
                    native_elapsed_ms=metadata["elapsed_us"]/1000,
                    first_event_to_finish_ms=(end["monotonic_us"]-start["monotonic_us"])/1000,
                    native_namespace=metadata["namespace"],stop=end["reason"])
    def totals(values):
        return {"calls":len(values), **{key:sum(r[key] for r in values) for key in
               ("prompt_positions","decode_positions","native_elapsed_ms","first_event_to_finish_ms")}}
    by_role=defaultdict(list)
    by_scheduler=defaultdict(list)
    by_case=defaultdict(list)
    for entry in records.values():
        by_role[entry["role"]].append(entry)
        if entry["scheduler"]:
            by_scheduler[entry["scheduler"]].append(entry)
        by_case[entry["index"]].append(entry)
    snapshots = {}
    for name,store in (("before",CACHE/"before-store"),("after",STORE)):
        index = PackedIndex.from_store(ram_admission_store(store))
        snapshots[name] = index.measure()
    ram = {}
    for f in HERE.glob("teaching-*-ram.json"):
        ram[f.name] = read(f)
    ram["teaching-ram.json"] = read(HERE/"teaching-ram.json")
    summary = {"basis":"Unique native request IDs matched to route/finish events. Native elapsed times cover engine work; study answer timings include harness and journal work.",
               "all":totals(list(records.values())),
               "by_role":{k:totals(v) for k,v in by_role.items()},
               "review_scheduler":{k:totals(v) for k,v in by_scheduler.items()},
               "per_case":{k:{"totals":totals(v),"native_calls":v} for k,v in by_case.items()},
               "foreground_request_wall_ms_sum":results["acquisition_ms_sum"],
               "measured_review_batch_wall_ms":results["review_ms_sum"],
               "packed_execution_index":snapshots,
               "ram":ram}
    save(HERE/"teaching-totals.json",summary)
    print(json.dumps({k:summary[k] for k in ("all","by_role","review_scheduler","packed_execution_index")},indent=2))


if __name__ == "__main__":
    main()
