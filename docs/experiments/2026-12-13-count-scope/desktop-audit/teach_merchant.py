"""Ask the user's counterparty transfer question through the ordinary persistent harness."""
from pathlib import Path
import os
import sys
if os.environ.get("ANPM_RAM_SUPERVISOR_PID")!=str(os.getppid()):
    raise SystemExit("Run under the RAM supervisor.")
here=Path(__file__).resolve().parent
sys.path.insert(0,str(here.parents[2].parent/"scripts"))
from inkling import save_report
from moc_client import ask_moc
from moc_conversation import InventoryConversation
out=ask_moc("I have 5 apples and get 1 apples from a grocery store. How many apples do I have now?",grounded=True,conversation=InventoryConversation(),save=False)
save_report(here/"merchant-native.json",out)
print(out["route"],out.get("admission",{}).get("decision"),out.get("admission",{}).get("reason",""))
