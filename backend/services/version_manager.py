"""
Version Manager for Clara AI agent configurations.
Handles version history, diffing, changelog generation,
and safe version transitions.
"""

import json
import copy
from typing import Optional, List, Dict, Any, Tuple
from datetime import datetime
from pathlib import Path

from backend.models.account import AccountData
from backend.models.agent_config import AgentConfig
from backend.models.version import VersionRecord, VersionHistory, FieldChange


class VersionManager:
    """Manages versioning of agent configurations with full history and changelogs."""

    def __init__(self, storage_base: str = "outputs/accounts"):
        self.storage_base = Path(storage_base)
        self.storage_base.mkdir(parents=True, exist_ok=True)

    def _account_dir(self, account_id: str) -> Path:
        d = self.storage_base / account_id
        d.mkdir(parents=True, exist_ok=True)
        return d

    def _version_dir(self, account_id: str, version: str) -> Path:
        d = self._account_dir(account_id) / version
        d.mkdir(parents=True, exist_ok=True)
        return d

    def save_version(
        self,
        account: AccountData,
        config: AgentConfig,
        retell_spec: Dict[str, Any],
        version_label: str,
        source: str,
        description: str,
        changes: Optional[List[FieldChange]] = None,
    ) -> VersionRecord:
        """
        Save a new version of the agent configuration.
        Creates all output artifacts in the versioned directory.
        """
        version_dir = self._version_dir(config.account_id, version_label)

        # Save account memo
        account_path = version_dir / "account_memo.json"
        account_dict = json.loads(account.model_dump_json())
        with open(account_path, 'w', encoding='utf-8') as f:
            json.dump(account_dict, f, indent=2, default=str)

        # Save agent config
        config_path = version_dir / "agent_config.json"
        config_dict = json.loads(config.model_dump_json())
        with open(config_path, 'w', encoding='utf-8') as f:
            json.dump(config_dict, f, indent=2, default=str)

        # Save Retell spec
        retell_path = version_dir / "retell_agent_spec.json"
        with open(retell_path, 'w', encoding='utf-8') as f:
            json.dump(retell_spec, f, indent=2, default=str)

        # Save system prompt as separate file for easy reading
        prompt_path = version_dir / "system_prompt.txt"
        with open(prompt_path, 'w', encoding='utf-8') as f:
            f.write(config.system_prompt)

        # Save extraction log if available
        log_path = version_dir / "extraction_log.json"
        # Will be populated by the pipeline

        # Create version record
        record = VersionRecord(
            account_id=config.account_id,
            version_label=version_label,
            version_number=config.version_number,
            source=source,
            description=description,
            config_snapshot=config_dict,
            changes=changes or [],
            created_at=datetime.utcnow(),
        )

        # Save version record
        record_path = version_dir / "version_record.json"
        with open(record_path, 'w', encoding='utf-8') as f:
            json.dump(json.loads(record.model_dump_json()), f, indent=2, default=str)

        # Update version history
        self._update_history(config.account_id, record)

        return record

    def _update_history(self, account_id: str, record: VersionRecord):
        """Update the account's version history file."""
        history_path = self._account_dir(account_id) / "version_history.json"

        if history_path.exists():
            with open(history_path, 'r', encoding='utf-8') as f:
                history_data = json.load(f)
            history = VersionHistory(**history_data)
        else:
            history = VersionHistory(account_id=account_id)

        history.versions.append(record)
        history.current_version = record.version_number

        with open(history_path, 'w', encoding='utf-8') as f:
            json.dump(json.loads(history.model_dump_json()), f, indent=2, default=str)

    def generate_changelog(
        self,
        account_id: str,
        v1_config: AgentConfig,
        v2_config: AgentConfig,
    ) -> Dict[str, Any]:
        """Generate a detailed changelog between v1 and v2."""
        changes = []

        # Compare top-level fields
        field_pairs = [
            ("company_name", v1_config.company_name, v2_config.company_name),
            ("timezone", v1_config.timezone, v2_config.timezone),
            ("business_hours_summary", v1_config.business_hours_summary, v2_config.business_hours_summary),
            ("transfer_timeout", v1_config.transfer_timeout, v2_config.transfer_timeout),
            ("max_transfer_retries", v1_config.max_transfer_retries, v2_config.max_transfer_retries),
        ]

        for field_name, old_val, new_val in field_pairs:
            if old_val != new_val:
                change_type = "added" if old_val is None else ("removed" if new_val is None else "modified")
                changes.append(FieldChange(
                    field_path=field_name,
                    old_value=old_val,
                    new_value=new_val,
                    change_type=change_type,
                    source=v2_config.source_version,
                    reason=f"Updated from {v2_config.source_version}",
                ))

        # Compare emergency keywords
        old_kw = set(v1_config.emergency_keywords)
        new_kw = set(v2_config.emergency_keywords)
        if old_kw != new_kw:
            changes.append(FieldChange(
                field_path="emergency_keywords",
                old_value=list(old_kw),
                new_value=list(new_kw),
                change_type="modified",
                source=v2_config.source_version,
                reason=f"Added: {list(new_kw - old_kw)}, Removed: {list(old_kw - new_kw)}",
            ))

        # Compare transfer numbers
        if v1_config.transfer_numbers != v2_config.transfer_numbers:
            changes.append(FieldChange(
                field_path="transfer_numbers",
                old_value=v1_config.transfer_numbers,
                new_value=v2_config.transfer_numbers,
                change_type="modified",
                source=v2_config.source_version,
            ))

        # Compare integration constraints
        old_constraints = set(v1_config.integration_constraints)
        new_constraints = set(v2_config.integration_constraints)
        if old_constraints != new_constraints:
            changes.append(FieldChange(
                field_path="integration_constraints",
                old_value=list(old_constraints),
                new_value=list(new_constraints),
                change_type="modified",
                source=v2_config.source_version,
                reason=f"Added: {list(new_constraints - old_constraints)}",
            ))

        # Compare special instructions
        if v1_config.special_instructions != v2_config.special_instructions:
            changes.append(FieldChange(
                field_path="special_instructions",
                old_value=v1_config.special_instructions,
                new_value=v2_config.special_instructions,
                change_type="modified",
                source=v2_config.source_version,
            ))

        # Compare unknowns
        resolved = [q for q in v1_config.questions_or_unknowns if q not in v2_config.questions_or_unknowns]
        new_unknowns = [q for q in v2_config.questions_or_unknowns if q not in v1_config.questions_or_unknowns]

        # Build changelog document
        changelog = {
            "account_id": account_id,
            "from_version": v1_config.version,
            "to_version": v2_config.version,
            "generated_at": datetime.utcnow().isoformat(),
            "summary": {
                "total_changes": len(changes),
                "fields_added": len([c for c in changes if c.change_type == "added"]),
                "fields_modified": len([c for c in changes if c.change_type == "modified"]),
                "fields_removed": len([c for c in changes if c.change_type == "removed"]),
                "unknowns_resolved": len(resolved),
                "new_unknowns": len(new_unknowns),
            },
            "changes": [json.loads(c.model_dump_json()) for c in changes],
            "resolved_unknowns": resolved,
            "new_unknowns": new_unknowns,
            "remaining_unknowns": v2_config.questions_or_unknowns,
        }

        # Save changelog
        changelog_dir = self._account_dir(account_id)
        changelog_path = changelog_dir / "changelog_v1_to_v2.json"
        with open(changelog_path, 'w', encoding='utf-8') as f:
            json.dump(changelog, f, indent=2, default=str)

        # Also save as human-readable markdown
        md_path = changelog_dir / "changelog_v1_to_v2.md"
        md_content = self._changelog_to_markdown(changelog)
        with open(md_path, 'w', encoding='utf-8') as f:
            f.write(md_content)

        return changelog

    def _changelog_to_markdown(self, changelog: Dict[str, Any]) -> str:
        """Convert changelog to human-readable markdown."""
        md = f"""# Changelog: {changelog['from_version']} → {changelog['to_version']}

**Account:** {changelog['account_id']}
**Generated:** {changelog['generated_at']}

## Summary
- **Total Changes:** {changelog['summary']['total_changes']}
- **Fields Added:** {changelog['summary']['fields_added']}
- **Fields Modified:** {changelog['summary']['fields_modified']}
- **Fields Removed:** {changelog['summary']['fields_removed']}
- **Unknowns Resolved:** {changelog['summary']['unknowns_resolved']}
- **New Unknowns:** {changelog['summary']['new_unknowns']}

## Detailed Changes

"""
        for change in changelog['changes']:
            md += f"### `{change['field_path']}`\n"
            md += f"- **Type:** {change['change_type']}\n"
            md += f"- **Source:** {change['source']}\n"
            if change.get('old_value') is not None:
                md += f"- **Old Value:** {json.dumps(change['old_value'], default=str)}\n"
            if change.get('new_value') is not None:
                md += f"- **New Value:** {json.dumps(change['new_value'], default=str)}\n"
            if change.get('reason'):
                md += f"- **Reason:** {change['reason']}\n"
            md += "\n"

        if changelog['resolved_unknowns']:
            md += "## Resolved Unknowns\n\n"
            for q in changelog['resolved_unknowns']:
                md += f"- ✅ {q}\n"
            md += "\n"

        if changelog['remaining_unknowns']:
            md += "## Remaining Unknowns\n\n"
            for q in changelog['remaining_unknowns']:
                md += f"- ❓ {q}\n"
            md += "\n"

        return md

    def get_history(self, account_id: str) -> Optional[VersionHistory]:
        """Load version history for an account."""
        history_path = self._account_dir(account_id) / "version_history.json"
        if history_path.exists():
            with open(history_path, 'r', encoding='utf-8') as f:
                return VersionHistory(**json.load(f))
        return None

    def load_config(self, account_id: str, version: str) -> Optional[AgentConfig]:
        """Load a specific version of an agent config."""
        config_path = self._version_dir(account_id, version) / "agent_config.json"
        if config_path.exists():
            with open(config_path, 'r', encoding='utf-8') as f:
                return AgentConfig(**json.load(f))
        return None

    def load_account(self, account_id: str, version: str) -> Optional[AccountData]:
        """Load a specific version of account data."""
        account_path = self._version_dir(account_id, version) / "account_memo.json"
        if account_path.exists():
            with open(account_path, 'r', encoding='utf-8') as f:
                return AccountData(**json.load(f))
        return None

    def list_accounts(self) -> List[Dict[str, Any]]:
        """List all accounts with their version info."""
        accounts = []
        if self.storage_base.exists():
            for account_dir in self.storage_base.iterdir():
                if account_dir.is_dir():
                    history = self.get_history(account_dir.name)
                    accounts.append({
                        "account_id": account_dir.name,
                        "current_version": history.current_version if history else 0,
                        "total_versions": len(history.versions) if history else 0,
                        "versions": [v.version_label for v in history.versions] if history else [],
                    })
        return accounts
