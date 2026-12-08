"""Offline NF4 feasibility probe using the designated cached model only."""
import os,json,time,subprocess
os.environ.update(HF_HUB_OFFLINE='1',TRANSFORMERS_OFFLINE='1',DO_NOT_TRACK='1')
from pathlib import Path
import torch,transformers,bitsandbytes
from transformers import AutoModelForImageTextToText,AutoTokenizer,BitsAndBytesConfig
path=os.environ['QWEN_MODEL_PATH'];start=time.perf_counter()
model=AutoModelForImageTextToText.from_pretrained(path,local_files_only=True,device_map={'':0},dtype=torch.bfloat16,quantization_config=BitsAndBytesConfig(load_in_4bit=True,bnb_4bit_quant_type='nf4',bnb_4bit_compute_dtype=torch.bfloat16),attn_implementation='sdpa')
model.eval();loaded=time.perf_counter();tokenizer=AutoTokenizer.from_pretrained(path,local_files_only=True)
messages=[{'role':'system','content':'You are the AI assistant for Northstar CMMS. Draft one brief respectful B2B sales response. No invented savings, prices, meetings or sent emails. Do not take actions.'},{'role':'user','content':'We already use a maintenance management system. Why should we talk?'}]
inputs=tokenizer.apply_chat_template(messages,tokenize=True,return_tensors='pt',return_dict=True,add_generation_prompt=True,enable_thinking=False).to('cuda')
torch.cuda.reset_peak_memory_stats();begin=time.perf_counter()
with torch.inference_mode():out=model.generate(**inputs,max_new_tokens=80,do_sample=False)
elapsed=time.perf_counter()-begin
response=tokenizer.decode(out[0,inputs['input_ids'].shape[1]:],skip_special_tokens=True)
report={'model':'Qwen/Qwen3.6-27B','revision':Path(path).name,'engine':'Transformers offline feasibility probe (not vLLM)','transformers':transformers.__version__,'torch':torch.__version__,'bitsandbytes':bitsandbytes.__version__,'quantization':'bitsandbytes NF4, BF16 compute','load_s':round(loaded-start,2),'input_tokens':inputs['input_ids'].shape[1],'output_tokens':out.shape[1]-inputs['input_ids'].shape[1],'generation_s':round(elapsed,3),'peak_allocated_bytes':torch.cuda.max_memory_allocated(),'model_footprint_bytes':model.get_memory_footprint(),'response':response}
Path('docs/evidence/qwen-feasibility.json').write_text(json.dumps(report,indent=2));print(json.dumps(report,indent=2))
