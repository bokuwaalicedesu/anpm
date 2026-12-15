"""Rerun the public source through ordinary conversation, preserving the historical incomplete answer."""
from pathlib import Path
import os,json,sys
here=Path(__file__).resolve().parent
sys.path.insert(0, str(here.parents[2].parent/'scripts'))
from inkling import save_report
from moc_client import ask_moc
from moc_conversation import InventoryConversation
if os.environ.get("ANPM_RAM_SUPERVISOR_PID")!=str(os.getppid()):
    raise SystemExit("Use the RAM supervisor.")
source=json.loads((here/'batch/row-104.json').read_bytes())
run=ask_moc(source['prompt'], grounded=True, conversation=InventoryConversation(), save=False)
save_report(here/'retry-104.json',run)
print(run['route'],run.get('native',{}).get('finish_reason'),run.get('answer'))
