"""
Storage Service for Clara AI.
Handles file-based storage of all pipeline artifacts.
Provides idempotent operations for safe re-runs.
"""

import json
import os
import shutil
from typing import Optional, List, Dict, Any
from pathlib import Path
from datetime import datetime

from backend.models.account import AccountData
from backend.models.agent_config import AgentConfig


class StorageService:
    """
    File-based storage for all Clara AI pipeline artifacts.
    Idempotent: re-running on the same data produces the same output
    without duplicating files.
    """

    def __init__(self, base_path: str = "outputs"):
        self.base_path = Path(base_path)
        self.accounts_path = self.base_path / "accounts"
        self.logs_path = self.base_path / "logs"
        self.batch_path = self.base_path / "batch_runs"
        
        # Ensure directories exist
        self.accounts_path.mkdir(parents=True, exist_ok=True)
        self.logs_path.mkdir(parents=True, exist_ok=True)
        self.batch_path.mkdir(parents=True, exist_ok=True)

    def save_account_memo(self, account: AccountData, version: str) -> str:
        """Save account memo JSON. Returns path."""
        account_dir = self.accounts_path / account.account_id / version
        account_dir.mkdir(parents=True, exist_ok=True)
        
        path = account_dir / "account_memo.json"
        data = json.loads(account.model_dump_json())
        with open(path, 'w', encoding='utf-8') as f:
            json.dump(data, f, indent=2, default=str)
        return str(path)

    def save_agent_config(self, config: AgentConfig, version: str) -> str:
        """Save agent config JSON. Returns path."""
        account_dir = self.accounts_path / config.account_id / version
        account_dir.mkdir(parents=True, exist_ok=True)
        
        path = account_dir / "agent_config.json"
        data = json.loads(config.model_dump_json())
        with open(path, 'w', encoding='utf-8') as f:
            json.dump(data, f, indent=2, default=str)
        return str(path)

    def save_retell_spec(self, account_id: str, spec: Dict[str, Any], version: str) -> str:
        """Save Retell agent spec JSON. Returns path."""
        account_dir = self.accounts_path / account_id / version
        account_dir.mkdir(parents=True, exist_ok=True)
        
        path = account_dir / "retell_agent_spec.json"
        with open(path, 'w', encoding='utf-8') as f:
            json.dump(spec, f, indent=2, default=str)
        return str(path)

    def save_system_prompt(self, account_id: str, prompt: str, version: str) -> str:
        """Save system prompt as text. Returns path."""
        account_dir = self.accounts_path / account_id / version
        account_dir.mkdir(parents=True, exist_ok=True)
        
        path = account_dir / "system_prompt.txt"
        with open(path, 'w', encoding='utf-8') as f:
            f.write(prompt)
        return str(path)

    def save_extraction_log(self, account_id: str, log: List[Dict], version: str) -> str:
        """Save extraction log. Returns path."""
        account_dir = self.accounts_path / account_id / version
        account_dir.mkdir(parents=True, exist_ok=True)
        
        path = account_dir / "extraction_log.json"
        with open(path, 'w', encoding='utf-8') as f:
            json.dump(log, f, indent=2, default=str)
        return str(path)

    def save_changelog(self, account_id: str, changelog: Dict[str, Any]) -> str:
        """Save changelog. Returns path."""
        account_dir = self.accounts_path / account_id
        account_dir.mkdir(parents=True, exist_ok=True)
        
        path = account_dir / "changelog_v1_to_v2.json"
        with open(path, 'w', encoding='utf-8') as f:
            json.dump(changelog, f, indent=2, default=str)
        return str(path)

    def save_conflicts(self, account_id: str, conflicts: List[Dict], version: str) -> str:
        """Save conflict records. Returns path."""
        account_dir = self.accounts_path / account_id / version
        account_dir.mkdir(parents=True, exist_ok=True)
        
        path = account_dir / "conflicts.json"
        with open(path, 'w', encoding='utf-8') as f:
            json.dump(conflicts, f, indent=2, default=str)
        return str(path)

    def load_account_memo(self, account_id: str, version: str) -> Optional[AccountData]:
        """Load account memo from storage."""
        path = self.accounts_path / account_id / version / "account_memo.json"
        if path.exists():
            with open(path, 'r', encoding='utf-8') as f:
                return AccountData(**json.load(f))
        return None

    def load_agent_config(self, account_id: str, version: str) -> Optional[AgentConfig]:
        """Load agent config from storage."""
        path = self.accounts_path / account_id / version / "agent_config.json"
        if path.exists():
            with open(path, 'r', encoding='utf-8') as f:
                return AgentConfig(**json.load(f))
        return None

    def load_retell_spec(self, account_id: str, version: str) -> Optional[Dict]:
        """Load Retell spec from storage."""
        path = self.accounts_path / account_id / version / "retell_agent_spec.json"
        if path.exists():
            with open(path, 'r', encoding='utf-8') as f:
                return json.load(f)
        return None

    def load_system_prompt(self, account_id: str, version: str) -> Optional[str]:
        """Load system prompt from storage."""
        path = self.accounts_path / account_id / version / "system_prompt.txt"
        if path.exists():
            with open(path, 'r', encoding='utf-8') as f:
                return f.read()
        return None

    def list_accounts(self) -> List[Dict[str, Any]]:
        """List all stored accounts."""
        accounts = []
        if self.accounts_path.exists():
            for d in sorted(self.accounts_path.iterdir()):
                if d.is_dir():
                    versions = [v.name for v in sorted(d.iterdir()) if v.is_dir()]
                    accounts.append({
                        "account_id": d.name,
                        "versions": versions,
                        "path": str(d),
                    })
        return accounts

    def save_batch_run(self, batch_id: str, results: List[Dict[str, Any]]) -> str:
        """Save batch run results. Returns path."""
        path = self.batch_path / f"batch_{batch_id}.json"
        with open(path, 'w', encoding='utf-8') as f:
            json.dump({
                "batch_id": batch_id,
                "timestamp": datetime.utcnow().isoformat(),
                "total_files": len(results),
                "successful": len([r for r in results if r.get("status") == "success"]),
                "failed": len([r for r in results if r.get("status") == "error"]),
                "results": results,
            }, f, indent=2, default=str)
        return str(path)

    def save_pipeline_log(self, account_id: str, pipeline: str, log_data: Dict[str, Any]) -> str:
        """Save pipeline execution log."""
        timestamp = datetime.utcnow().strftime("%Y%m%d_%H%M%S")
        path = self.logs_path / f"{account_id}_{pipeline}_{timestamp}.json"
        with open(path, 'w', encoding='utf-8') as f:
            json.dump(log_data, f, indent=2, default=str)
        return str(path)

    def clean_account(self, account_id: str) -> bool:
        """Remove all data for an account (for idempotent re-runs)."""
        account_dir = self.accounts_path / account_id
        if account_dir.exists():
            shutil.rmtree(account_dir)
            return True
        return False
