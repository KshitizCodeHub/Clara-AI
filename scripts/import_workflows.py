"""Import Clara workflows into n8n via REST API."""
import httpx
import json
import os

N8N_URL = os.environ.get("N8N_URL", "http://localhost:5678")

client = httpx.Client(base_url=N8N_URL)

workflows = [
    "workflows/pipeline_a_demo.json",
    "workflows/pipeline_b_onboarding.json",
    "workflows/batch_processor.json",
]

for wf_path in workflows:
    with open(wf_path, "r") as f:
        wf_data = json.load(f)

    resp = client.post(
        "/api/v1/workflows",
        json=wf_data,
        headers={"Content-Type": "application/json"},
    )
    if resp.status_code in [200, 201]:
        result = resp.json()
        name = result.get("name", "unknown")
        wf_id = result.get("id", "?")
        print(f"Imported: {name} (ID: {wf_id})")

        # Activate the workflow
        activate_resp = client.patch(
            f"/api/v1/workflows/{wf_id}",
            json={"active": True},
            headers={"Content-Type": "application/json"},
        )
        if activate_resp.status_code == 200:
            print(f"  Activated: {name}")
        else:
            print(f"  Activation failed: {activate_resp.status_code}")
    else:
        print(f"Failed {wf_path}: {resp.status_code} - {resp.text[:300]}")

client.close()
print("\nDone! Refresh http://localhost:5678 in your browser.")
