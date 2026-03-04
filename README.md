# Clara AI - Onboarding Automation Pipeline

> Zero-cost automation pipeline that converts demo/onboarding call transcripts into deployable Retell voice agent configurations.

## Architecture

```
┌───────────────────────────────────────────────────────────────────┐
│  n8n Workflow Orchestrator (Docker, port 5678)                   │
│  ├── Pipeline A: Demo → v1 config                                │
│  ├── Pipeline B: Onboarding → v2 config + changelog              │
│  └── Batch: All 5 cases sequentially                             │
└────────────────────────────┬──────────────────────────────────────┘
                             │ HTTP webhook → backend
┌────────────────────────────▼──────────────────────────────────────┐
│  FastAPI Backend (port 8000)                                      │
│  ├── POST /api/pipeline/demo      → Pipeline A                   │
│  ├── POST /api/pipeline/onboarding → Pipeline B                  │
│  ├── POST /api/pipeline/batch     → All cases                    │
│  ├── GET  /api/accounts           → List all                     │
│  ├── GET  /api/accounts/{id}      → Account details              │
│  ├── GET  /api/accounts/{id}/config → Agent config               │
│  ├── GET  /api/accounts/{id}/retell-spec → Retell import spec    │
│  ├── GET  /api/accounts/{id}/changelog → v1→v2 changes           │
│  ├── GET  /api/accounts/{id}/diff      → Side-by-side diff       │
│  ├── GET  /api/accounts/{id}/retell-import-guide → Import guide  │
│  └── GET  /api/dashboard          → Summary stats                │
└────────────────────────────┬──────────────────────────────────────┘
                             │
┌────────────────────────────▼──────────────────────────────────────┐
│  Processing Services (pure Python, zero-cost)                     │
│  ├── TranscriptParser   → Rule-based extraction (regex + NLP)    │
│  ├── ConfigGenerator    → AccountData → AgentConfig + Retell spec│
│  ├── PromptGenerator    → System prompt with call flows           │
│  ├── ConflictResolver   → Merge demo + onboarding (priority)     │
│  ├── VersionManager     → v1/v2 tracking, changelogs             │
│  └── StorageService     → Local JSON file persistence             │
└───────────────────────────────────────────────────────────────────┘
```

## Data Flow

### Pipeline A (Demo Call → v1)

```
Demo Transcript + Chat → TranscriptParser → AccountData (v1)
                                          → ConfigGenerator.generate_v1()
                                          → AgentConfig + system_prompt
                                          → Retell agent spec
                                          → VersionManager.save_version("v1")
```

### Pipeline B (Onboarding Call → v2)

```
Onboarding Transcript → TranscriptParser → AccountData (onboarding)
                       → ConflictResolver.merge_accounts(v1_data, onboarding_data)
                       → ConfigGenerator.generate_v2(v1_config, merged_data)
                       → AgentConfig v2 + updated prompt
                       → VersionManager.generate_changelog()
                       → VersionManager.save_version("v2")
```

## Project Structure

```
Clara/
├── backend/
│   ├── models/
│   │   ├── account.py          # AccountData, ContactInfo, BusinessHours, etc.
│   │   ├── agent_config.py     # AgentConfig, CallFlow, CallFlowStep
│   │   └── version.py          # VersionRecord, FieldChange, VersionHistory
│   ├── services/
│   │   ├── transcript_parser.py  # Rule-based extraction engine
│   │   ├── config_generator.py   # AccountData → AgentConfig converter
│   │   ├── prompt_generator.py   # System prompt builder
│   │   ├── conflict_resolver.py  # Multi-source data merger
│   │   ├── version_manager.py    # Version tracking & changelog
│   │   ├── storage.py            # File-based JSON storage
│   │   └── pipeline.py           # Orchestrator (A, B, Batch)
│   └── app.py                    # FastAPI application
├── workflows/
│   ├── pipeline_a_demo.json      # n8n: demo call processing
│   ├── pipeline_b_onboarding.json # n8n: onboarding processing
│   └── batch_processor.json      # n8n: batch all cases
├── data/
│   └── sample_cases.json         # 5 test cases (demo + onboarding)
├── dashboard/
│   └── index.html                # Web dashboard (single HTML file)
├── scripts/
│   └── run_batch.py              # Standalone batch runner
├── tests/
│   └── test_pipeline.py          # Unit + integration tests
├── outputs/                      # Generated outputs (gitignored)
│   └── accounts/<id>/v1|v2/      # Versioned config files
├── docker-compose.yml            # Backend + n8n containers
├── Dockerfile                    # Backend container
├── requirements.txt              # Python dependencies
└── README.md
```

