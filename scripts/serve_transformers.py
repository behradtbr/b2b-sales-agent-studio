"""Private local fallback for reviewed Qwen drafts. One GPU generation at a time.
This is explicitly a Transformers server, not vLLM or a production serving claim.
"""
import os,json,time,threading,uuid,queue,asyncio
os.environ.update(HF_HUB_OFFLINE='1',TRANSFORMERS_OFFLINE='1',DO_NOT_TRACK='1')
from contextlib import asynccontextmanager
from typing import Literal
import torch
from transformers import AutoModelForImageTextToText,AutoTokenizer,BitsAndBytesConfig,TextIteratorStreamer,StoppingCriteria,StoppingCriteriaList
from fastapi import FastAPI,HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel,Field,ConfigDict
MODEL='Qwen/Qwen3.6-27B';state={};lock=threading.Lock()
class Message(BaseModel):
    role:Literal['system','user','assistant']
    content:str=Field(max_length=6000)
class Completion(BaseModel):
    model_config=ConfigDict(extra='forbid')
    model:Literal['Qwen/Qwen3.6-27B']
    messages:list[Message]=Field(min_length=1,max_length=24)
    temperature:float=Field(default=0,ge=0,le=1)
    max_tokens:int=Field(default=200,ge=1,le=256)
    stream:bool=False
    stream_options:dict|None=None
    chat_template_kwargs:dict|None=None
@asynccontextmanager
async def lifespan(app):
    path=os.environ['QWEN_MODEL_PATH']
    state['tokenizer']=AutoTokenizer.from_pretrained(path,local_files_only=True)
    state['model']=AutoModelForImageTextToText.from_pretrained(path,local_files_only=True,device_map={'':0},dtype=torch.bfloat16,quantization_config=BitsAndBytesConfig(load_in_4bit=True,bnb_4bit_quant_type='nf4',bnb_4bit_compute_dtype=torch.bfloat16),attn_implementation='sdpa').eval()
    yield
app=FastAPI(lifespan=lifespan,title='Private Transformers Qwen NF4 draft server')
@app.get('/v1/models')
def models():return {'object':'list','data':[{'id':MODEL,'object':'model','owned_by':'local-transformers-nf4'}]}
class Cancel(StoppingCriteria):
    def __init__(self,event):self.event=event
    def __call__(self,input_ids,scores,**kwargs):return self.event.is_set()
@app.post('/v1/chat/completions')
def complete(p:Completion):
    tokenizer=state['tokenizer'];model=state['model']
    # Generation instructions cannot enable tool execution; this endpoint only returns text.
    inputs=tokenizer.apply_chat_template([m.model_dump() for m in p.messages],tokenize=True,return_tensors='pt',return_dict=True,add_generation_prompt=True,enable_thinking=False)
    input_tokens=inputs['input_ids'].shape[1]
    if input_tokens+p.max_tokens>4096:raise HTTPException(422,'Context budget exceeded')
    if not p.stream:
        if not lock.acquire(timeout=10):raise HTTPException(429,'Generation busy; retry later')
        try:
            with torch.inference_mode():out=model.generate(**inputs.to('cuda'),max_new_tokens=p.max_tokens,do_sample=p.temperature>0,temperature=p.temperature if p.temperature else None)
            tokens=out[0,input_tokens:];text=tokenizer.decode(tokens,skip_special_tokens=True)
            return {'id':uuid.uuid4().hex,'object':'chat.completion','model':MODEL,'choices':[{'index':0,'message':{'role':'assistant','content':text},'finish_reason':'length' if len(tokens)==p.max_tokens else 'stop'}],'usage':{'prompt_tokens':input_tokens,'completion_tokens':len(tokens),'total_tokens':input_tokens+len(tokens)}}
        finally:lock.release()
    async def stream():
        cancel=threading.Event();output={};errors=[]
        deadline=time.monotonic()+10
        while not lock.acquire(blocking=False):
            if time.monotonic()>deadline:
                yield 'event: error\ndata: {"error":"Generation busy"}\n\n';return
            await asyncio.sleep(.05)
        streamer=TextIteratorStreamer(tokenizer,skip_prompt=True,skip_special_tokens=True,timeout=45)
        def generate():
            try:
                with torch.inference_mode():output['tokens']=model.generate(**inputs.to('cuda'),max_new_tokens=p.max_tokens,do_sample=p.temperature>0,temperature=p.temperature if p.temperature else None,streamer=streamer,stopping_criteria=StoppingCriteriaList([Cancel(cancel)]))
            except Exception as e:errors.append(type(e).__name__);streamer.end()
            finally:
                # The producer owns/relinquishes the GPU slot even if the consumer disconnects.
                lock.release()
        thread=threading.Thread(target=generate,daemon=True)
        try:thread.start()
        except Exception:
            lock.release();raise
        sentinel=object()
        def next_chunk():
            try:return next(streamer)
            except StopIteration:return sentinel
        try:
            while True:
                text=await asyncio.to_thread(next_chunk)
                if text is sentinel:break
                if text:yield 'data: '+json.dumps({'choices':[{'index':0,'delta':{'content':text}}]})+'\n\n'
            await asyncio.to_thread(thread.join,5)
            if errors or 'tokens' not in output:
                yield 'event: error\ndata: {"error":"Generation failed"}\n\n';return
            count=output['tokens'].shape[1]-input_tokens
            yield 'data: '+json.dumps({'choices':[],'usage':{'prompt_tokens':input_tokens,'completion_tokens':count,'total_tokens':input_tokens+count}})+'\n\n'
            yield 'data: [DONE]\n\n'
        except queue.Empty:
            yield 'event: error\ndata: {"error":"Generation timeout"}\n\n'
        finally:
            cancel.set()
    return StreamingResponse(stream(),media_type='text/event-stream')
if __name__=='__main__':
    import uvicorn
    uvicorn.run(app,host='127.0.0.1',port=int(os.getenv('QWEN_PORT','8016')))
