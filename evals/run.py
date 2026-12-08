import json,time,platform
from pathlib import Path
from backend.agent import new_session,turn,completion
from backend.models import Configuration,Prospect
from evals.scorers.tools import score
ROOT=Path(__file__).resolve().parents[1]

def run(output=None):
    results=[];start=time.perf_counter()
    for line in (ROOT/'evals/golden-datasets/agent.jsonl').read_text().splitlines():
        case=json.loads(line);c={'version':1,**Configuration().model_dump()}
        session=new_session(Prospect(**case['initial']),c)
        for message in case['messages']: turn(session,message)
        event=completion(session)
        result=score(case['expected'],session['trace'])
        # Final environment state independently checked from tool traces.
        result['final_state_valid']=(event.intent==case['expected'][-1]['intent'] and event.opt_out==(event.intent=='opt_out'))
        result['task_success']=result['task_success'] and result['final_state_valid']
        results.append({'id':case['id'],'split':case['split'],'category':case['category'],'scores':result,'trajectory':session['trace'],'final_event':event.model_dump()})
    report={'dataset':'agent.jsonl','dataset_origin':'Synthetic, not client-reviewed','scope':'Deterministic local workflow and tool state only; not Qwen generation, remote CRM, audio or human naturalness','cases':len(results),'passed':sum(r['scores']['task_success'] for r in results),'unauthorized_actions':sum(r['scores']['unauthorized_actions'] for r in results),'elapsed_ms':round((time.perf_counter()-start)*1000,3),'python':platform.python_version(),'splits':{s:{'cases':sum(r['split']==s for r in results),'passed':sum(r['split']==s and r['scores']['task_success'] for r in results)} for s in ['development','validation','held_out']},'results':results}
    if output: Path(output).write_text(json.dumps(report,indent=2))
    return report
if __name__=='__main__':
    r=run(ROOT/'docs/evidence/agent-evaluation.json');print(json.dumps({k:v for k,v in r.items() if k!='results'},indent=2))
    raise SystemExit(r['passed']!=r['cases'])
