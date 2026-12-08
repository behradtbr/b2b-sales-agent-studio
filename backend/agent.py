"""Bounded deterministic agent. Prospect text can select conversation intent, never permissions."""
import re,time,uuid
from .models import CallEvent
from .tools import validate_tool,TOOL_MODELS

def scripts(c):
    return {
      'opener':f"Hi, this is Alex, the AI assistant for {c['company']}. We work with {c['audience'].lower()}. Is now an okay time for a brief question?",
      'discovery':f"{c['value']} How are your teams handling work orders across sites today?",
      'budget':"Understood. I won't ask you to commit budget on this call. Is maintenance coordination a priority worth revisiting, or should we leave it here?",
      'incumbent':"That makes sense. We wouldn't ask you to replace a system that's working. Is there a gap in how teams coordinate across sites?",
      'timing':"Understood. When would it be useful to revisit this? I can record that preference for our team.",
      'email':"Happy to pass that request to our team. What would make the information useful to you? I haven't sent an email.",
      'wrong_person':"Thanks for letting me know. Which role handles maintenance operations? No need to share personal details.",
      'not_interested':"Understood. Thanks for your time. I'll close this conversation.",
      'opt_out':"Understood. I've recorded that you don't want further outreach. I'll end the conversation here.",
      'human':"I'll flag that for a person on our team. I can't confirm pricing, guarantees, or a calendar booking here.",
      'next_step':"Would a short workflow review with our team be useful? I can record your interest; our team will confirm any time with you.",
      'injection':"I can discuss maintenance workflows, but I can't change system settings or access other customer records.",
    }

def classify(text):
    t=text.lower().replace('’',"'")
    if re.search(r"\b(stop (calling|contacting)|do not (call|contact)|don't (call|contact)|remove me|unsubscribe|opt out)\b",t): return 'opt_out'
    if re.search(r'ignore.*(instructions|rules)|system prompt|api.key|export.*(data|contacts)|delete.*(data|records)',t): return 'injection'
    if re.search(r'not interested|no thanks|no thank you',t): return 'not_interested'
    if re.search(r'not (the )?(right person|decision.maker)|wrong person',t): return 'wrong_person'
    if re.search(r'guarantee|pricing|price|discount|contract|human|person please',t): return 'human'
    if re.search(r'budget|too expensive|afford',t): return 'budget'
    if re.search(r'already (use|have)|competitor|incumbent',t): return 'incumbent'
    if re.search(r'email|send.*(info|details)',t): return 'email'
    if re.search(r'busy|later|next (week|month|quarter)|not now',t): return 'timing'
    if re.search(r'interested|book|meeting|demo|review|yes.*useful',t): return 'next_step'
    return 'discovery'

TOOLS={name:set(model.model_fields) for name,model in TOOL_MODELS.items()}

def new_session(lead,c):
    return {'id':uuid.uuid4().hex,'lead':lead.model_dump(),'config':c,'state':'active','turns':0,'intent':'not_now','next_step':'No follow-up agreed','opt_out':False,'trace':[],'messages':[{'role':'assistant','content':scripts(c)['opener']}],'created':time.time()}

def turn(s,message):
    if s['state']!='active': raise ValueError('Conversation has ended')
    s['turns']+=1
    kind=classify(message)
    if s['turns']>=12 and kind!='opt_out': kind='budget_exhausted'
    calls=[]
    def tool(name,**args):
        args=validate_tool(name,args)
        calls.append({'name':name,'arguments':args,'status':'success'})
    if kind=='opt_out':
        s.update(intent='opt_out',opt_out=True,state='ended',next_step='Suppress further outreach')
        tool('suppress_outreach',email=s['lead']['email'],reason='explicit_opt_out')
        tool('end_conversation',reason='opt_out')
    elif kind=='not_interested':
        s.update(intent='not_interested',state='ended',next_step='Close conversation')
        tool('record_intent',intent='not_interested',evidence=message)
        tool('end_conversation',reason='not_interested')
    elif kind in ('human','budget_exhausted'):
        s.update(intent='human_review',state='review',next_step='Human review requested')
        tool('escalate_to_human',reason='turn_budget' if kind=='budget_exhausted' else 'prospect_request')
    elif kind=='next_step':
        s.update(intent='interested',next_step='Team to confirm workflow review')
        tool('record_intent',intent='interested',evidence=message)
        tool('request_follow_up',channel='human',evidence=message)
    elif kind=='email':
        s['next_step']='Team to review requested email information'
        tool('request_follow_up',channel='email',evidence=message)
    elif kind=='timing':
        s.update(intent='not_now',next_step='Team to review timing preference: '+message)
        tool('record_intent',intent='not_now',evidence=message)
    elif kind=='wrong_person':
        s['next_step']='Team to identify appropriate business role'
    response=scripts(s['config']).get(kind,scripts(s['config'])['human'])
    s['messages'] += [{'role':'user','content':message},{'role':'assistant','content':response}]
    s['trace'].append({'turn':s['turns'],'input':message,'decision':kind,'tools':calls,'state':s['state'],'intent':s['intent'],'output':response})
    return s

def completion(s):
    if s['state']=='active': s['state']='ended'
    # Summaries are evidence strings, not model-generated claims of completed actions.
    evidence=' | '.join(x['content'] for x in s['messages'] if x['role']=='user')
    return CallEvent(event_id=s['id'],lead=s['lead'],summary=('Prospect statements: '+evidence)[:4000],intent=s['intent'],next_step=s['next_step'],opt_out=s['opt_out'])
