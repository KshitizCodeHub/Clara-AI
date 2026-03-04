"""
Batch runner script for Clara AI.
Processes all sample cases through both pipelines.
Can be run standalone or via n8n webhook triggers.
"""

import json
import sys
import os
import time
import httpx
from pathlib import Path

# Add project root to path
sys.path.insert(0, str(Path(__file__).parent.parent))


BACKEND_URL = os.environ.get("CLARA_BACKEND_URL", "http://localhost:8000")
DATA_DIR = Path(__file__).parent.parent / "data"


def load_sample_cases():
    """Load sample cases from data directory."""
    cases_path = DATA_DIR / "sample_cases.json"
    if not cases_path.exists():
        print(f"ERROR: Sample cases not found at {cases_path}")
        sys.exit(1)
    with open(cases_path, 'r', encoding='utf-8') as f:
        return json.load(f)


def run_pipeline_a(client: httpx.Client, case: dict) -> dict:
    """Run Pipeline A (demo call) for a single case."""
    print(f"\n{'='*60}")
    print(f"Pipeline A: {case['company']}")
    print(f"{'='*60}")

    payload = {
        "transcript": case["demo_transcript"],
        "chat_data": case.get("demo_chat", ""),
        "account_id": case["id"],
    }

    try:
        response = client.post(f"{BACKEND_URL}/api/pipeline/demo", json=payload, timeout=60.0)
        response.raise_for_status()
        result = response.json()

        if result["status"] == "success":
            print(f"  ✓ v1 generated for: {result.get('company_name', 'Unknown')}")
            print(f"  ✓ Account ID: {result['account_id']}")
            summary = result.get("agent_config_summary", {})
            print(f"  ✓ Timezone: {summary.get('timezone', 'Not set')}")
            print(f"  ✓ Emergency keywords: {summary.get('emergency_keywords_count', 0)}")
            print(f"  ✓ Transfer numbers: {summary.get('transfer_numbers', {})}")
            print(f"  ✓ Missing fields: {summary.get('missing_fields', [])}")
            print(f"  ✓ Unknowns: {len(summary.get('questions_or_unknowns', []))}")
            if result.get("warnings"):
                for w in result["warnings"]:
                    print(f"  ⚠ {w}")
        else:
            print(f"  ✗ ERROR: {result.get('errors', 'Unknown error')}")

        return result

    except Exception as e:
        print(f"  ✗ EXCEPTION: {str(e)}")
        return {"status": "error", "errors": [str(e)]}


def run_pipeline_b(client: httpx.Client, case: dict, account_id: str) -> dict:
    """Run Pipeline B (onboarding call) for a single case."""
    print(f"\n{'='*60}")
    print(f"Pipeline B: {case['company']} (onboarding)")
    print(f"{'='*60}")

    payload = {
        "transcript": case["onboarding_transcript"],
        "account_id": account_id,
        "chat_data": case.get("onboarding_chat", ""),
    }

    try:
        response = client.post(f"{BACKEND_URL}/api/pipeline/onboarding", json=payload, timeout=60.0)
        response.raise_for_status()
        result = response.json()

        if result["status"] == "success":
            print(f"  ✓ v2 generated for: {result.get('company_name', 'Unknown')}")
            changes = result.get("changes_summary", {})
            print(f"  ✓ Total changes: {changes.get('total_changes', 0)}")
            print(f"  ✓ Conflicts resolved: {result.get('conflicts_detected', 0)}")
            summary = result.get("agent_config_summary", {})
            print(f"  ✓ Remaining unknowns: {len(summary.get('questions_or_unknowns', []))}")
            if result.get("warnings"):
                for w in result["warnings"]:
                    print(f"  ⚠ {w}")
        else:
            print(f"  ✗ ERROR: {result.get('errors', 'Unknown error')}")

        return result

    except Exception as e:
        print(f"  ✗ EXCEPTION: {str(e)}")
        return {"status": "error", "errors": [str(e)]}


def run_all():
    """Run all sample cases through both pipelines."""
    print("\n" + "="*60)
    print("Clara AI - Batch Processing All Cases")
    print("="*60)

    cases = load_sample_cases()
    print(f"Loaded {len(cases)} sample cases")

    client = httpx.Client()
    
    # Check backend health
    try:
        health = client.get(f"{BACKEND_URL}/health", timeout=5.0)
        health.raise_for_status()
        print(f"Backend status: {health.json()['status']}")
    except Exception as e:
        print(f"ERROR: Backend not reachable at {BACKEND_URL}")
        print(f"  Make sure to run: uvicorn backend.app:app --reload")
        print(f"  Error: {e}")
        sys.exit(1)

    results = {
        "pipeline_a": [],
        "pipeline_b": [],
        "summary": {},
    }

    start_time = time.time()

    # Phase 1: Run Pipeline A on all demo transcripts
    print("\n" + "#"*60)
    print("# PHASE 1: Processing Demo Calls (Pipeline A)")
    print("#"*60)

    for case in cases:
        result_a = run_pipeline_a(client, case)
        results["pipeline_a"].append({
            "case_id": case["id"],
            "company": case["company"],
            "status": result_a.get("status"),
            "account_id": result_a.get("account_id", case["id"]),
        })
        time.sleep(0.5)  # Brief pause between calls

    # Phase 2: Run Pipeline B on all onboarding transcripts
    print("\n" + "#"*60)
    print("# PHASE 2: Processing Onboarding Calls (Pipeline B)")
    print("#"*60)

    for case in cases:
        account_id = case["id"]
        result_b = run_pipeline_b(client, case, account_id)
        results["pipeline_b"].append({
            "case_id": case["id"],
            "company": case["company"],
            "status": result_b.get("status"),
            "changes": result_b.get("changes_summary", {}),
        })
        time.sleep(0.5)

    # Summary
    elapsed = time.time() - start_time
    a_success = len([r for r in results["pipeline_a"] if r["status"] == "success"])
    b_success = len([r for r in results["pipeline_b"] if r["status"] == "success"])

    results["summary"] = {
        "total_cases": len(cases),
        "pipeline_a_success": a_success,
        "pipeline_a_failed": len(cases) - a_success,
        "pipeline_b_success": b_success,
        "pipeline_b_failed": len(cases) - b_success,
        "total_duration_seconds": round(elapsed, 2),
    }

    print("\n" + "="*60)
    print("BATCH PROCESSING COMPLETE")
    print("="*60)
    print(f"  Total cases: {len(cases)}")
    print(f"  Pipeline A: {a_success}/{len(cases)} successful")
    print(f"  Pipeline B: {b_success}/{len(cases)} successful")
    print(f"  Duration: {elapsed:.2f}s")
    print(f"  Outputs: outputs/accounts/")

    # Save batch results
    output_path = Path("outputs") / "batch_results.json"
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with open(output_path, 'w', encoding='utf-8') as f:
        json.dump(results, f, indent=2)
    print(f"  Batch results saved to: {output_path}")

    # Get dashboard summary
    try:
        dashboard = client.get(f"{BACKEND_URL}/api/dashboard", timeout=10.0)
        if dashboard.status_code == 200:
            dash = dashboard.json()
            print(f"\n  Dashboard: {dash['total_accounts']} accounts")
            print(f"  With v1: {dash['accounts_with_v1']}")
            print(f"  With v2: {dash['accounts_with_v2']}")
    except Exception:
        pass

    client.close()
    return results


if __name__ == "__main__":
    run_all()
