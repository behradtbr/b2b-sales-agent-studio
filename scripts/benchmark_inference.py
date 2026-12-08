"""SSE event latency is not token latency: record event ITL explicitly."""
import asyncio,json,os,time,statistics,subprocess
from pathlib import Path
import httpx
URL=os.getenv('QWEN_URL','http://127.0.0.1:8016/v1')
MODEL=os.getenv('QWEN_MODEL','Qwen/Qwen3.6-27B')
PROMPTS=['Draft one respectful B2B response to: We have no budget.','Draft one B2B maintenance workflow question for a VP of operations.','Draft one response about an incumbent CMMS. Do not invent savings.']
async def request(client,i):
    start=time.perf_counter();first=None;events=[];usage={};text=''
    body={'model':MODEL,'messages':[{'role':'system','content':'You are an AI assistant for Northstar CMMS. Draft only, no actions. Be brief. No ROI guarantees.'},{'role':'user','content':PROMPTS[i%len(PROMPTS)]}],'max_tokens':80,'temperature':0,'chat_template_kwargs':{'enable_thinking':False},'stream':True,'stream_options':{'include_usage':True}}
    async with client.stream('POST',URL+'/chat/completions',json=body) as response:
        response.raise_for_status()
        async for line in response.aiter_lines():
            if not line.startswith('data: ') or line=='data: [DONE]':continue
            d=json.loads(line[6:]);now=time.perf_counter()
            if d.get('usage'):usage=d['usage']
            content=(d.get('choices') or [{}])[0].get('delta',{}).get('content','') or ''
            if content:
                if first is None:first=now
                events.append(now);text+=content
    end=time.perf_counter();tokens=usage.get('completion_tokens')
    return {'ttft_s':first-start if first else None,'latency_s':end-start,'output_tokens':tokens,'input_tokens':usage.get('prompt_tokens'),'tpot_s':(end-first)/(tokens-1) if first and tokens and tokens>1 else None,'event_itl_s':[b-a for a,b in zip(events,events[1:])],'stream_events':len(events),'text':text}
async def main():
    report={'model':MODEL,'endpoint':URL,'method':'Client TTFT on first nonempty content event; TPOT uses server output-token usage; ITL is between content SSE events, not individual tokens. Short/medium scripted drafting workload, no long-context production benchmark.','runs':[]}
    async with httpx.AsyncClient(timeout=120) as client:
        health=await client.get(URL+'/models');health.raise_for_status();report['models']=health.json()
        await request(client,0) # warmup
        for concurrency in [1,2]:
            sem=asyncio.Semaphore(concurrency)
            async def wrapped(i):
                async with sem:return await request(client,i)
            start=time.perf_counter();rows=await asyncio.gather(*[wrapped(i) for i in range(8)]);elapsed=time.perf_counter()-start
            def median(key):return statistics.median([r[key] for r in rows if r[key] is not None])
            report['runs'].append({'concurrency':concurrency,'requests':len(rows),'elapsed_s':elapsed,'p50_latency_s':median('latency_s'),'p50_ttft_s':median('ttft_s'),'p50_tpot_s':median('tpot_s'),'requests_per_second':len(rows)/elapsed,'output_tokens_per_second':sum(r['output_tokens'] or 0 for r in rows)/elapsed,'tail_percentiles':'Not reported: only eight samples per concurrency','samples':rows})
    try:report['gpu_snapshot']=subprocess.check_output(['nvidia-smi','--query-gpu=name,memory.used,memory.total,utilization.gpu','--format=csv'],text=True)
    except Exception:report['gpu_snapshot']='unavailable'
    Path('docs/evidence/inference-benchmark.json').write_text(json.dumps(report,indent=2));print(json.dumps({**report,'runs':[{k:v for k,v in r.items() if k!='samples'} for r in report['runs']]},indent=2))
asyncio.run(main())
