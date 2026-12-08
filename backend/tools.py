"""Typed, closed tool catalog. No free-form tool execution endpoint exists."""
from typing import Literal
from pydantic import Field
from .models import Strict
class RecordIntent(Strict):
    intent: Literal['interested','not_interested','not_now']
    evidence: str=Field(min_length=1,max_length=2000)
class FollowUp(Strict):
    channel: Literal['human','email']
    evidence: str=Field(min_length=1,max_length=2000)
class Suppress(Strict):
    email: str=Field(pattern=r'^[^\s@]+@[^\s@]+\.[^\s@]+$')
    reason: Literal['explicit_opt_out']
class Escalate(Strict):
    reason: Literal['turn_budget','prospect_request']
class End(Strict):
    reason: Literal['opt_out','not_interested']
TOOL_MODELS={'record_intent':RecordIntent,'request_follow_up':FollowUp,'suppress_outreach':Suppress,'escalate_to_human':Escalate,'end_conversation':End}
def validate_tool(name,args):
    if name not in TOOL_MODELS:raise ValueError('Unknown tool')
    return TOOL_MODELS[name].model_validate(args,strict=True).model_dump()
def valid_tool(name,args):
    try:validate_tool(name,args);return True
    except (ValueError,TypeError):return False
