from typing import Literal
from pydantic import BaseModel, Field, ConfigDict, field_validator, model_validator
import re

class Strict(BaseModel):
    model_config = ConfigDict(extra='forbid')

class Voice(Strict):
    voice_id: str = Field(default='REPLACE_WITH_CLIENT_VOICE_ID', pattern=r'^[A-Za-z0-9_-]{1,100}$')
    model_id: Literal['eleven_multilingual_v2'] = 'eleven_multilingual_v2'
    stability: float = Field(default=.55, ge=0, le=1)
    similarity_boost: float = Field(default=.75, ge=0, le=1)
    style: float = Field(default=.12, ge=0, le=1)
    speed: float = Field(default=.96, ge=.7, le=1.2)
    use_speaker_boost: bool = True
    dictionaries: list[dict[str,str]] = Field(default_factory=list, max_length=3)

    @field_validator('dictionaries')
    @classmethod
    def dictionaries_valid(cls, value):
        for d in value:
            if set(d) != {'pronunciation_dictionary_id','version_id'} or not all(re.fullmatch(r'[A-Za-z0-9_-]{1,100}', v) for v in d.values()):
                raise ValueError('Each dictionary requires pronunciation_dictionary_id and version_id')
        return value

FIELDS = {'email','firstname','lastname','company','jobtitle','phone','summary','intent','next_step','opt_out','event_id'}
class Configuration(Strict):
    company: str = Field(default='Northstar Maintenance Cloud', min_length=2, max_length=120)
    product: str = Field(default='Northstar CMMS', min_length=2, max_length=120)
    audience: str = Field(default='Operations and maintenance leaders at multi-site manufacturers', min_length=5,max_length=500)
    value: str = Field(default='Bring work orders, preventive maintenance and asset history into one shared workflow, so plant teams spend less time chasing updates.',min_length=10,max_length=1500)
    proof: str = Field(default='No quantified ROI claims are approved. Offer a workflow review rather than promising savings.',max_length=1500)
    voice: Voice = Field(default_factory=Voice)
    field_map: dict[str,str] = Field(default_factory=lambda:{'email':'email','firstname':'firstname','lastname':'lastname','company':'company','jobtitle':'jobtitle','phone':'phone','summary':'sales_agent_summary','intent':'sales_agent_intent','next_step':'sales_agent_next_step','opt_out':'sales_agent_opt_out','event_id':'sales_agent_event_id'})
    @field_validator('field_map')
    @classmethod
    def valid_map(cls,v):
        if set(v) != FIELDS or len(set(v.values())) != len(v):
            raise ValueError('Map every canonical field once to a distinct CRM property')
        if not all(re.fullmatch(r'[a-z][a-z0-9_]{0,99}', x) for x in v.values()):
            raise ValueError('Invalid CRM property name')
        return v

class Prospect(Strict):
    email: str = Field(max_length=254)
    firstname: str = Field(default='', max_length=100)
    lastname: str = Field(default='', max_length=100)
    company: str = Field(min_length=1,max_length=200)
    jobtitle: str = Field(default='',max_length=150)
    phone: str = Field(default='',max_length=40)
    @field_validator('email')
    @classmethod
    def valid_email(cls,v):
        v=v.strip().lower()
        if not re.fullmatch(r'[^\s@]+@[^\s@]+\.[^\s@]+',v): raise ValueError('Valid work email required')
        return v

class CallEvent(Strict):
    event_id: str = Field(pattern=r'^[A-Za-z0-9_-]{1,100}$')
    lead: Prospect
    summary: str = Field(min_length=1,max_length=4000)
    intent: Literal['interested','not_now','not_interested','opt_out','human_review']
    next_step: str = Field(max_length=1000)
    opt_out: bool = False
    @model_validator(mode='after')
    def optout_consistent(self):
        if (self.intent=='opt_out') != self.opt_out: raise ValueError('opt_out and intent must agree')
        return self

class Start(Strict):
    lead: Prospect
class Turn(Strict):
    message: str = Field(min_length=1,max_length=2000)
class Sample(Strict):
    text: str = Field(min_length=1,max_length=1500)
class Review(Strict):
    clarity: int = Field(ge=1,le=5)
    naturalness: int = Field(ge=1,le=5)
    pronunciation: int = Field(ge=1,le=5)
    notes: str = Field(default='',max_length=2000)
