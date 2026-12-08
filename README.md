# Northstar Sales Desk

Rehearse B2B sales conversations, configure voice and playbooks, and review CRM handoff records.

[Open the browser demo](https://behradtbr.github.io/b2b-sales-agent-studio/) · [Demo source](demo/)

Northstar is a fictional example. Local CRM sandbox runs without external accounts. Live voice and CRM delivery require provider configuration.

[![Northstar Sales Desk screenshot](demo/screenshots/01-conversation-lab.png)](https://behradtbr.github.io/b2b-sales-agent-studio/)

## Get the code

```bash
git clone https://github.com/behradtbr/b2b-sales-agent-studio.git
cd b2b-sales-agent-studio
```

Northstar Maintenance Cloud is a fictional example business. Includes a conversation harness, voice configuration, HubSpot/middleware adapters, persistent CRM delivery queue, operator UI and evaluation suite.

## Run locally

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements-dev.txt
cp -n .env.example .env
# Edit .env: use a random SALES_OPERATOR_TOKEN of at least 20 characters.
set -a
source .env
set +a
.venv/bin/python -m backend
```

Open http://127.0.0.1:8086 and enter your operator token. It is held only in browser memory. The default CRM mode is **sandbox**: finish a rehearsal and inspect its mapped record in CRM handoff. No external account is needed for local workflows. API docs are at `/docs`; protected calls require an Authorization bearer header.

```bash
.venv/bin/python -m pytest -q --junitxml=docs/evidence/pytest.xml
.venv/bin/python -m evals.run
.venv/bin/python -m evals.delivery
DEEPEVAL_TELEMETRY_OPT_OUT=YES .venv/bin/python -m evals.judge
```

The judge command additionally requires the designated Gemma tag running in Ollama. It does not substitute another model. To repeat browser QA, install Chromium with `.venv/bin/playwright install chromium`, start a fresh test database with the token specified inside `scripts/browser_check.py`, then run that script. It creates example records and config version 2; use a disposable database.

## Container

```bash
docker compose up --build -d
```

Compose reads `.env`, binds only loopback and stores SQLite in a named volume. One API process is intentional. See [deployment guide](docs/deployment-guide.md), [integration contract](docs/integrations.md), and [project status](docs/project-status.md).

Live voice synthesis requires your own ElevenLabs key and account-approved voice ID. Live HubSpot requires a token and provisioned properties. Local inference setup and actual feasibility evidence are in [model configuration](docs/model-configuration.md). No human-like voice acceptance or live external delivery is claimed without evidence.

To enable verified local AI drafting, use the GPU environment described in [model configuration](docs/model-configuration.md):

```bash
# In a separate terminal with requirements-transformers.txt installed:
export QWEN_MODEL_PATH=/path/to/your/verified/local/Qwen/snapshot
python -m scripts.serve_transformers
# The app's default QWEN_URL is http://127.0.0.1:8016/v1.
```

This private fallback is Transformers NF4, with serialized GPU generation. vLLM is a separate candidate setup and has not been deployed. Run the actual-model checks with `python -m scripts.check_live_generation`, `python -m scripts.benchmark_inference`, and `DEEPEVAL_TELEMETRY_OPT_OUT=YES python -m evals.generation` while generation and Gemma services are running.