## Quick Start

### Option 1: Local (Recommended for Development)

```bash
# 1. Install Python dependencies
pip install -r requirements.txt

# 2. Start the backend
uvicorn backend.app:app --reload --port 8000

# 3. Run the batch processor (in another terminal)
python scripts/run_batch.py

# 4. Open the dashboard
# Open dashboard/index.html in a browser
```

### Option 2: Docker (Includes n8n)

```bash
# 1. Start everything
docker-compose up --build

# 2. Access services:
#    Backend:   http://localhost:8000
#    n8n:       http://localhost:5678
#    Dashboard: Open dashboard/index.html in browser

# 3. Import n8n workflows:
#    - Open http://localhost:5678
#    - Import workflows/*.json files
#    - Activate workflows
#    - Trigger batch via webhook
```

### Option 3: Standalone Python (No Docker)

```bash
# Run everything in Python directly
pip install -r requirements.txt
uvicorn backend.app:app --reload --port 8000 &
python scripts/run_batch.py
```

## How to Plug In Your Dataset

The system accepts transcripts in plain text format. To process your own data:

### Via API

```bash
# Pipeline A: Process a demo call
curl -X POST http://localhost:8000/api/pipeline/demo \
  -H "Content-Type: application/json" \
  -d '{
    "transcript": "Demo call transcript text...",
    "chat_data": "11:18:43 From BP : info@company.com...",
    "account_id": "my_company_001"
  }'

# Pipeline B: Process onboarding (after v1 exists)
curl -X POST http://localhost:8000/api/pipeline/onboarding \
  -H "Content-Type: application/json" \
  -d '{
    "transcript": "Onboarding call transcript text...",
    "account_id": "my_company_001"
  }'
```

### Via Sample Cases File

Add entries to `data/sample_cases.json`:

```json
{
  "id": "my_company",
  "company": "My Company Name",
  "demo_transcript": "Full demo transcript text...",
  "demo_chat": "Chat messages from demo call...",
  "onboarding_transcript": "Full onboarding transcript text...",
  "onboarding_chat": "Chat messages from onboarding..."
}
```

Then run: `python scripts/run_batch.py`

### Via n8n Webhooks

```bash
# Trigger Pipeline A
curl -X POST http://localhost:5678/webhook/clara-demo \
  -H "Content-Type: application/json" \
  -d '{"transcript": "...", "account_id": "..."}'

# Trigger Pipeline B
curl -X POST http://localhost:5678/webhook/clara-onboarding \
  -H "Content-Type: application/json" \
  -d '{"transcript": "...", "account_id": "..."}'
```

## Output Files

For each processed account, the following files are generated:

```
outputs/accounts/<account_id>/
├── v1/
│   ├── account_memo.json       # Extracted account data
│   ├── agent_config.json       # Full agent configuration
│   ├── retell_agent_spec.json  # Retell-compatible import spec
│   ├── system_prompt.txt       # Agent system prompt
│   └── extraction_log.json     # Audit trail of extractions
├── v2/
│   ├── account_memo.json       # Updated account data
│   ├── agent_config.json       # Updated agent config
│   ├── retell_agent_spec.json  # Updated Retell spec
│   ├── system_prompt.txt       # Updated prompt
│   ├── extraction_log.json     # Updated audit trail
│   ├── changelog.json          # Structured changes (JSON)
│   └── changelog.md            # Human-readable changelog
└── version_history.json        # Full version history
```

### Output Format Details

**Account Memo** (`account_memo.json`):

- Company name, business type, contacts
- Business hours with timezone
- Emergency definitions with keywords
- Routing rules (business hours + after hours)
- Integration constraints (never/always rules)
- Transfer configuration (numbers, timeouts, fallback)
- Data sources and confidence levels
- Questions/unknowns flagged for follow-up

