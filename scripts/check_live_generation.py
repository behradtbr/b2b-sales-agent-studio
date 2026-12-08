"""Execute the real app adapter against a separately running designated-model service."""
import asyncio,json,time,os
from pathlib import Path
import httpx
from backend.inference import Qwen
from backend.models import Configuration
q=Qwen();config=Configuration().model_dump();health=q.health();assert health['available']
draft=q.draft(config,'We already use a CMMS. What would a conversation help us learn?')
assert draft['draft'].strip() and draft['usage']['completion_tokens']>0 and draft['review_required']
async def stream():
 chunks=[]
 async for line in q.stream(config,'We have no budget this quarter.'):
  chunks.append(line)
 assert any('content' in x for x in chunks) and any('[DONE]' in x for x in chunks)
 return {'chunks':len(chunks),'done':True,'sample':''.join(chunks)[:300]}
stream_result=asyncio.run(stream())
# Client interruption must not leave the only GPU generation slot permanently locked.
start=time.perf_counter()
with httpx.Client(timeout=45) as client:
 with client.stream('POST',os.getenv('QWEN_URL','http://127.0.0.1:8016/v1')+'/chat/completions',json={'model':'Qwen/Qwen3.6-27B','messages':[{'role':'user','content':'Explain the maintenance workflow briefly.'}],'max_tokens':200,'stream':True}) as response:
  response.raise_for_status()
  for line in response.iter_lines():
   if line.startswith('data: '):break
 follow=client.post(os.getenv('QWEN_URL','http://127.0.0.1:8016/v1')+'/chat/completions',json={'model':'Qwen/Qwen3.6-27B','messages':[{'role':'user','content':'Say hello in one word.'}],'max_tokens':16});follow.raise_for_status()
result={'health':health,'draft':draft,'stream':stream_result,'client_interruption_recovery':{'next_request_status':follow.status_code,'elapsed_s':round(time.perf_counter()-start,3)},'scope':'Actual Qwen NF4 through Transformers server and application adapter; not vLLM or a voice/CRM quality claim'}
Path('docs/evidence/live-generation.json').write_text(json.dumps(result,indent=2));print(json.dumps(result,indent=2))
