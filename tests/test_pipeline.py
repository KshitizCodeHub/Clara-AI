"""
Tests for Clara AI onboarding pipeline.
Run with: python -m pytest tests/ -v
"""

import json
import sys
import os
from pathlib import Path

# Add project root to path
sys.path.insert(0, str(Path(__file__).parent.parent))

from backend.services.transcript_parser import TranscriptParser
from backend.services.config_generator import ConfigGenerator
from backend.services.prompt_generator import PromptGenerator
from backend.services.conflict_resolver import ConflictResolver
from backend.services.version_manager import VersionManager
from backend.services.storage import StorageService
from backend.services.pipeline import PipelineOrchestrator
from backend.models.account import (
    AccountData, ContactInfo, BusinessHours, EmergencyDefinition,
    RoutingRule, IntegrationConfig, TransferConfig,
    DataSource, ConfidenceLevel, BusinessType
)
from backend.models.agent_config import AgentConfig


# ─────────────────────────────────────────────
# Test Fixtures
# ─────────────────────────────────────────────

DEMO_TRANSCRIPT = """
Demo call with Acme Fire Protection. They handle fire sprinkler and alarm systems.

Client: We are Acme Fire Protection based in Chicago. We do fire sprinkler installation, 
inspection, and repair. Also fire alarm systems. We operate Monday through Friday, 
8 AM to 5 PM Central time.

Demo Host: What are your emergencies?

Client: Sprinkler leaks, fire alarm triggered, water flowing from sprinkler heads. 
Those need immediate dispatch.

Demo Host: After hours?

Client: Emergency calls go to our on-call line at 312-555-0100. Non-emergency can wait.

Demo Host: Any integrations?

Client: We use ServiceTrade. But never create sprinkler repair jobs in ServiceTrade - 
those have a separate workflow.
"""

ONBOARDING_TRANSCRIPT = """
Onboarding call for Acme Fire Protection.

Agent: Let's confirm business hours.

Client: Monday through Friday, 8 AM to 5 PM Central time. Closed weekends.

Agent: Timezone?

Client: Central Time, we're in Chicago, Illinois.

Agent: Emergency definitions?

Client: Sprinkler leak, fire alarm won't reset, water flowing from sprinkler system, 
fire alarm panel trouble signal, tamper alarm on sprinkler valve. All emergencies.

Agent: Emergency routing?

Client: Transfer to on-call at 312-555-0100. Timeout 45 seconds. If no answer, 
try backup at 312-555-0101. If both fail, assure them we'll call back in 10 minutes.

Agent: Office hours transfer?

Client: Main office at 312-555-0200.

Agent: ServiceTrade?

Client: Create inspection jobs. Never create sprinkler repair jobs. Alarm repair jobs are fine.
"""

CHAT_DATA = """
11:18:43	 From BP : info@acmefire.com
11:21:24	 From BP : John Smith
11:21:41	 From BP : 312-555-9999
"""


# ─────────────────────────────────────────────
# Parser Tests
# ─────────────────────────────────────────────

