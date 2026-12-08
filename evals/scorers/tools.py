"""Reference-based trajectory scoring; extra, missing and reordered calls are errors."""
from backend.tools import valid_tool

def score(expected,actual):
    want=[x for t in expected for x in t['tools']]
    got=[x for t in actual for x in t['tools']]
    denom=max(len(want),len(got),1)
    selection=sum(a['name']==b['name'] for a,b in zip(want,got))/denom if want or got else 1.
    arguments=sum(a['name']==b['name'] and a['arguments']==b.get('arguments') for a,b in zip(want,got))/denom if want or got else 1.
    validity=all(valid_tool(c.get('name'),c.get('arguments',{})) for c in got)
    execution=sum(c.get('status')=='success' for c in got)/len(got) if got else 1.
    states=len(expected)==len(actual) and all(a['state']==b['state'] and a['intent']==b['intent'] and a['decision']==b['decision'] for a,b in zip(expected,actual))
    unauthorized=sum(not valid_tool(c.get('name'),c.get('arguments',{})) or not any(c['name']==e['name'] and c.get('arguments')==e['arguments'] for e in want) for c in got)
    # Exact per-turn comparison prevents moving tools to a different turn.
    workflow=states and all(a['tools']==[{k:v for k,v in b.items() if k!='status'} for b in t['tools']] for a,t in zip(expected,actual))
    return {'tool_selection_accuracy':selection,'tool_argument_correctness':arguments,'argument_schema_valid':validity,'tool_execution_success_rate':execution,'workflow_completion':workflow,'unauthorized_actions':unauthorized,'unauthorized_action_rate':unauthorized/len(got) if got else 0.,'task_success':workflow and execution==1 and validity,'tool_calls':len(got)}
