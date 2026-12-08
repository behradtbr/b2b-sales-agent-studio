import json,tempfile,time
from pathlib import Path
from backend.models import CallEvent,Prospect
from backend.store import Store
from backend.integrations import CRM,Worker,DeliveryError

def run():
    root=Path(__file__).resolve().parents[1];results=[]
    for case in json.loads((root/'evals/golden-datasets/delivery.json').read_text()):
        with tempfile.TemporaryDirectory() as tmp:
            store=Store(Path(tmp)/'sales.sqlite3');e=CallEvent(event_id=case['id'],lead=Prospect(email='fixture@atlas.example',company='Atlas'),summary='Synthetic delivery fixture',intent='not_now',next_step='No follow-up agreed')
            store.accept(e,store.config());sandbox=CRM(store,'sandbox');scenario=case['scenario'];effects=[]
            class Transport:
                def deliver(self,row):
                    effects.append({'attempt':row['attempts'],'tool':'crm_deliver','arguments':{'event_id':row['id'],'email':row['payload']['canonical']['lead']['email']}})
                    if scenario=='transient_recovery' and row['attempts']==1:raise DeliveryError('Synthetic transient failure')
                    if scenario=='permanent_failure':raise DeliveryError('Synthetic permanent failure',True)
                    if scenario=='retry_budget':raise DeliveryError('Synthetic repeated failure')
                    return sandbox.deliver(row)
            worker=Worker(store,Transport())
            if scenario=='duplicate':assert store.accept(e,store.config()) is False
            if scenario=='restart_after_claim':
                store.claim()
                with store.db() as db:db.execute('UPDATE outbox SET lease=0')
                store=Store(store.path);worker.store=store
            transitions=[]
            for _ in range(8):
                worker.once();r=store.deliveries()[0];transitions.append({'state':r['state'],'attempts':r['attempts']})
                if r['state'] in ('delivered','failed'):break
                with store.db() as db:db.execute('UPDATE outbox SET due=0')
            r=store.deliveries()[0]
            with store.db() as db:remote_count=db.execute('SELECT COUNT(*) FROM sandbox').fetchone()[0]
            passed=r['state']==case['expected_state'] and r['attempts']==case['expected_attempts'] and remote_count==(1 if r['state']=='delivered' else 0)
            results.append({'id':case['id'],'scenario':scenario,'passed':passed,'transitions':transitions,'tool_trace':effects,'final_state':r['state'],'destination_records':remote_count})
    report={'scope':'Synthetic local persistence and sandbox effects; no external CRM writes','cases':len(results),'passed':sum(x['passed'] for x in results),'results':results}
    return report
if __name__=='__main__':
    r=run();Path('docs/evidence/delivery-evaluation.json').write_text(json.dumps(r,indent=2));print(json.dumps(r,indent=2));raise SystemExit(r['passed']!=r['cases'])
