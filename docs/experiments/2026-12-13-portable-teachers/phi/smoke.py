"""Record HTTP identity and a schema-constrained completion from the isolated Phi server."""
from datetime import datetime,timezone
from pathlib import Path
import json
from time import perf_counter
from urllib.request import build_opener, ProxyHandler, Request

out=Path(__file__).resolve().parent
url='http://127.0.0.1:18870/v1'
opener=build_opener(ProxyHandler({}))
identity=json.loads((out/'provenance.json').read_bytes())['adapter_model_id']
models=json.load(opener.open(url+'/models',timeout=4))
assert {m['id'] for m in models['data']}=={identity}
(out/'models.json').write_text(json.dumps(models,indent=2)+'\n')
spec={"type":"object","properties":{"product":{"type":"integer"}},"required":["product"],"additionalProperties":False}
request={'model':identity,'messages':[{'role':'user','content':'What is seven times nine? Return JSON with the integer field product.'}],
         'temperature':0,'max_tokens':64,'response_format':{'type':'json_schema','json_schema':{'name':'product_result','strict':True,'schema':spec}}}
start=perf_counter()
response=json.load(opener.open(Request(url+'/chat/completions',data=json.dumps(request).encode(),headers={'Content-Type':'application/json'}),timeout=45))
elapsed=(perf_counter()-start)*1000
record=dict(datetime_utc=datetime.now(timezone.utc).isoformat(),url=url,request=request,response=response,wall_ms=elapsed)
(out/'smoke.json').write_text(json.dumps(record,indent=2)+'\n')
print(response['model'],response['choices'][0]['message']['content'],response['usage'],elapsed)
assert response['model']==identity and json.loads(response['choices'][0]['message']['content'])=={'product':63}
assert response['usage']['completion_tokens'] and response['usage']['prompt_tokens']