**Retell Agent Spec** (`retell_agent_spec.json`):

- `agent_name`: Auto-generated from company
- `agent_prompt`: Full system prompt
- `general_tools`: Transfer call tools with numbers
- `variables`: Configurable parameters
- `metadata`: Version, company, business type

**Changelog** (`changelog.json`):

- Per-field changes with old/new values
- Source attribution (demo vs onboarding)
- Conflict indicators
- Summary statistics

## Extraction Approach

The pipeline uses **zero-cost rule-based extraction** (no paid LLM APIs):

| Feature                 | Method                                                               |
| ----------------------- | -------------------------------------------------------------------- |
| Company name            | Regex patterns for "we are X", "this is X", company context clues    |
| Phone numbers           | International phone regex with US formatting                         |
| Email                   | Standard email regex                                                 |
| Business hours          | Time pattern matching (AM/PM, 24h), day names                        |
| Timezone                | Named timezone matching (Central, Eastern, Pacific, etc.)            |
| Emergency keywords      | Domain-specific keyword libraries (HVAC, fire, electrical, plumbing) |
| Business type           | Keyword frequency analysis against industry taxonomies               |
| Routing rules           | Pattern matching for "transfer to", "send to", phone numbers         |
| Integration constraints | Platform name detection + "never"/"always" rule extraction           |
| Transfer config         | Phone + timeout + fallback pattern matching                          |

### Confidence Levels

- **confirmed**: Explicitly stated in transcript
- **inferred**: Derived from context with high confidence
- **unknown**: Not enough information, flagged for follow-up

## Known Limitations

1. **Rule-based extraction**: Works well for structured call transcripts but may miss nuanced/informal language
2. **English only**: Patterns are English-language specific
3. **No speech-to-text**: Requires pre-transcribed text (would need Whisper/Deepgram in production)
4. **Local storage**: JSON files, not a database (fine for 5-50 accounts, not production scale)
5. **No authentication**: API endpoints are open (would need auth in production)
6. **Single-threaded**: Batch processing is sequential (would parallelize in production)

## What Would Improve With Production Access

| Area             | Current (Zero-Cost) | Production                             |
| ---------------- | ------------------- | -------------------------------------- |
| Extraction       | Regex + heuristics  | GPT-4/Claude for nuanced understanding |
| Speech-to-text   | Pre-transcribed     | Whisper API / Deepgram                 |
| Storage          | Local JSON files    | PostgreSQL + Redis cache               |
| Agent deployment | Mock Retell spec    | Retell API auto-deploy                 |
| Orchestration    | n8n self-hosted     | n8n Cloud or Temporal                  |
| Monitoring       | Console logs        | DataDog / Sentry                       |
| Auth             | None                | OAuth2 + API keys                      |
| Scale            | Sequential          | Celery workers + async                 |

## Running Tests

```bash
# Install test dependencies
pip install pytest

# Run all tests
python -m pytest tests/ -v

# Run specific test class
python -m pytest tests/test_pipeline.py::TestTranscriptParser -v

# Run with coverage
pip install pytest-cov
python -m pytest tests/ -v --cov=backend --cov-report=term-missing
```

## Evaluation Rubric Mapping

| Criteria             | Points | Implementation                                                |
| -------------------- | ------ | ------------------------------------------------------------- |
| Account memo JSON    | 15     | `outputs/accounts/<id>/v1/account_memo.json`                  |
| Retell Agent JSON    | 15     | `outputs/accounts/<id>/v1/retell_agent_spec.json`             |
| Prompt quality       | 15     | `outputs/accounts/<id>/v1/system_prompt.txt` with 7-step flow |
| v2 + changelog       | 15     | `outputs/accounts/<id>/v2/` + `changelog.json`                |
| End-to-end run       | 10     | `python scripts/run_batch.py` processes all 5                 |
| n8n integration      | 10     | 3 workflows in `workflows/`                                   |
| README documentation | 10     | This file                                                     |
| Edge cases           | 5      | Missing data → `questions_or_unknowns`, constraint rules      |
| Dashboard (bonus)    | 5      | `dashboard/index.html`                                        |

---

Built for the Clara AI Technical Associate assessment. Zero external API costs.
