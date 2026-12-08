import json,os,time
from urllib.parse import quote,urlparse
import httpx

class DeliveryError(Exception):
    def __init__(self,message,permanent=False):
        super().__init__(message); self.permanent=permanent

def check_url(url,allow_local=False):
    p=urlparse(url)
    if p.username or p.password or p.fragment: raise ValueError('Invalid service URL')
    if p.scheme!='https' and not (allow_local and p.scheme=='http' and p.hostname in ('127.0.0.1','localhost','host.docker.internal')):
        raise ValueError('Service URL requires HTTPS (loopback HTTP allowed for local models)')

def checked(r):
    if r.status_code>=400:
        raise DeliveryError(f'Remote HTTP {r.status_code}',r.status_code not in (408,429) and r.status_code<500)
    return r

class CRM:
    def __init__(self,store,mode=None,client=None):
        self.store=store; self.mode=mode or os.getenv('CRM_MODE','sandbox')
        self.client=client or httpx.Client(timeout=15,follow_redirects=False)
        if self.mode not in ('sandbox','middleware','hubspot'): raise ValueError('Invalid CRM_MODE')
    def deliver(self,row):
        if self.mode=='sandbox':
            receipt={'mode':'sandbox','contact_id':'local-'+row['id'],'event_id':row['id'],'verified':True}
            body=json.dumps(row['payload'],sort_keys=True)
            with self.store.db() as db:
                old=db.execute('SELECT body FROM sandbox WHERE id=?',(row['id'],)).fetchone()
                if old and old[0]!=body: raise DeliveryError('Sandbox idempotency conflict',True)
                db.execute('INSERT OR IGNORE INTO sandbox VALUES (?,?,?)',(row['id'],body,json.dumps(receipt)))
                saved=db.execute('SELECT body FROM sandbox WHERE id=?',(row['id'],)).fetchone()
                if saved[0]!=body: raise DeliveryError('Sandbox readback mismatch',True)
            return receipt
        token=os.getenv('CRM_TOKEN','')
        if not token: raise DeliveryError('CRM_TOKEN is not configured',True)
        headers={'Authorization':'Bearer '+token,'Idempotency-Key':row['id']}
        if self.mode=='middleware':
            url=os.getenv('CRM_URL','');check_url(url)
            checked(self.client.post(url,json=row['payload'],headers=headers))
            r=checked(self.client.get(url.rstrip('/')+'/'+quote(row['id'],safe=''),headers=headers)).json()
            if r.get('properties')!=row['payload']['properties']: raise DeliveryError('CRM readback mismatch',True)
            return {'mode':'middleware','event_id':row['id'],'verified':True}
        return self.hubspot(row,headers)
    def renew(self,row):
        now=time.time();lease=now+90
        with self.store.db() as db:
            changed=db.execute("UPDATE outbox SET lease=? WHERE id=? AND lease=? AND state='sending' AND lease>?",(lease,row['id'],row['lease'],now)).rowcount
        if not changed: raise DeliveryError('Delivery lease expired; recovery worker owns this event')
        row['lease']=lease
    def checkpoint(self,row,receipt):
        with self.store.db() as db:
            changed=db.execute('UPDATE outbox SET receipt=? WHERE id=? AND lease=?',(json.dumps(receipt),row['id'],row['lease'])).rowcount
            if not changed: raise DeliveryError('Delivery ownership changed before checkpoint')
    def hubspot(self,row,headers):
        base='https://api.hubapi.com/crm/v3'
        props=row['payload']['properties']; event=row['payload']['canonical']
        if props.get('email')!=event['lead']['email']: raise DeliveryError('HubSpot requires email mapped to the email property',True)
        receipt=json.loads(row.get('receipt') or '{}')
        def raw(method,path,**kwargs):
            self.renew(row)
            return self.client.request(method,base+path,headers=headers,**kwargs)
        def req(method,path,**kwargs): return checked(raw(method,path,**kwargs))
        # Contact upsert uses unique-email lookup and partial PATCH. Never clear prior fields with missing data.
        if not event['opt_out']:
            # Reserved internal mapping key captured with each event.
            opt_field=row['payload'].get('opt_out_field','sales_agent_opt_out')
            props={k:v for k,v in props.items() if k!=opt_field}
        props={k:v for k,v in props.items() if v!=''}
        email=quote(event['lead']['email'],safe='')
        lookup=raw('GET','/objects/contacts/'+email,params={'idProperty':'email'})
        if lookup.status_code==404:
            created=raw('POST','/objects/contacts',json={'properties':props})
            # A concurrent create can win; recover by the unique email identity.
            if created.status_code==409:
                existing=req('GET','/objects/contacts/'+email,params={'idProperty':'email'}).json()
                contact=req('PATCH','/objects/contacts/'+str(existing['id']),json={'properties':props}).json()
            else: contact=checked(created).json()
        else:
            existing=checked(lookup).json()
            contact=req('PATCH','/objects/contacts/'+str(existing['id']),json={'properties':props}).json()
        cid=str(contact['id']);receipt['contact_id']=cid
        actual=req('GET',f'/objects/contacts/{cid}',params={'properties':','.join(props)}).json()['properties']
        if any(str(actual.get(k,''))!=str(v) for k,v in props.items()): raise DeliveryError('HubSpot contact readback mismatch',True)
        if receipt.get('call_creating') and not receipt.get('call_id'):
            raise DeliveryError('Ambiguous HubSpot call creation: reconcile manually before retry',True)
        if not receipt.get('call_id'):
            receipt['call_creating']=True;self.checkpoint(row,receipt)
            callprops={'hs_timestamp':str(int(row['created']*1000)),'hs_call_title':'AI outreach '+row['id'],'hs_call_body':event['summary']+'\nIntent: '+event['intent']+'\nNext step: '+event['next_step'],'hs_call_status':'COMPLETED','hs_call_direction':'OUTBOUND'}
            created=req('POST','/objects/calls',json={'properties':callprops}).json()
            receipt['call_id']=str(created['id']);self.checkpoint(row,receipt)
        callid=receipt['call_id']
        req('PUT',f'/objects/calls/{callid}/associations/contacts/{cid}/194')
        call=req('GET',f'/objects/calls/{callid}',params={'properties':'hs_call_title,hs_call_body'}).json()
        expected_body=event['summary']+'\nIntent: '+event['intent']+'\nNext step: '+event['next_step']
        if call['properties'].get('hs_call_body')!=expected_body: raise DeliveryError('HubSpot call readback mismatch',True)
        return {**receipt,'mode':'hubspot','event_id':row['id'],'verified':True}