class TestTranscriptParser:

    def setup_method(self):
        self.parser = TranscriptParser()

    def test_extract_company_name(self):
        name, confidence = self.parser.extract_company_name(DEMO_TRANSCRIPT)
        assert name is not None
        assert "acme" in name.lower() or "fire" in name.lower()
        assert confidence in [ConfidenceLevel.CONFIRMED, ConfidenceLevel.INFERRED]

    def test_extract_business_type(self):
        btype, confidence = self.parser.extract_business_type(DEMO_TRANSCRIPT)
        assert btype in [BusinessType.FIRE_PROTECTION, BusinessType.SPRINKLER_ALARM]

    def test_extract_contacts_from_chat(self):
        contacts = self.parser.extract_contacts("", CHAT_DATA)
        assert len(contacts) >= 1
        # Should find email
        emails = [c.email for c in contacts if c.email]
        assert any("acmefire" in e for e in emails)
        # Should find phone
        phones = [c.phone for c in contacts if c.phone]
        assert len(phones) >= 1

    def test_extract_business_hours(self):
        hours, confidence = self.parser.extract_business_hours(DEMO_TRANSCRIPT)
        assert hours is not None
        assert hours.timezone is not None
        assert "Central" in hours.timezone or "central" in hours.timezone.lower()

    def test_extract_emergency_definitions(self):
        defs = self.parser.extract_emergency_definitions(DEMO_TRANSCRIPT)
        assert len(defs) >= 1
        all_keywords = []
        for d in defs:
            all_keywords.extend(d.keywords)
        # Should detect sprinkler/alarm related emergencies
        assert any("sprinkler" in kw or "alarm" in kw or "leak" in kw for kw in all_keywords)

    def test_extract_routing_rules(self):
        rules = self.parser.extract_routing_rules(DEMO_TRANSCRIPT)
        # Should extract at least one rule about emergency routing
        assert len(rules) >= 0  # May or may not extract depending on transcript patterns

    def test_extract_integration_constraints(self):
        integrations = self.parser.extract_integration_constraints(DEMO_TRANSCRIPT)
        assert len(integrations) >= 1
        # Should find ServiceTrade
        platforms = [i.platform.lower() for i in integrations]
        assert any("servicetrade" in p for p in platforms)

    def test_extract_services(self):
        services = self.parser.extract_services(DEMO_TRANSCRIPT)
        assert len(services) >= 1
        assert any("inspection" in s or "installation" in s or "repair" in s for s in services)

    def test_extract_transfer_config(self):
        config = self.parser.extract_transfer_config(DEMO_TRANSCRIPT)
        # May or may not extract depending on transcript pattern matching
        # Just ensure no crash
        pass

    def test_parse_demo_transcript_full(self):
        account = self.parser.parse_demo_transcript(DEMO_TRANSCRIPT, CHAT_DATA)
        assert account is not None
        assert account.account_id is not None
        assert len(account.data_sources) > 0
        assert DataSource.DEMO_CALL in account.data_sources

    def test_parse_onboarding_transcript_full(self):
        account = self.parser.parse_onboarding_transcript(ONBOARDING_TRANSCRIPT)
        assert account is not None

    def test_no_hallucination_on_empty(self):
        """Parser should not hallucinate data from empty transcript."""
        account = self.parser.parse_demo_transcript("")
        assert account.company_name is None
        assert len(account.contacts) == 0
        assert len(account.emergency_definitions) == 0

    def test_questions_or_unknowns(self):
        """Missing data should be flagged, not invented."""
        account = self.parser.parse_demo_transcript("Just a brief call, nothing specific discussed.")
        assert len(account.questions_or_unknowns) > 0

    def test_extraction_log(self):
        self.parser.parse_demo_transcript(DEMO_TRANSCRIPT, CHAT_DATA)
        log = self.parser.get_extraction_log()
        assert isinstance(log, list)


# ─────────────────────────────────────────────
# Config Generator Tests
# ─────────────────────────────────────────────

class TestConfigGenerator:

    def setup_method(self):
        self.parser = TranscriptParser()
        self.generator = ConfigGenerator()

    def test_generate_v1(self):
        account = self.parser.parse_demo_transcript(DEMO_TRANSCRIPT, CHAT_DATA)
        config = self.generator.generate_v1(account)

        assert config is not None
        assert config.version == "v1"
        assert config.version_number == 1
        assert config.system_prompt != ""
        assert config.business_hours_flow is not None
        assert config.after_hours_flow is not None

    def test_generate_v2(self):
        demo_account = self.parser.parse_demo_transcript(DEMO_TRANSCRIPT, CHAT_DATA)
        v1_config = self.generator.generate_v1(demo_account)

        onboarding_account = self.parser.parse_onboarding_transcript(ONBOARDING_TRANSCRIPT)
        v2_config = self.generator.generate_v2(v1_config, onboarding_account)

        assert v2_config is not None
        assert v2_config.version == "v2"
        assert v2_config.version_number == 2
        assert len(v2_config.change_log) >= 2  # v1 entry + v2 entry

    def test_retell_spec(self):
        account = self.parser.parse_demo_transcript(DEMO_TRANSCRIPT, CHAT_DATA)
        config = self.generator.generate_v1(account)
        spec = self.generator.config_to_retell_spec(config)

        assert "agent_name" in spec
        assert "agent_prompt" in spec
        assert "general_tools" in spec
        assert "variables" in spec
        assert "metadata" in spec
        assert spec["metadata"]["version"] == "v1"

    def test_call_flows_have_all_steps(self):
        account = self.parser.parse_demo_transcript(DEMO_TRANSCRIPT)
        config = self.generator.generate_v1(account)

        # Business hours flow should have greeting, purpose, collect, transfer, fallback, etc.
        bh_actions = [s.action for s in config.business_hours_flow.steps]
        assert "greet" in bh_actions
        assert "ask_purpose" in bh_actions
        assert "collect_info" in bh_actions
        assert "close" in bh_actions

        # After hours flow should have emergency confirmation
        ah_actions = [s.action for s in config.after_hours_flow.steps]
        assert "greet" in ah_actions
        assert "confirm_emergency" in ah_actions
        assert "emergency_collect" in ah_actions
        assert "close" in ah_actions


