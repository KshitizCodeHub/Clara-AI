"""
Agent Config Generator for Clara AI.
Converts AccountData into a deployable AgentConfig (Retell Agent Spec).
Handles both v1 (demo) and v2 (onboarding) generation.
"""

from typing import Optional, List, Dict, Any
from datetime import datetime

from backend.models.account import AccountData, DataSource, ConfidenceLevel
from backend.models.agent_config import AgentConfig, CallFlow, CallFlowStep
from backend.services.prompt_generator import PromptGenerator


class ConfigGenerator:
    """Generates Retell-compatible agent configurations from account data."""

    def __init__(self):
        self.prompt_generator = PromptGenerator()

    def generate_v1(self, account: AccountData) -> AgentConfig:
        """
        Generate v1 (preliminary) agent configuration from demo call data.
        This is exploratory — marks many fields as assumptions.
        """
        config = AgentConfig(
            account_id=account.account_id,
            version="v1",
            version_number=1,
            agent_name="Clara",
            company_name=account.company_name,
            industry=account.business_type.value if account.business_type else None,
            source_version="demo",
            created_at=datetime.utcnow(),
        )

        # Business hours summary
        if account.business_hours:
            bh = account.business_hours
            config.timezone = bh.timezone
            hours_parts = []
            for day in ['monday', 'tuesday', 'wednesday', 'thursday', 'friday', 'saturday', 'sunday']:
                val = getattr(bh, day, None)
                if val and val != "Closed":
                    hours_parts.append(f"{day.capitalize()}: {val}")
                elif val == "Closed":
                    hours_parts.append(f"{day.capitalize()}: Closed")
            config.business_hours_summary = "; ".join(hours_parts) if hours_parts else None
        else:
            config.missing_fields.append("business_hours")

        # Emergency keywords
        for ed in account.emergency_definitions:
            config.emergency_keywords.extend(ed.keywords)
        config.emergency_keywords = list(set(config.emergency_keywords))
        if not config.emergency_keywords:
            config.missing_fields.append("emergency_keywords")

        # Transfer numbers
        if account.transfer_config and account.transfer_config.transfer_number:
            config.transfer_numbers["primary"] = account.transfer_config.transfer_number
            config.transfer_timeout = account.transfer_config.timeout_seconds
            config.max_transfer_retries = account.transfer_config.max_retries
        else:
            config.missing_fields.append("transfer_numbers")

        for rule in account.routing_rules:
            if rule.transfer_number:
                label = "emergency" if rule.priority >= 80 else "general"
                config.transfer_numbers[label] = rule.transfer_number

        # Integration flags
        for integ in account.integrations:
            config.integrations_enabled[integ.platform] = integ.enabled
            config.integration_constraints.extend(integ.constraints)

        # Special instructions
        config.special_instructions = account.special_instructions

        # Generate call flows
        config.business_hours_flow = self._build_business_hours_flow(account)
        config.after_hours_flow = self._build_after_hours_flow(account)

        # Generate the system prompt
        config.system_prompt = self.prompt_generator.generate_prompt(account, config)

        # Carry forward unknowns and assumptions
        config.questions_or_unknowns = account.questions_or_unknowns
        config.assumptions_made = account.assumptions_made

        # Change log entry
        config.change_log.append({
            "version": "v1",
            "timestamp": datetime.utcnow().isoformat(),
            "source": "demo_call",
            "description": "Initial agent configuration generated from demo call transcript",
            "fields_set": [f for f in self._get_populated_fields(config)],
            "fields_missing": config.missing_fields,
        })

        return config

    def generate_v2(self, v1_config: AgentConfig, updated_account: AccountData) -> AgentConfig:
        """
        Generate v2 (confirmed) agent configuration by merging onboarding data
        into the existing v1 config.
        """
        import copy
        config = copy.deepcopy(v1_config)
        config.version = "v2"
        config.version_number = 2
        config.source_version = "onboarding"
        changes = []

        # Update company name if provided
        if updated_account.company_name and updated_account.company_name != config.company_name:
            changes.append({
                "field": "company_name",
                "old": config.company_name,
                "new": updated_account.company_name,
                "reason": "Updated from onboarding data",
            })
            config.company_name = updated_account.company_name

        # Update business hours
        if updated_account.business_hours:
            bh = updated_account.business_hours
            old_summary = config.business_hours_summary
            config.timezone = bh.timezone or config.timezone
            hours_parts = []
            for day in ['monday', 'tuesday', 'wednesday', 'thursday', 'friday', 'saturday', 'sunday']:
                val = getattr(bh, day, None)
                if val and val != "Closed":
                    hours_parts.append(f"{day.capitalize()}: {val}")
                elif val == "Closed":
                    hours_parts.append(f"{day.capitalize()}: Closed")
            new_summary = "; ".join(hours_parts) if hours_parts else None
            if new_summary and new_summary != old_summary:
                changes.append({
                    "field": "business_hours_summary",
                    "old": old_summary,
                    "new": new_summary,
                    "reason": "Confirmed during onboarding",
                })
                config.business_hours_summary = new_summary
            if "business_hours" in config.missing_fields:
                config.missing_fields.remove("business_hours")

        # Update emergency keywords
        if updated_account.emergency_definitions:
            new_keywords = []
            for ed in updated_account.emergency_definitions:
                new_keywords.extend(ed.keywords)
            new_keywords = list(set(new_keywords))
            if new_keywords and set(new_keywords) != set(config.emergency_keywords):
                changes.append({
                    "field": "emergency_keywords",
                    "old": config.emergency_keywords,
                    "new": new_keywords,
                    "reason": "Emergency definitions confirmed during onboarding",
                })
                config.emergency_keywords = new_keywords
            if "emergency_keywords" in config.missing_fields:
                config.missing_fields.remove("emergency_keywords")

        # Update transfer config
        if updated_account.transfer_config and updated_account.transfer_config.transfer_number:
            tc = updated_account.transfer_config
            old_numbers = dict(config.transfer_numbers)
            config.transfer_numbers["primary"] = tc.transfer_number
            config.transfer_timeout = tc.timeout_seconds
            config.max_transfer_retries = tc.max_retries
            if dict(config.transfer_numbers) != old_numbers:
                changes.append({
                    "field": "transfer_numbers",
                    "old": old_numbers,
                    "new": dict(config.transfer_numbers),
                    "reason": "Transfer configuration confirmed during onboarding",
                })
            if "transfer_numbers" in config.missing_fields:
                config.missing_fields.remove("transfer_numbers")

        # Update routing rules (merge from onboarding)
        for rule in updated_account.routing_rules:
            if rule.transfer_number:
                label = "emergency" if rule.priority >= 80 else "general"
                if label not in config.transfer_numbers or config.transfer_numbers[label] != rule.transfer_number:
                    changes.append({
                        "field": f"transfer_numbers.{label}",
                        "old": config.transfer_numbers.get(label),
                        "new": rule.transfer_number,
                        "reason": f"Routing rule added/updated from onboarding",
                    })
                    config.transfer_numbers[label] = rule.transfer_number

        # Update integration constraints
        if updated_account.integrations:
            for integ in updated_account.integrations:
                old_enabled = config.integrations_enabled.get(integ.platform)
                config.integrations_enabled[integ.platform] = integ.enabled
                new_constraints = [c for c in integ.constraints if c not in config.integration_constraints]
                config.integration_constraints.extend(new_constraints)
                if old_enabled != integ.enabled or new_constraints:
                    changes.append({
                        "field": f"integration.{integ.platform}",
                        "old": {"enabled": old_enabled},
                        "new": {"enabled": integ.enabled, "new_constraints": new_constraints},
                        "reason": "Integration config updated from onboarding",
                    })

        # Update special instructions
        if updated_account.special_instructions:
            new_instructions = [i for i in updated_account.special_instructions if i not in config.special_instructions]
            if new_instructions:
                changes.append({
                    "field": "special_instructions",
                    "old_count": len(config.special_instructions),
                    "added": new_instructions,
                    "reason": "New instructions from onboarding",
                })
                config.special_instructions.extend(new_instructions)

        # Rebuild call flows with updated data
        config.business_hours_flow = self._build_business_hours_flow(updated_account)
        config.after_hours_flow = self._build_after_hours_flow(updated_account)

        # Regenerate system prompt with updated data
        config.system_prompt = self.prompt_generator.generate_prompt(updated_account, config)

        # Update unknowns - remove items that are now resolved
        remaining_unknowns = []
        for q in config.questions_or_unknowns:
            resolved = False
            if "business hours" in q.lower() and updated_account.business_hours:
                resolved = True
            if "timezone" in q.lower() and updated_account.business_hours and updated_account.business_hours.timezone:
                resolved = True
            if "emergency" in q.lower() and updated_account.emergency_definitions:
                resolved = True
            if "routing" in q.lower() and updated_account.routing_rules:
                resolved = True
            if "transfer" in q.lower() and updated_account.transfer_config:
                resolved = True
            if "contact" in q.lower() and updated_account.contacts:
                resolved = True
            if "integration" in q.lower() and updated_account.integrations:
                resolved = True
            if not resolved:
                remaining_unknowns.append(q)
        # Add any new unknowns from onboarding
        for q in updated_account.questions_or_unknowns:
            if q not in remaining_unknowns:
                remaining_unknowns.append(q)
        config.questions_or_unknowns = remaining_unknowns

        # Change log
        config.change_log.append({
            "version": "v2",
            "timestamp": datetime.utcnow().isoformat(),
            "source": "onboarding",
            "description": "Agent configuration updated with onboarding data",
            "changes": changes,
            "resolved_unknowns": [q for q in v1_config.questions_or_unknowns if q not in remaining_unknowns],
            "remaining_unknowns": remaining_unknowns,
        })

        return config

    def _build_business_hours_flow(self, account: AccountData) -> CallFlow:
        """Build the business hours call flow."""
        steps = [
            CallFlowStep(
                order=1,
                action="greet",
                description="Greet the caller professionally",
                script=f"Thank you for calling {account.company_name or '[Company Name]'}. This is Clara, how can I help you today?",
            ),
            CallFlowStep(
                order=2,
                action="ask_purpose",
                description="Determine the purpose of the call",
                script="Could you briefly describe what you're calling about?",
            ),
            CallFlowStep(
                order=3,
                action="collect_info",
                description="Collect caller name and callback number",
                script="May I have your name and a good callback number?",
            ),
            CallFlowStep(
                order=4,
                action="route_or_transfer",
                description="Transfer or route the call based on purpose",
                script="Let me connect you with the right person. One moment please.",
                conditions=["If service request: transfer to office", "If emergency: transfer immediately"],
            ),
            CallFlowStep(
                order=5,
                action="transfer_fallback",
                description="Handle transfer failure",
                script="I apologize, I wasn't able to reach anyone at the moment. I've taken down your information and someone will get back to you shortly.",
                conditions=["Transfer timeout exceeded", "No answer"],
            ),
            CallFlowStep(
                order=6,
                action="confirm_next_steps",
                description="Confirm what will happen next",
                script="Your information has been noted and a team member will follow up with you shortly.",
            ),
            CallFlowStep(
                order=7,
                action="anything_else",
                description="Check if caller needs anything else",
                script="Is there anything else I can help you with?",
                next_steps={"yes": "ask_purpose", "no": "close"},
            ),
            CallFlowStep(
                order=8,
                action="close",
                description="Close the call professionally",
                script=f"Thank you for calling {account.company_name or '[Company Name]'}. Have a great day!",
            ),
        ]

        return CallFlow(
            name="business_hours_flow",
            description="Call flow during regular business hours",
            steps=steps,
        )

    def _build_after_hours_flow(self, account: AccountData) -> CallFlow:
        """Build the after-hours call flow."""
        steps = [
            CallFlowStep(
                order=1,
                action="greet",
                description="Greet and inform caller it's after hours",
                script=f"Thank you for calling {account.company_name or '[Company Name]'}. You've reached us outside of our regular business hours. This is Clara, how can I assist you?",
            ),
            CallFlowStep(
                order=2,
                action="ask_purpose",
                description="Determine the purpose of the call",
                script="Could you briefly describe what you're calling about?",
            ),
            CallFlowStep(
                order=3,
                action="confirm_emergency",
                description="Determine if this is an emergency",
                script="Is this an emergency situation that requires immediate attention?",
                next_steps={"yes": "emergency_collect", "no": "non_emergency_collect"},
            ),
            # Emergency path
            CallFlowStep(
                order=4,
                action="emergency_collect",
                description="Collect emergency caller information immediately",
                script="I understand this is urgent. I need to collect some information quickly. May I have your name, callback number, and the address or location of the emergency?",
                conditions=["Emergency confirmed"],
            ),
            CallFlowStep(
                order=5,
                action="emergency_transfer",
                description="Attempt emergency transfer",
                script="I'm going to connect you with our on-call team right away. Please hold.",
                conditions=["Emergency call with info collected"],
            ),
            CallFlowStep(
                order=6,
                action="emergency_transfer_fallback",
                description="Handle emergency transfer failure",
                script="I apologize, I wasn't able to reach the on-call team directly. I want to assure you that your information has been flagged as urgent and our team will contact you back within minutes.",
                conditions=["Emergency transfer failed"],
            ),
            # Non-emergency path
            CallFlowStep(
                order=7,
                action="non_emergency_collect",
                description="Collect non-emergency details",
                script="No problem. Let me take down your information so our team can follow up with you during business hours. May I have your name, callback number, and a brief description of what you need?",
                conditions=["Non-emergency confirmed"],
            ),
            CallFlowStep(
                order=8,
                action="non_emergency_confirm",
                description="Confirm non-emergency follow-up",
                script="Thank you. I've noted your information and our team will reach out to you when we reopen during regular business hours.",
            ),
            # Common closing
            CallFlowStep(
                order=9,
                action="anything_else",
                description="Check if caller needs anything else",
                script="Is there anything else I can help you with?",
                next_steps={"yes": "ask_purpose", "no": "close"},
            ),
            CallFlowStep(
                order=10,
                action="close",
                description="Close the call",
                script=f"Thank you for calling {account.company_name or '[Company Name]'}. Have a good evening!",
            ),
        ]

        return CallFlow(
            name="after_hours_flow",
            description="Call flow outside of regular business hours",
            steps=steps,
        )

    def _get_populated_fields(self, config: AgentConfig) -> List[str]:
        """Get list of fields that have values."""
        populated = []
        if config.company_name:
            populated.append("company_name")
        if config.business_hours_summary:
            populated.append("business_hours_summary")
        if config.timezone:
            populated.append("timezone")
        if config.emergency_keywords:
            populated.append("emergency_keywords")
        if config.transfer_numbers:
            populated.append("transfer_numbers")
        if config.integrations_enabled:
            populated.append("integrations_enabled")
        if config.special_instructions:
            populated.append("special_instructions")
        if config.system_prompt:
            populated.append("system_prompt")
        return populated

    def config_to_retell_spec(self, config: AgentConfig) -> Dict[str, Any]:
        """
        Convert AgentConfig to a Retell-compatible agent specification.
        This produces the JSON that would be used to create/update a Retell agent.
        """
        spec = {
            "agent_name": f"{config.agent_name} - {config.company_name or 'Unknown'}",
            "voice_id": "eleven_monolingual_v1",
            "voice_style": "professional, warm, efficient",
            "language": "en-US",
            "response_engine": {
                "type": "retell-llm",
                "llm_id": None,  # Would be set when deploying
            },
            "agent_prompt": config.system_prompt,
            "general_tools": [
                {
                    "type": "transfer_call",
                    "name": "transfer_call",
                    "description": "Transfer the call to specified number",
                    "number": config.transfer_numbers.get("primary", ""),
                    "speak_during_transfer": True,
                    "speak_after_transfer_fails": True,
                },
                {
                    "type": "end_call",
                    "name": "end_call",
                    "description": "End the call after proper closing",
                },
            ],
            "ambient_sound": None,
            "boosted_keywords": config.emergency_keywords[:20],
            "opt_out_sensitive_data_storage": True,
            "metadata": {
                "account_id": config.account_id,
                "version": config.version,
                "version_number": config.version_number,
                "source": config.source_version,
                "created_at": config.created_at.isoformat(),
                "timezone": config.timezone,
                "business_hours": config.business_hours_summary,
            },
            "variables": {
                "company_name": config.company_name or "[COMPANY_NAME]",
                "timezone": config.timezone or "[TIMEZONE]",
                "business_hours": config.business_hours_summary or "[BUSINESS_HOURS]",
                "primary_transfer_number": config.transfer_numbers.get("primary", "[TRANSFER_NUMBER]"),
                "emergency_transfer_number": config.transfer_numbers.get("emergency", config.transfer_numbers.get("primary", "[EMERGENCY_NUMBER]")),
                "transfer_timeout_seconds": config.transfer_timeout,
                "max_transfer_retries": config.max_transfer_retries,
            },
            "call_transfer_protocol": {
                "timeout_seconds": config.transfer_timeout,
                "max_retries": config.max_transfer_retries,
                "on_failure": "Apologize sincerely, confirm collected information, assure prompt follow-up",
            },
            "version_info": {
                "version": config.version,
                "change_log": config.change_log,
                "questions_or_unknowns": config.questions_or_unknowns,
                "assumptions_made": config.assumptions_made,
                "missing_fields": config.missing_fields,
            },
        }

        # Add emergency transfer if different from primary
        if config.transfer_numbers.get("emergency") and config.transfer_numbers["emergency"] != config.transfer_numbers.get("primary"):
            spec["general_tools"].insert(1, {
                "type": "transfer_call",
                "name": "emergency_transfer",
                "description": "Transfer emergency calls to on-call/dispatch",
                "number": config.transfer_numbers["emergency"],
                "speak_during_transfer": True,
                "speak_after_transfer_fails": True,
            })

        return spec
