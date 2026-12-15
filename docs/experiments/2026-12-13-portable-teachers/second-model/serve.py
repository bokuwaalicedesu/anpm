"""Run only the checked CPU checkpoint and stop it when any 10% reserve is crossed."""
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path
import json
import signal
import subprocess
import sys
import time

from moc_ram_guard import require_headroom

HERE=Path(__file__).resolve().parent
DATA=Path.home()/'.local/share/anpm'
SERVER=DATA/'build/llama.cpp-b12622-cpu/bin/llama-server'

def now():
    return datetime.now(timezone.utc).isoformat()

def write(path,data):
    temp=path.with_suffix('.tmp')
    temp.write_text(json.dumps(data,indent=2)+'\n')
    temp.replace(path)

def digest(path):
    checksum=sha256()
    with path.open('rb') as data:
        for chunk in iter(lambda:data.read(1<<20),b''):
            checksum.update(chunk)
    return checksum.hexdigest()

def supervise(model, expected, identity, folder):
    run=None
    state={'started_utc':now(),'model':identity,'model_path':str(model),'process_status':'starting'}
    path=folder/'server-lifecycle.json'
    stop=[]
    def request_stop(signum,frame):
        stop.append(signal.Signals(signum).name)
    signal.signal(signal.SIGTERM,request_stop)
    signal.signal(signal.SIGINT,request_stop)
    try:
        state['initial_memory']=require_headroom()
        if digest(model)!=expected:
            raise ValueError("The GGUF differs from the pinned publisher digest")
        state.update(gguf_sha256=expected,gguf_bytes=model.stat().st_size,
                     server_sha256=digest(SERVER),server_version=subprocess.check_output(
                         [str(SERVER),'--version'],stderr=subprocess.STDOUT,text=True).strip())
        cmd=[str(SERVER),'--model',str(model),'--alias',identity,'--host','127.0.0.1','--port','18870',
             '--ctx-size','4096','--parallel','1','--threads','6','--threads-batch','8','--n-gpu-layers','0','--no-webui']
        state['command']=cmd
        state['minimum_available_percent']={k:x['available_percent'] for k,x in state['initial_memory'].items()}
        with (folder/'server.log').open('w') as stream:
            run=subprocess.Popen(cmd,stdin=subprocess.DEVNULL,stdout=stream,stderr=subprocess.STDOUT)
        state.update(process_status='serving',pid=run.pid)
        write(path,state)
        while run.poll() is None and not stop:
            sample=require_headroom()
            for k,x in sample.items():
                state['minimum_available_percent'][k]=min(state['minimum_available_percent'].get(k,100),x['available_percent'])
            time.sleep(0.5)
        state['stop_reason']=stop[0] if stop else 'server exited'
    except (RuntimeError,ValueError,OSError) as exc:
        state['stop_reason']=str(exc)
        raise
    finally:
        if run is not None:
            if run.poll() is None:
                run.terminate()
                try:
                    run.wait(timeout=8)
                except subprocess.TimeoutExpired:
                    run.kill()
                    run.wait()
            state['returncode']=run.returncode
        state.update(process_status='stopped',stopped_utc=now())
        write(path,state)

if __name__=='__main__':
    import argparse
    parser=argparse.ArgumentParser()
    parser.add_argument("--profile",required=True,type=Path,help="A study-owned model provenance JSON")
    profile=parser.parse_args().profile.resolve()
    spec=json.loads(profile.read_bytes())
    filename=spec["file"]["rfilename"]
    if Path(filename).name!=filename or Path(filename).suffix!=".gguf":
        raise ValueError("Invalid pinned GGUF filename")
    supervise(DATA/"models"/filename,spec["file"]["lfs"]["sha256"],spec["adapter_model_id"],profile.parent)