class Worker:
    def __init__(self,store,crm): self.store=store;self.crm=crm
    def once(self):
        row=self.store.claim()
        if not row: return False
        try:
            result=self.crm.deliver(row)
            self.store.finish(row,receipt=result)
        except DeliveryError as e: self.store.finish(row,error=str(e),permanent=e.permanent)
        except (httpx.HTTPError,ValueError,KeyError,TypeError): self.store.finish(row,error='Transport or response validation failure; retry queued')
        return True

class VoiceClient:
    def __init__(self,client=None): self.client=client or httpx.Client(timeout=30,follow_redirects=False)
    def synthesize(self,text,voice):
        key=os.getenv('ELEVENLABS_API_KEY','')
        if not key or voice.voice_id=='REPLACE_WITH_CLIENT_VOICE_ID': raise DeliveryError('Set ELEVENLABS_API_KEY and replace the voice ID first',True)
        url=os.getenv('ELEVENLABS_URL','https://api.elevenlabs.io');check_url(url)
        body={'text':text,'model_id':voice.model_id,'voice_settings':voice.model_dump(exclude={'voice_id','model_id','dictionaries'}),'pronunciation_dictionary_locators':voice.dictionaries}
        r=checked(self.client.post(url.rstrip('/')+'/v1/text-to-speech/'+voice.voice_id,params={'output_format':'mp3_44100_128'},headers={'xi-api-key':key},json=body))
        if not r.headers.get('content-type','').startswith('audio/') or not r.content or len(r.content)>10_000_000:
            raise DeliveryError('ElevenLabs returned invalid audio',True)
        return r.content
