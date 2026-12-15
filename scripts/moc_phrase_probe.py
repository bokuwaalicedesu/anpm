"""Run the ordinary native control call in a cancellable child during phrase qualification."""
import json
from pathlib import Path
import subprocess
import sys

from moc_training_supervisor import stop_child
from path_native_client import ask


def _control(prompt, system):
    return ask(prompt, mode="control", namespace="anpm-online-phrase", save=False, pieces=False,
               messages=[{"role": "system", "content": system}, {"role": "user", "content": prompt}],
               chat_kwargs={"reasoning_effort": "none", "enable_thinking": False}, max_tokens=1024)


def ask_control(prompt, system, guard=None):
    if guard is None:
        return _control(prompt, system)
    guard.check()
    payload = json.dumps([prompt, system])
    with subprocess.Popen([sys.executable, str(Path(__file__).resolve())], stdin=subprocess.PIPE,
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                          start_new_session=True) as child:
        try:
            while True:
                if guard.error is not None:
                    guard.check()
                try:
                    stdout, stderr = child.communicate(input=payload, timeout=0.1)
                    break
                except subprocess.TimeoutExpired:
                    payload = None  # communicate continues the same transfer after a timeout.
            guard.check()
            if child.returncode:
                raise RuntimeError(f"Inkling phrase probe exited {child.returncode}: {stderr[-1000:].strip()}")
            return json.loads(stdout)
        finally:
            stop_child(child)


if __name__ == "__main__":
    prompt, system = json.load(sys.stdin)
    json.dump(_control(prompt, system), sys.stdout)
