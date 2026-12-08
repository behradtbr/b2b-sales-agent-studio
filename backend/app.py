import asyncio,json,os,secrets,time,threading
from collections import defaultdict,deque
from contextlib import asynccontextmanager
from pathlib import Path
from fastapi import FastAPI,Depends,HTTPException,Header,Request
from fastapi.responses import FileResponse,Response,StreamingResponse
from fastapi.staticfiles import StaticFiles
from .models import Configuration,CallEvent,Start,Turn,Sample,Review
from .store import Store
from .agent import new_session,turn,completion,scripts
from .integrations import CRM,Worker,VoiceClient,DeliveryError
from .inference import Qwen

ROOT=Path(__file__).resolve().parents[1]

def create_app(store=None,crm=None,background=True):
    store=store or Store(os.getenv('SALES_DB','runtime/sales.sqlite3'))
    token=os.getenv('SALES_OPERATOR_TOKEN','')
    if len(token)<20: raise RuntimeError('Set SALES_OPERATOR_TOKEN to at least 20 characters')
    worker=Worker(store,crm or CRM(store)); lock=threading.Lock(); requests=defaultdict(deque)
    @asynccontextmanager
    async def lifespan(app):
        async def loop():
            while True:
                worked=False
                try: worked=await asyncio.to_thread(worker.once)
                except Exception: # Keep the runner alive; expired leases recover unfinished attempts.
                    import logging;logging.exception('CRM worker failure')
                if not worked: await asyncio.sleep(.5)
        task=asyncio.create_task(loop()) if background else None
        yield
        if task:
            task.cancel()
            try: await task
            except asyncio.CancelledError: pass
    app=FastAPI(title='Northstar Sales Desk',lifespan=lifespan)
    app.state.store=store;app.state.worker=worker
    def authorize(authorization:str=Header(default='')):
        if not secrets.compare_digest(authorization,'Bearer '+token): raise HTTPException(401,'Operator token required')
    def ingress(authorization:str=Header(default='')):
        other=os.getenv('SALES_INGRESS_TOKEN','')
        if not secrets.compare_digest(authorization,'Bearer '+token) and not (other and secrets.compare_digest(authorization,'Bearer '+other)):
            raise HTTPException(401,'Event token required')
    @app.middleware('http')
    async def guard(request:Request,call_next):
        try:
            length=int(request.headers.get('content-length','0') or 0)
        except ValueError: return Response('Invalid content length',400)
        if length>100_000: return Response('Request too large',413)
        if request.url.path.startswith('/api/'):
            # Single-process guard; use an ingress limiter when scaling horizontally.
            now=time.monotonic(); key=request.client.host if request.client else 'local'
            recent=requests[key]
            while recent and recent[0]<now-60: recent.popleft()
            if len(recent)>=180: return Response('Too many requests; retry in a minute',429,headers={'Retry-After':'60'})
            recent.append(now)
        chunks=[];size=0
        async for chunk in request.stream():
            size+=len(chunk)
            if size>100_000: return Response('Request too large',413)
            chunks.append(chunk)
        request._body=b''.join(chunks)
        response=await call_next(request)
        response.headers.update({'X-Content-Type-Options':'nosniff','Referrer-Policy':'no-referrer','Cache-Control':'no-store','Content-Security-Policy':"default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; media-src 'self' blob:; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'"})
        return response
    @app.get('/health')
    def health(): return {'status':'ok'}
    @app.get('/api/status',dependencies=[Depends(authorize)])
    def status():
        return {'crm_mode':worker.crm.mode,'voice_configured':bool(os.getenv('ELEVENLABS_API_KEY')) and store.config()['voice']['voice_id']!='REPLACE_WITH_CLIENT_VOICE_ID','generation':Qwen().health(),'deliveries':store.deliveries()}
    @app.get('/api/config',dependencies=[Depends(authorize)])
    def get_config(): return store.config()
    @app.put('/api/config',dependencies=[Depends(authorize)])
    def save_config(c:Configuration): return store.save_config(c)
    @app.get('/api/scripts',dependencies=[Depends(authorize)])
    def get_scripts(): return scripts(store.config())
    @app.get('/api/export',dependencies=[Depends(authorize)])
    def export():
        return Response(json.dumps({'configuration':store.config(),'scripts':scripts(store.config())},indent=2),media_type='application/json',headers={'Content-Disposition':'attachment; filename="northstar-handover.json"'})
    @app.get('/api/sessions',dependencies=[Depends(authorize)])
    def list_sessions(): return store.sessions()
    @app.get('/api/sessions/{id}',dependencies=[Depends(authorize)])
    def get_session(id:str):
        s=store.session(id)
        if not s: raise HTTPException(404,'Conversation not found')
        return s
    @app.post('/api/sessions',dependencies=[Depends(authorize)])
    def start(p:Start):
        if store.suppressed(p.lead.email): raise HTTPException(409,'This contact has opted out of outreach')
        s=new_session(p.lead,store.config());store.save_session(s);return s
    @app.post('/api/sessions/{id}/turn',dependencies=[Depends(authorize)])
    def next_turn(id:str,p:Turn):
        with lock:
            s=store.session(id)
            if not s: raise HTTPException(404,'Conversation not found')
            if store.suppressed(s['lead']['email']) and not s['opt_out']: raise HTTPException(409,'Contact has opted out in another conversation')
            try: turn(s,p.message)
            except ValueError as e: raise HTTPException(409,str(e))
            if s['opt_out']: store.suppress(s['lead']['email'])
            store.save_session(s)
            return s
    @app.post('/api/sessions/{id}/complete',dependencies=[Depends(authorize)])
    def complete(id:str):
        with lock:
            s=store.session(id)
            if not s: raise HTTPException(404,'Conversation not found')
            event=completion(s)
            try: created=store.accept(event,s['config'],session=s)
            except ValueError as e: raise HTTPException(409,str(e))
            store.save_session(s)
        worker.once()
        return {'event_id':id,'created':created,'deliveries':store.deliveries()}
    @app.post('/api/events',dependencies=[Depends(ingress)],status_code=202)
    def event(p:CallEvent):
        try: created=store.accept(p,store.config())
        except ValueError as e: raise HTTPException(409,str(e))
        # Durable receipt is returned independently of remote availability.
        return {'event_id':p.event_id,'created':created,'accepted':True}
    @app.get('/api/deliveries',dependencies=[Depends(authorize)])
    def deliveries(): return store.deliveries()
    @app.post('/api/deliveries/{id}/retry',dependencies=[Depends(authorize)])
    def retry(id:str):
        if not store.retry(id): raise HTTPException(409,'Only failed deliveries can be retried')
        worker.once();return store.deliveries()
    @app.get('/api/sandbox/{id}',dependencies=[Depends(authorize)])
    def sandbox(id:str):
        with store.db() as db: r=db.execute('SELECT body FROM sandbox WHERE id=?',(id,)).fetchone()
        if not r: raise HTTPException(404,'Sandbox record not found')
        return json.loads(r[0])
    @app.post('/api/voice/sample',dependencies=[Depends(authorize)])
    def sample(p:Sample):
        try: audio=VoiceClient().synthesize(p.text,Configuration(**{k:v for k,v in store.config().items() if k!='version'}).voice)
        except (DeliveryError,ValueError) as e: raise HTTPException(409,str(e))
        except Exception: raise HTTPException(502,'Voice service unavailable; check configuration and retry')
        return Response(audio,media_type='audio/mpeg')
    @app.post('/api/voice/reviews',dependencies=[Depends(authorize)])
    def review(p:Review):
        with store.db() as db: db.execute('INSERT INTO reviews(body,created) VALUES (?,?)',(p.model_dump_json(),time.time()))
        return {'saved':True,'voice_acceptance':'Pending blinded comparison with human SDR samples'}
    @app.post('/api/draft',dependencies=[Depends(authorize)])
    def draft(p:Turn):
        try: return Qwen().draft(store.config(),p.message)
        except Exception: raise HTTPException(503,'Designated Qwen endpoint unavailable; approved scripts remain usable')
    @app.post('/api/draft/stream',dependencies=[Depends(authorize)])
    def stream_draft(p:Turn):
        return StreamingResponse(Qwen().stream(store.config(),p.message),media_type='text/event-stream')
    @app.post('/api/evaluations',dependencies=[Depends(authorize)])
    def evaluate():
        from evals.run import run
        return run()
    @app.get('/')
    def index(): return FileResponse(ROOT/'frontend/index.html')
    app.mount('/assets',StaticFiles(directory=ROOT/'frontend'),name='assets')
    return app
