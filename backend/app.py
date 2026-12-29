"""
Clara AI - FastAPI Backend Application
Provides REST API endpoints for the onboarding automation pipeline.
Called by n8n workflows or directly via HTTP.
"""

import os
import json
import html
import uuid
from typing import Optional, List, Dict, Any
from datetime import datetime
from pathlib import Path

from fastapi import FastAPI, HTTPException, UploadFile, File, Form, Body, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from backend.services.pipeline import PipelineOrchestrator
from backend.services.storage import StorageService


# ─────────────────────────────────────────────
# Configuration
# ─────────────────────────────────────────────

STORAGE_BASE = os.environ.get("CLARA_STORAGE_PATH", "outputs")

app = FastAPI(
    title="Clara AI Onboarding Pipeline",
    description="Automation pipeline for converting demo/onboarding call transcripts into Retell voice agent configurations.",
    version="1.0.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Initialize services
pipeline = PipelineOrchestrator(storage_base=STORAGE_BASE)
storage = StorageService(base_path=STORAGE_BASE)


# ─────────────────────────────────────────────
# Request/Response Models
# ─────────────────────────────────────────────

class DemoCallRequest(BaseModel):
    transcript: str
    chat_data: str = ""
    account_id: Optional[str] = None
    metadata: Optional[Dict[str, Any]] = None

class OnboardingCallRequest(BaseModel):
    transcript: str
    account_id: str
    chat_data: str = ""
    form_data: Optional[Dict[str, Any]] = None
    metadata: Optional[Dict[str, Any]] = None

class OnboardingFormRequest(BaseModel):
    account_id: str
    form_data: Dict[str, Any]

class BatchFileItem(BaseModel):
    type: str                       # "demo" or "onboarding"
    transcript: str
    account_id: Optional[str] = None
    chat_data: str = ""
    form_data: Optional[Dict[str, Any]] = None
    filename: Optional[str] = None

class BatchRequest(BaseModel):
    files: List[BatchFileItem]


# ─────────────────────────────────────────────
# Health Check
# ─────────────────────────────────────────────

@app.get("/health")
async def health_check():
    return {
        "status": "healthy",
        "service": "Clara AI Onboarding Pipeline",
        "version": "1.0.0",
        "timestamp": datetime.utcnow().isoformat(),
    }


# ─────────────────────────────────────────────
# Helper: parse body (JSON or form-encoded)
# ─────────────────────────────────────────────

async def _parse_body(request: Request) -> dict:
    """Parse request body from either JSON or form-urlencoded format."""
    content_type = request.headers.get("content-type", "")
    if "application/json" in content_type:
        return await request.json()
    elif "application/x-www-form-urlencoded" in content_type:
        form = await request.form()
        return dict(form)
    else:
        # Try JSON first, fall back to form
        body = await request.body()
        try:
            return json.loads(body)
        except (json.JSONDecodeError, ValueError):
            form = await request.form()
            return dict(form)


# ─────────────────────────────────────────────
# Pipeline A: Demo Call → v1
# ─────────────────────────────────────────────

@app.post("/api/pipeline/demo")
async def process_demo_call(request: Request):
    """
    Pipeline A: Process a demo call transcript and generate v1 agent configuration.
    
    - Extracts structured data from transcript
    - Generates preliminary agent config
    - Produces Retell agent spec
    - Stores all artifacts versioned
    """
    data = await _parse_body(request)
    req = DemoCallRequest(**data)
    
    if not req.transcript.strip():
        raise HTTPException(status_code=400, detail="Transcript cannot be empty")

    result = pipeline.run_pipeline_a(
        transcript=req.transcript,
        chat_data=req.chat_data,
        account_id_override=req.account_id,
        metadata=req.metadata,
    )

    if result["status"] == "error":
        raise HTTPException(status_code=500, detail={
            "errors": result["errors"],
            "traceback": result.get("traceback"),
        })

    return result


# ─────────────────────────────────────────────
# Pipeline B: Onboarding → v2
# ─────────────────────────────────────────────

@app.post("/api/pipeline/onboarding")
async def process_onboarding_call(request: Request):
    """
    Pipeline B: Process an onboarding call/form and update agent to v2.
    
    - Loads existing v1 data
    - Parses onboarding transcript
    - Merges with conflict resolution
    - Generates v2 agent config
    - Produces changelog
    """
    data = await _parse_body(request)
    req = OnboardingCallRequest(**data)
    
    if not req.transcript.strip():
        raise HTTPException(status_code=400, detail="Transcript cannot be empty")
    if not req.account_id.strip():
        raise HTTPException(status_code=400, detail="account_id is required")

    result = pipeline.run_pipeline_b(
        transcript=req.transcript,
        account_id=req.account_id,
        chat_data=req.chat_data,
        form_data=req.form_data,
        metadata=req.metadata,
    )

    if result["status"] == "error":
        raise HTTPException(status_code=500, detail={
            "errors": result["errors"],
        })

    return result


# ─────────────────────────────────────────────
# Batch Processing
# ─────────────────────────────────────────────

@app.post("/api/pipeline/batch")
async def process_batch(request: Request):
    """
    Process multiple transcript files in batch.
    Runs Pipeline A for demo files, Pipeline B for onboarding files.
    """
    data = await _parse_body(request)
    req = BatchRequest(**data) if data else None
    
    if req and req.files:
        files = [f.model_dump() for f in req.files]
    else:
        # No files sent — run default batch from sample_cases.json
        files = None
    result = pipeline.run_batch(files)
    return result


# ─────────────────────────────────────────────
# Account Management
# ─────────────────────────────────────────────

@app.get("/api/accounts")
async def list_accounts():
    """List all processed accounts with version info."""
    accounts = storage.list_accounts()
    return {"accounts": accounts, "total": len(accounts)}


@app.get("/api/accounts/{account_id}")
async def get_account(account_id: str, version: str = "v1"):
    """Get account data for a specific version."""
    account = storage.load_account_memo(account_id, version)
    if not account:
        raise HTTPException(status_code=404, detail=f"Account {account_id} version {version} not found")
    return json.loads(account.model_dump_json())


@app.get("/api/accounts/{account_id}/config")
async def get_agent_config(account_id: str, version: str = "v1"):
    """Get agent configuration for a specific version."""
    config = storage.load_agent_config(account_id, version)
    if not config:
        raise HTTPException(status_code=404, detail=f"Config for {account_id} version {version} not found")
    return json.loads(config.model_dump_json())


@app.get("/api/accounts/{account_id}/retell-spec")
async def get_retell_spec(account_id: str, version: str = "v1"):
    """Get Retell agent spec for a specific version."""
    spec = storage.load_retell_spec(account_id, version)
    if not spec:
        raise HTTPException(status_code=404, detail=f"Retell spec for {account_id} version {version} not found")
    return spec


@app.get("/api/accounts/{account_id}/changelog")
async def get_changelog(account_id: str):
    """Get the changelog between v1 and v2 for an account."""
    changelog_path = Path(STORAGE_BASE) / "accounts" / account_id / "changelog_v1_to_v2.json"
    if not changelog_path.exists():
        raise HTTPException(status_code=404, detail=f"No changelog found for {account_id}")
    with open(changelog_path, 'r') as f:
        return json.load(f)


@app.get("/api/accounts/{account_id}/diff")
async def get_diff(account_id: str):
    """Get a visual diff between v1 and v2 configurations."""
    v1_config = storage.load_agent_config(account_id, "v1")
    v2_config = storage.load_agent_config(account_id, "v2")

    if not v1_config:
        raise HTTPException(status_code=404, detail="v1 config not found")
    if not v2_config:
        raise HTTPException(status_code=404, detail="v2 config not found - run onboarding pipeline first")

    # Load related artifacts
    v1_memo = storage.load_account_memo(account_id, "v1") or {}
    v2_memo = storage.load_account_memo(account_id, "v2") or {}
    v1_retell = storage.load_retell_spec(account_id, "v1") or {}
    v2_retell = storage.load_retell_spec(account_id, "v2") or {}
    v1_prompt = storage.load_system_prompt(account_id, "v1") or ""
    v2_prompt = storage.load_system_prompt(account_id, "v2") or ""

    # Build a side-by-side diff
    diff = {
        "account_id": account_id,
        "fields": {},
        "changelog": {"changes": []},
        "v1_memo": v1_memo if isinstance(v1_memo, dict) else {},
        "v2_memo": v2_memo if isinstance(v2_memo, dict) else {},
        "v1_retell": v1_retell if isinstance(v1_retell, dict) else {},
        "v2_retell": v2_retell if isinstance(v2_retell, dict) else {},
        "v1_prompt": v1_prompt if isinstance(v1_prompt, str) else "",
        "v2_prompt": v2_prompt if isinstance(v2_prompt, str) else "",
    }

    v1_dict = json.loads(v1_config.model_dump_json())
    v2_dict = json.loads(v2_config.model_dump_json())

    # Compare key fields
    compare_fields = [
        "company_name", "timezone", "business_hours_summary",
        "emergency_keywords", "transfer_numbers", "transfer_timeout",
        "max_transfer_retries", "integrations_enabled", "integration_constraints",
        "special_instructions", "questions_or_unknowns", "missing_fields",
    ]

    for field in compare_fields:
        v1_val = v1_dict.get(field)
        v2_val = v2_dict.get(field)
        if v1_val != v2_val:
            diff["fields"][field] = {
                "v1": v1_val,
                "v2": v2_val,
                "changed": True,
            }
            diff["changelog"]["changes"].append({
                "field": field,
                "old_value": v1_val,
                "new_value": v2_val,
                "source": "config comparison",
            })
        else:
            diff["fields"][field] = {
                "value": v1_val,
                "changed": False,
            }

    return diff


@app.delete("/api/accounts/{account_id}")
async def delete_account(account_id: str):
    """Delete all data for an account (for clean re-runs)."""
    cleaned = storage.clean_account(account_id)
    if not cleaned:
        raise HTTPException(status_code=404, detail=f"Account {account_id} not found")
    return {"status": "deleted", "account_id": account_id}


# ─────────────────────────────────────────────
# Retell Import Helper
# ─────────────────────────────────────────────

@app.get("/api/accounts/{account_id}/retell-import-guide")
async def get_retell_import_guide(account_id: str, version: str = "v2"):
    """
    Generate step-by-step instructions for manually importing
    the agent spec into Retell's web UI.
    """
    spec = storage.load_retell_spec(account_id, version)
    if not spec:
        raise HTTPException(status_code=404, detail=f"Retell spec not found for {account_id} {version}")

    guide = {
        "account_id": account_id,
        "version": version,
        "steps": [
            {
                "step": 1,
                "action": "Log into Retell dashboard at https://www.retellai.com/dashboard",
            },
            {
                "step": 2,
                "action": "Click 'Create Agent' or select existing agent to update",
            },
            {
                "step": 3,
                "action": f"Set agent name to: {spec.get('agent_name', 'Clara')}",
            },
            {
                "step": 4,
                "action": "Select voice: Use a professional female voice (e.g., 'Eleven Monolingual v1')",
            },
            {
                "step": 5,
                "action": "Paste the system prompt from the 'agent_prompt' field into the agent's prompt configuration",
                "data": "See system_prompt.txt in the output directory",
            },
            {
                "step": 6,
                "action": "Configure call transfer tool with the following numbers",
                "data": spec.get("variables", {}),
            },
            {
                "step": 7,
                "action": f"Set transfer timeout to {spec.get('call_transfer_protocol', {}).get('timeout_seconds', 30)} seconds",
            },
            {
                "step": 8,
                "action": "Add boosted keywords for better recognition",
                "data": spec.get("boosted_keywords", []),
            },
            {
                "step": 9,
                "action": "Test the agent with a sample call",
            },
            {
                "step": 10,
                "action": "Review and publish",
            },
        ],
    }

    return guide


# ─────────────────────────────────────────────
# Dashboard Summary
# ─────────────────────────────────────────────

@app.get("/api/dashboard")
async def dashboard():
    """Get a summary dashboard of all processed accounts."""
    accounts = storage.list_accounts()
    
    summary = {
        "total_accounts": len(accounts),
        "accounts_with_v1": 0,
        "accounts_with_v2": 0,
        "accounts": [],
    }

    for acct in accounts:
        acct_summary = {
            "account_id": acct["account_id"],
            "versions": acct["versions"],
            "has_v1": "v1" in acct["versions"],
            "has_v2": "v2" in acct["versions"],
        }

        if "v1" in acct["versions"]:
            summary["accounts_with_v1"] += 1
            v1_config = storage.load_agent_config(acct["account_id"], "v1")
            if v1_config:
                acct_summary["company_name"] = v1_config.company_name
                acct_summary["business_type"] = v1_config.business_type.value if v1_config.business_type else "-"
                acct_summary["v1_unknowns"] = len(v1_config.questions_or_unknowns)
                acct_summary["emergency_keywords"] = len(v1_config.emergency_keywords or [])
                acct_summary["missing_fields"] = len(v1_config.missing_fields or [])

        if "v2" in acct["versions"]:
            summary["accounts_with_v2"] += 1
            v2_config = storage.load_agent_config(acct["account_id"], "v2")
            if v2_config:
                if "company_name" not in acct_summary:
                    acct_summary["company_name"] = v2_config.company_name
                if "business_type" not in acct_summary:
                    acct_summary["business_type"] = v2_config.business_type.value if v2_config.business_type else "-"
                acct_summary["v2_unknowns"] = len(v2_config.questions_or_unknowns)
                if "emergency_keywords" not in acct_summary:
                    acct_summary["emergency_keywords"] = len(v2_config.emergency_keywords or [])
                if "missing_fields" not in acct_summary:
                    acct_summary["missing_fields"] = len(v2_config.missing_fields or [])

        summary["accounts"].append(acct_summary)

    return summary


# ─────────────────────────────────────────────
# Serve static dashboard (if exists)
# ─────────────────────────────────────────────

dashboard_path = Path("dashboard")
if dashboard_path.exists():
    app.mount("/dashboard", StaticFiles(directory="dashboard", html=True), name="dashboard")
