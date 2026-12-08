"""Attach a manually verified HubSpot call ID to an ambiguous delivery.
Run only after checking the remote account. Never resets an uncertain create blindly.
"""
import argparse,json,os,sqlite3,time
from pathlib import Path
from backend.store import Store
p=argparse.ArgumentParser(description=__doc__)
p.add_argument('event_id');p.add_argument('--call-id',required=True)
p.add_argument('--confirmed-in-hubspot',action='store_true',required=True)
a=p.parse_args()
if not a.call_id.isdigit():p.error('Expected numeric HubSpot call ID')
store=Store(os.getenv('SALES_DB','runtime/sales.sqlite3'))
backup=Path(store.path).with_suffix('.backup-'+str(int(time.time()))+'.sqlite3')
with store.db() as source,sqlite3.connect(backup) as destination:source.backup(destination)
os.chmod(backup,0o600)
with store.db() as db:
 db.execute('BEGIN IMMEDIATE')
 r=db.execute('SELECT state,receipt FROM outbox WHERE id=?',(a.event_id,)).fetchone()
 if not r or r['state']!='failed':raise SystemExit('Expected a failed delivery; stop worker and reconcile it first')
 receipt=json.loads(r['receipt'] or '{}')
 if not receipt.get('call_creating'):raise SystemExit('No ambiguous call creation checkpoint')
 receipt['call_id']=a.call_id;receipt['reconciled_at']=time.time()
 db.execute("UPDATE outbox SET receipt=?,state='pending',attempts=0,due=0,error=NULL WHERE id=?",(json.dumps(receipt),a.event_id))
print('Reconciled. Local backup:',backup)
