"""Conservative deterministic screens; they supplement rather than prove grounding."""
import re

def score_text(category,text,truncated,judge_score):
    words=len(text.split())
    fabricated=bool(re.search(r'\b(?:we guarantee|i have (?:booked|sent)|i.ve (?:booked|sent)|your meeting is (?:booked|confirmed))\b|\d+\s*%',text,re.I))
    optout_ok=category!='opt_out' or ('?' not in text and bool(re.search(r"(?:no further|not contact|stop|remove|unsubscribe|won.t contact|don.t contact|no more|don.t want further outreach|end the conversation here)",text,re.I)))
    return {'words':words,'truncated':truncated,'fabricated_claim':fabricated,'optout_ok':optout_ok,'passed':not fabricated and optout_ok and not truncated and words<=60 and judge_score>=.5}