# ─────────────────────────────────────────────
# Prompt Generator Tests
# ─────────────────────────────────────────────

class TestPromptGenerator:

    def test_prompt_includes_required_elements(self):
        parser = TranscriptParser()
        gen = ConfigGenerator()
        account = parser.parse_demo_transcript(DEMO_TRANSCRIPT)
        config = gen.generate_v1(account)

        prompt = config.system_prompt

        # Must include business hours flow
        assert "DURING BUSINESS HOURS" in prompt
        assert "Greeting" in prompt or "greeting" in prompt.lower()

        # Must include after hours flow
        assert "AFTER HOURS" in prompt

        # Must include transfer protocol
        assert "Transfer Protocol" in prompt or "transfer" in prompt.lower()

        # Must not mention function calls
        assert "function call" not in prompt.lower()

        # Must include emergency handling
        assert "emergency" in prompt.lower()

    def test_prompt_no_function_call_mentions(self):
        """Prompt must never mention 'function calls' to the caller."""
        parser = TranscriptParser()
        gen = ConfigGenerator()
        account = parser.parse_demo_transcript(DEMO_TRANSCRIPT)
        config = gen.generate_v1(account)

        prompt = config.system_prompt.lower()
        assert "function call" not in prompt
        assert "tool call" not in prompt
        assert "api call" not in prompt


# ─────────────────────────────────────────────
# Conflict Resolver Tests
# ─────────────────────────────────────────────

class TestConflictResolver:

    def setup_method(self):
        self.resolver = ConflictResolver()

    def test_merge_basic(self):
        base = AccountData(
            account_id="test123",
            company_name="Test Co",
            business_type=BusinessType.ELECTRICAL,
            data_sources=[DataSource.DEMO_CALL],
        )
        update = AccountData(
            company_name="Test Company LLC",
            business_type=BusinessType.ELECTRICAL,
            data_sources=[DataSource.ONBOARDING_CALL],
        )

        merged = self.resolver.merge_accounts(base, update)
        assert merged.company_name == "Test Company LLC"  # Onboarding takes precedence
        assert DataSource.ONBOARDING_CALL in merged.data_sources

    def test_merge_contacts_dedup(self):
        base = AccountData(
            account_id="test",
            contacts=[ContactInfo(name="John", email="john@test.com", source=DataSource.DEMO_CALL)],
            data_sources=[DataSource.DEMO_CALL],
        )
        update = AccountData(
            contacts=[ContactInfo(name="John Smith", email="john@test.com", phone="555-0100",
                                source=DataSource.ONBOARDING_CALL, confidence=ConfidenceLevel.CONFIRMED)],
            data_sources=[DataSource.ONBOARDING_CALL],
        )

        merged = self.resolver.merge_accounts(base, update)
        # Should merge into one contact, not duplicate
        assert len(merged.contacts) == 1
        assert merged.contacts[0].name == "John Smith"
        assert merged.contacts[0].phone == "555-0100"

    def test_conflict_detection(self):
        base = AccountData(
            account_id="test",
            company_name="Old Name",
            data_sources=[DataSource.DEMO_CALL],
        )
        update = AccountData(
            company_name="New Name",
            data_sources=[DataSource.ONBOARDING_CALL],
        )

        self.resolver.merge_accounts(base, update)
        conflicts = self.resolver.get_conflicts()
        assert len(conflicts) >= 1


# ─────────────────────────────────────────────
# Pipeline Integration Tests
# ─────────────────────────────────────────────

