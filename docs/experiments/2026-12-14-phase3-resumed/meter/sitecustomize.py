"""Study-local metering of the unmodified native client across worker subprocesses."""
import os
if os.getenv("ANPM_STREAM_METER"):
    import hashlib
    import json
    from pathlib import Path
    from functools import wraps
    import path_native_client as client

    request=client.ask

    @wraps(request)
    def measured(*args, **kwargs):
        reply=request(*args,**kwargs)
        fields=("id","created_at","namespace","response_model","finish_reason","route",
                "elapsed_ms","engine_timings","token_budget","prompt_rows","decode_rows")
        row={name:reply.get(name) for name in fields}
        row.update(question_sha256=hashlib.sha256(reply["prompt"].encode()).hexdigest(),
                   visible_sha256=hashlib.sha256((reply["answer"] or "").encode()).hexdigest())
        # A separate file for each unique API response avoids contention between
        # ordinary foreground calls and the background teaching worker.
        folder=Path(os.environ["ANPM_STREAM_METER"])
        with (folder/(reply["id"]+".json")).open("x") as out:
            json.dump(row,out,sort_keys=True,separators=(",",":"))
            out.write("\n")
        return reply
    client.ask=measured
