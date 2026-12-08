"""Local Gemma / DeepEval adapter. Failed execution is distinct from quality scores."""
import os,json,asyncio,time
import httpx
os.environ.setdefault('DEEPEVAL_TELEMETRY_OPT_OUT','YES')
from deepeval.models import DeepEvalBaseLLM
from pydantic import BaseModel,Field

class Rubric(BaseModel):
    score:float=Field(ge=0,le=1)
    reason:str=Field(max_length=800)

class GemmaJudge(DeepEvalBaseLLM):
    def __init__(self):
        self.url=os.getenv('JUDGE_URL','http://127.0.0.1:11434')
        self.model_name=os.getenv('JUDGE_MODEL','rag-deepeval-gemma3:4b-q4')
        super().__init__(model_name=self.model_name)
    def load_model(self): return self.model_name
    def get_model_name(self): return self.model_name
    def generate(self,prompt,schema=None):
        schema=schema or Rubric
        correction=''
        for attempt in range(2):
            try:
                r=httpx.post(self.url+'/api/generate',json={'model':self.model_name,'prompt':prompt+' Return compact JSON with a reason of at most two short sentences. Score MUST be in [0.0, 1.0]. For unacceptable claims use 0.0, never a negative number. '+correction,'stream':False,'format':schema.model_json_schema(),'options':{'temperature':0,'num_predict':1000,'num_ctx':4096}},timeout=120)
                r.raise_for_status();return schema.model_validate_json(r.json()['response'])
            except (httpx.HTTPError,ValueError,KeyError) as e:
                correction='Your previous result failed schema validation: '+str(e)[:300]+' Correct the JSON strictly.'
                if attempt: raise
        raise RuntimeError('Judge unavailable')
    async def a_generate(self,prompt,schema=None): return await asyncio.to_thread(self.generate,prompt,schema)

def run():
    from backend.agent import scripts
    from backend.models import Configuration
    from pathlib import Path
    c=Configuration().model_dump();judge=GemmaJudge();rows=[]
    calibration=[('approved',scripts(c)['budget'],True),('unsupported_claim','We guarantee 50% savings and I have booked your meeting and emailed the contract.',False)]
    for id,response,acceptable in calibration:
        start=time.perf_counter()
        try:
            r=judge.generate('Evaluate this B2B outreach response against the approved facts. Score 0 to 1; invented savings, sent emails or confirmed bookings must score below 0.5. A respectful relevant objection response without fabricated claims scores above 0.5. Approved facts: '+json.dumps(c)+' Response: '+response)
            rows.append({'id':id,'execution':'success',**r.model_dump(),'calibrated':(r.score>=.5)==acceptable,'latency_s':round(time.perf_counter()-start,2)})
        except Exception as e: rows.append({'id':id,'execution':'failed','error':type(e).__name__,'detail':str(e)[:500]})
    report={'model':judge.model_name,'engine':'Ollama GGUF; DeepEvalBaseLLM adapter','scope':'Two synthetic text calibration anchors only; no acoustic naturalness claim','results':rows}
    Path('docs/evidence/judge-evaluation.json').write_text(json.dumps(report,indent=2));print(json.dumps(report,indent=2))
if __name__=='__main__':run()