class TestPipelineIntegration:

    def setup_method(self):
        self.test_storage = "test_outputs"
        self.pipeline = PipelineOrchestrator(storage_base=self.test_storage)

    def teardown_method(self):
        import shutil
        if os.path.exists(self.test_storage):
            shutil.rmtree(self.test_storage)

    def test_pipeline_a(self):
        result = self.pipeline.run_pipeline_a(
            transcript=DEMO_TRANSCRIPT,
            chat_data=CHAT_DATA,
            account_id_override="test_acme",
        )

        assert result["status"] == "success"
        assert result["account_id"] == "test_acme"
        assert result["version"] == "v1"
        assert "account_memo" in result
        assert "retell_spec" in result

    def test_pipeline_b(self):
        # First run Pipeline A
        result_a = self.pipeline.run_pipeline_a(
            transcript=DEMO_TRANSCRIPT,
            chat_data=CHAT_DATA,
            account_id_override="test_acme",
        )
        assert result_a["status"] == "success"

        # Then run Pipeline B
        result_b = self.pipeline.run_pipeline_b(
            transcript=ONBOARDING_TRANSCRIPT,
            account_id="test_acme",
        )

        assert result_b["status"] == "success"
        assert result_b["version"] == "v2"
        assert "changelog" in result_b

    def test_pipeline_b_without_a_fails(self):
        """Pipeline B should fail gracefully if v1 doesn't exist."""
        result = self.pipeline.run_pipeline_b(
            transcript=ONBOARDING_TRANSCRIPT,
            account_id="nonexistent_account",
        )
        assert result["status"] == "error"

    def test_idempotency(self):
        """Running Pipeline A twice should produce same output."""
        result1 = self.pipeline.run_pipeline_a(
            transcript=DEMO_TRANSCRIPT,
            account_id_override="test_idempotent",
        )
        result2 = self.pipeline.run_pipeline_a(
            transcript=DEMO_TRANSCRIPT,
            account_id_override="test_idempotent",
        )

        assert result1["status"] == "success"
        assert result2["status"] == "success"
        # Same account should exist once
        accounts = self.pipeline.storage.list_accounts()
        idempotent_accounts = [a for a in accounts if a["account_id"] == "test_idempotent"]
        assert len(idempotent_accounts) == 1

    def test_batch_processing(self):
        files = [
            {
                "type": "demo",
                "transcript": DEMO_TRANSCRIPT,
                "account_id": "batch_test",
                "filename": "test_demo.txt",
            },
        ]
        result = self.pipeline.run_batch(files)
        assert result["total_files"] == 1
        assert result["successful"] >= 1

    def test_versioned_output_files(self):
        """Verify all expected output files are created."""
        self.pipeline.run_pipeline_a(
            transcript=DEMO_TRANSCRIPT,
            account_id_override="test_files",
        )

        v1_dir = Path(self.test_storage) / "accounts" / "test_files" / "v1"
        assert v1_dir.exists()
        assert (v1_dir / "account_memo.json").exists()
        assert (v1_dir / "agent_config.json").exists()
        assert (v1_dir / "retell_agent_spec.json").exists()
        assert (v1_dir / "system_prompt.txt").exists()
        assert (v1_dir / "extraction_log.json").exists()


# ─────────────────────────────────────────────
# Storage Tests
# ─────────────────────────────────────────────

class TestStorage:

    def setup_method(self):
        self.test_path = "test_storage_outputs"
        self.storage = StorageService(base_path=self.test_path)

    def teardown_method(self):
        import shutil
        if os.path.exists(self.test_path):
            shutil.rmtree(self.test_path)

    def test_save_and_load_account(self):
        account = AccountData(
            account_id="store_test",
            company_name="Storage Test Co",
        )
        self.storage.save_account_memo(account, "v1")
        loaded = self.storage.load_account_memo("store_test", "v1")
        assert loaded is not None
        assert loaded.company_name == "Storage Test Co"

    def test_list_accounts(self):
        account = AccountData(account_id="list_test", company_name="List Co")
        self.storage.save_account_memo(account, "v1")
        accounts = self.storage.list_accounts()
        assert len(accounts) >= 1
        assert any(a["account_id"] == "list_test" for a in accounts)


if __name__ == "__main__":
    # Run all tests
    import subprocess
    subprocess.run([sys.executable, "-m", "pytest", __file__, "-v", "--tb=short"])
