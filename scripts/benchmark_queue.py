import os,tempfile,time,json,sys,statistics
from pathlib import Path
from fastapi.testclient import TestClient
from backend.app import create_app
from backend.store import Store
os.environ['SALES_OPERATOR_TOKEN']='benchmark-local-token-only-2026'
with tempfile.TemporaryDirectory() as tmp:
 store=Store(Path(tmp)/'queue.sqlite3')
 with TestClient(create_app(store,background=True)) as c:
  c.headers['Authorization']='Bearer '+os.environ['SALES_OPERATOR_TOKEN'];start=time.perf_counter()
  for i in range(12):
   r=c.post('/api/events',json={'event_id':'bench-'+str(i),'lead':{'email':'fixture'+str(i)+'@atlas.example','company':'Atlas'},'summary':'Synthetic queue benchmark','intent':'not_now','next_step':'No follow-up agreed','opt_out':False});assert r.status_code==202
  while time.perf_counter()-start<20:
   rows=store.deliveries()
   if len(rows)==12 and all(r['state']=='delivered' for r in rows):break
   time.sleep(.02)
  latencies=[json.loads(r['receipt'])['acceptance_to_receipt_ms'] for r in rows if r['receipt']]
  report={'variant':sys.argv[1],'scope':'12 local synthetic events via in-process ASGI TestClient with persisted SQLite sandbox destination; no network/HubSpot latency','events':len(rows),'delivered':len(latencies),'elapsed_s':round(time.perf_counter()-start,3),'median_acceptance_to_receipt_ms':round(statistics.median(latencies),3),'max_acceptance_to_receipt_ms':max(latencies),'latencies_ms':latencies}
  Path('docs/evidence/queue-'+sys.argv[1]+'.json').write_text(json.dumps(report,indent=2));print(json.dumps(report,indent=2))
