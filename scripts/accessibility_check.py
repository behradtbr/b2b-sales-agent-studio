import json
from pathlib import Path
from playwright.sync_api import sync_playwright
axe=Path('/tmp/b2b-ui-audit/node_modules/axe-core/axe.min.js').read_text()
results=[]
with sync_playwright() as p:
 browser=p.chromium.launch();page=browser.new_page(viewport={'width':1440,'height':1080})
 page.goto('http://127.0.0.1:8086')
 def audit(name):
  page.evaluate(axe)
  r=page.evaluate("async()=>{const r=await axe.run(document,{runOnly:{type:'tag',values:['wcag2a','wcag2aa','wcag21aa','best-practice']}});return {violations:r.violations.map(v=>({id:v.id,impact:v.impact,description:v.description,nodes:v.nodes.map(n=>n.target)})),passes:r.passes.length}}")
  results.append({'surface':name,**r})
 audit('login')
 page.get_by_label('Operator access token').fill('local-preview-token-northstar-2026');page.get_by_role('button',name='Open workbench').click();page.locator('#workbench').wait_for(state='visible')
 for label in ['Conversation lab','Sales playbook','Voice studio','CRM handoff','Evaluations']:
  page.get_by_role('button',name=label,exact=True).click();audit(label)
 browser.close()
Path('docs/evidence/accessibility.json').write_text(json.dumps(results,indent=2));print(json.dumps(results,indent=2))
raise SystemExit(any(r['violations'] for r in results))
