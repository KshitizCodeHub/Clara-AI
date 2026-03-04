"""
Pipeline orchestrator for Clara AI.
Coordinates the end-to-end flow:
  Pipeline A: Demo transcript → v1 account memo + agent config
  Pipeline B: Onboarding transcript → v2 account memo + agent config
"""

import json
import uuid
from typing import Optional, Dict, Any, List
from datetime import datetime

from backend.services.transcript_parser import TranscriptParser
from backend.services.config_generator import ConfigGenerator
from backend.services.version_manager import VersionManager
from backend.services.conflict_resolver import ConflictResolver
from backend.services.storage import StorageService
from backend.models.account import AccountData, DataSource


class PipelineOrchestrator:
    """
    Orchestrates the complete Clara AI onboarding pipeline.
    Designed to be called by FastAPI endpoints or n8n webhooks.
    """

    def __init__(self, storage_base: str = "outputs"):
        self.parser = TranscriptParser()
        self.config_gen = ConfigGenerator()
        self.version_mgr = VersionManager(storage_base=f"{storage_base}/accounts")
        self.conflict_resolver = ConflictResolver()
        self.storage = StorageService(base_path=storage_base)

    def run_pipeline_a(
        self,
        transcript: str,
        chat_data: str = "",
        account_id_override: Optional[str] = None,
        metadata: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """
        Pipeline A: Demo Call → Preliminary Agent (v1)
        
        Steps:
        1. Parse demo transcript → AccountData
        2. Generate v1 AgentConfig
        3. Generate Retell Agent Spec
        4. Store all artifacts
        5. Create version record

        Returns a summary dict with all outputs and paths.
        """
        pipeline_start = datetime.utcnow()
        result = {
            "pipeline": "A",
            "status": "success",
            "timestamp": pipeline_start.isoformat(),
            "errors": [],
            "warnings": [],
        }

        try:
            # Step 1: Parse demo transcript
            account = self.parser.parse_demo_transcript(transcript, chat_data)
            extraction_log = self.parser.get_extraction_log()

            # Override account ID if provided (for linking demo + onboarding)
            if account_id_override:
                account.account_id = account_id_override

            result["account_id"] = account.account_id
            result["company_name"] = account.company_name

            # Step 2: Generate v1 agent config
            v1_config = self.config_gen.generate_v1(account)

            # Step 3: Generate Retell spec
            retell_spec = self.config_gen.config_to_retell_spec(v1_config)

            # Step 4: Store artifacts (idempotent - overwrites if exists)
            self.storage.clean_account(account.account_id)  # Clean for idempotency

            paths = {
                "account_memo": self.storage.save_account_memo(account, "v1"),
                "agent_config": self.storage.save_agent_config(v1_config, "v1"),
                "retell_spec": self.storage.save_retell_spec(account.account_id, retell_spec, "v1"),
                "system_prompt": self.storage.save_system_prompt(account.account_id, v1_config.system_prompt, "v1"),
                "extraction_log": self.storage.save_extraction_log(account.account_id, extraction_log, "v1"),
            }

            # Step 5: Create version record
            version_record = self.version_mgr.save_version(
                account=account,
                config=v1_config,
                retell_spec=retell_spec,
                version_label="v1",
                source="demo_call",
                description="Preliminary agent generated from demo call transcript",
            )

            # Build result
            result.update({
                "version": "v1",
                "paths": paths,
                "account_memo": json.loads(account.model_dump_json()),
                "agent_config_summary": {
                    "company_name": v1_config.company_name,
                    "timezone": v1_config.timezone,
                    "business_hours": v1_config.business_hours_summary,
                    "emergency_keywords_count": len(v1_config.emergency_keywords),
                    "transfer_numbers": v1_config.transfer_numbers,
                    "missing_fields": v1_config.missing_fields,
                    "questions_or_unknowns": v1_config.questions_or_unknowns,
                    "assumptions_made": v1_config.assumptions_made,
                },
                "retell_spec": retell_spec,
                "extraction_stats": {
                    "total_extractions": len(extraction_log),
                    "contacts_found": len(account.contacts),
                    "services_found": len(account.services_offered),
                    "routing_rules_found": len(account.routing_rules),
                    "emergency_defs_found": len(account.emergency_definitions),
                    "integrations_found": len(account.integrations),
                },
            })

            # Warnings
            if v1_config.missing_fields:
                result["warnings"].append(f"Missing fields: {', '.join(v1_config.missing_fields)}")
            if v1_config.questions_or_unknowns:
                result["warnings"].append(f"{len(v1_config.questions_or_unknowns)} open questions remain")

        except Exception as e:
            result["status"] = "error"
            result["errors"].append(str(e))
            import traceback
            result["traceback"] = traceback.format_exc()

        # Log pipeline execution
        result["duration_ms"] = int((datetime.utcnow() - pipeline_start).total_seconds() * 1000)
        self.storage.save_pipeline_log(
            account_id=result.get("account_id", "unknown"),
            pipeline="pipeline_a",
            log_data=result,
        )

        return result

    def run_pipeline_b(
        self,
        transcript: str,
        account_id: str,
        chat_data: str = "",
        form_data: Optional[Dict[str, Any]] = None,
        metadata: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """
        Pipeline B: Onboarding → Agent Modification (v2)

        Steps:
        1. Load v1 account data and config
        2. Parse onboarding transcript → new AccountData
        3. Merge onboarding data with v1 data (conflict resolution)
        4. Generate v2 AgentConfig from merged data
        5. Generate changelog
        6. Store all artifacts

        Returns a summary dict with all outputs and paths.
        """
        pipeline_start = datetime.utcnow()
        result = {
            "pipeline": "B",
            "status": "success",
            "timestamp": pipeline_start.isoformat(),
            "account_id": account_id,
            "errors": [],
            "warnings": [],
        }

        try:
            # Step 1: Load v1 data
            v1_account = self.storage.load_account_memo(account_id, "v1")
            v1_config = self.storage.load_agent_config(account_id, "v1")

            if not v1_account or not v1_config:
                result["status"] = "error"
                result["errors"].append(f"No v1 data found for account {account_id}. Run Pipeline A first.")
                return result

            # Step 2: Parse onboarding transcript
            onboarding_account = self.parser.parse_onboarding_transcript(transcript, chat_data)
            extraction_log = self.parser.get_extraction_log()

            # Also parse form data if available
            form_account = None
            if form_data:
                form_account = self.parser.parse_onboarding_form(form_data)

            # Step 3: Merge data
            merged_account = self.conflict_resolver.merge_accounts(v1_account, onboarding_account)

            # Also merge form data if available
            if form_account:
                merged_account = self.conflict_resolver.merge_accounts(merged_account, form_account)

            merged_account.account_id = account_id
            conflicts = self.conflict_resolver.get_conflicts()

            # Step 4: Generate v2 config
            v2_config = self.config_gen.generate_v2(v1_config, merged_account)

            # Step 5: Generate Retell spec
            retell_spec = self.config_gen.config_to_retell_spec(v2_config)

            # Step 6: Generate changelog
            changelog = self.version_mgr.generate_changelog(account_id, v1_config, v2_config)

            # Step 7: Store artifacts
            paths = {
                "account_memo": self.storage.save_account_memo(merged_account, "v2"),
                "agent_config": self.storage.save_agent_config(v2_config, "v2"),
                "retell_spec": self.storage.save_retell_spec(account_id, retell_spec, "v2"),
                "system_prompt": self.storage.save_system_prompt(account_id, v2_config.system_prompt, "v2"),
                "extraction_log": self.storage.save_extraction_log(account_id, extraction_log, "v2"),
                "changelog": self.storage.save_changelog(account_id, changelog),
            }

            if conflicts:
                paths["conflicts"] = self.storage.save_conflicts(account_id, conflicts, "v2")

            # Step 8: Save version record
            self.version_mgr.save_version(
                account=merged_account,
                config=v2_config,
                retell_spec=retell_spec,
                version_label="v2",
                source="onboarding",
                description="Agent updated with onboarding call data",
            )

            # Build result
            result.update({
                "version": "v2",
                "company_name": merged_account.company_name,
                "paths": paths,
                "account_memo": json.loads(merged_account.model_dump_json()),
                "agent_config_summary": {
                    "company_name": v2_config.company_name,
                    "timezone": v2_config.timezone,
                    "business_hours": v2_config.business_hours_summary,
                    "emergency_keywords_count": len(v2_config.emergency_keywords),
                    "transfer_numbers": v2_config.transfer_numbers,
                    "missing_fields": v2_config.missing_fields,
                    "questions_or_unknowns": v2_config.questions_or_unknowns,
                },
                "retell_spec": retell_spec,
                "changelog": changelog,
                "conflicts_detected": len(conflicts),
                "conflicts_detail": conflicts,
                "changes_summary": changelog.get("summary", {}),
            })

            if conflicts:
                result["warnings"].append(f"{len(conflicts)} conflicts detected and resolved")
            if v2_config.questions_or_unknowns:
                result["warnings"].append(f"{len(v2_config.questions_or_unknowns)} questions still open")

        except Exception as e:
            result["status"] = "error"
            result["errors"].append(str(e))
            import traceback
            result["traceback"] = traceback.format_exc()

        result["duration_ms"] = int((datetime.utcnow() - pipeline_start).total_seconds() * 1000)
        self.storage.save_pipeline_log(
            account_id=account_id,
            pipeline="pipeline_b",
            log_data=result,
        )

        return result

    def run_batch(
        self,
        files: List[Dict[str, Any]],
    ) -> Dict[str, Any]:
        """
        Run batch processing on multiple transcript files.
        
        Each file dict should have:
        - "type": "demo" or "onboarding"
        - "transcript": transcript text
        - "chat_data": optional chat data
        - "account_id": optional (required for onboarding)
        - "filename": optional, for logging
        """
        batch_id = str(uuid.uuid4())[:8]
        batch_start = datetime.utcnow()
        results = []

        for i, file_info in enumerate(files):
            file_result = {
                "index": i,
                "filename": file_info.get("filename", f"file_{i}"),
                "type": file_info.get("type", "unknown"),
            }

            try:
                if file_info["type"] == "demo":
                    result = self.run_pipeline_a(
                        transcript=file_info["transcript"],
                        chat_data=file_info.get("chat_data", ""),
                        account_id_override=file_info.get("account_id"),
                    )
                    file_result.update({
                        "status": result["status"],
                        "account_id": result.get("account_id"),
                        "company_name": result.get("company_name"),
                        "version": "v1",
                        "errors": result.get("errors", []),
                        "warnings": result.get("warnings", []),
                    })
                elif file_info["type"] == "onboarding":
                    if not file_info.get("account_id"):
                        file_result["status"] = "error"
                        file_result["errors"] = ["account_id required for onboarding files"]
                    else:
                        result = self.run_pipeline_b(
                            transcript=file_info["transcript"],
                            account_id=file_info["account_id"],
                            chat_data=file_info.get("chat_data", ""),
                            form_data=file_info.get("form_data"),
                        )
                        file_result.update({
                            "status": result["status"],
                            "account_id": result.get("account_id"),
                            "company_name": result.get("company_name"),
                            "version": "v2",
                            "changes_summary": result.get("changes_summary"),
                            "errors": result.get("errors", []),
                            "warnings": result.get("warnings", []),
                        })
                else:
                    file_result["status"] = "error"
                    file_result["errors"] = [f"Unknown type: {file_info['type']}"]

            except Exception as e:
                file_result["status"] = "error"
                file_result["errors"] = [str(e)]

            results.append(file_result)

        # Save batch summary
        batch_summary = {
            "batch_id": batch_id,
            "timestamp": batch_start.isoformat(),
            "duration_ms": int((datetime.utcnow() - batch_start).total_seconds() * 1000),
            "total_files": len(results),
            "successful": len([r for r in results if r.get("status") == "success"]),
            "failed": len([r for r in results if r.get("status") == "error"]),
            "results": results,
        }

        self.storage.save_batch_run(batch_id, results)

        return batch_summary
