"""
Conflict Resolver for Clara AI.
Handles merging of data from multiple sources (demo, onboarding, forms)
with intelligent conflict detection and resolution.
"""

import json
from typing import Optional, List, Dict, Any, Tuple
from datetime import datetime

from backend.models.account import (
    AccountData, ContactInfo, BusinessHours, EmergencyDefinition,
    RoutingRule, IntegrationConfig, TransferConfig,
    DataSource, ConfidenceLevel
)


class ConflictRecord:
    """Records a detected conflict between data sources."""
    def __init__(self, field: str, source_a: str, value_a: Any,
                 source_b: str, value_b: Any, resolution: str,
                 resolved_value: Any):
        self.field = field
        self.source_a = source_a
        self.value_a = value_a
        self.source_b = source_b
        self.value_b = value_b
        self.resolution = resolution
        self.resolved_value = resolved_value
        self.timestamp = datetime.utcnow().isoformat()

    def to_dict(self) -> Dict[str, Any]:
        return {
            "field": self.field,
            "source_a": self.source_a,
            "value_a": str(self.value_a)[:200],
            "source_b": self.source_b,
            "value_b": str(self.value_b)[:200],
            "resolution": self.resolution,
            "resolved_value": str(self.resolved_value)[:200],
            "timestamp": self.timestamp,
        }


# Priority: forms > onboarding > demo > manual
SOURCE_PRIORITY = {
    DataSource.ONBOARDING_FORM: 4,
    DataSource.ONBOARDING_CALL: 3,
    DataSource.DEMO_CALL: 2,
    DataSource.MANUAL_ENTRY: 1,
}

CONFIDENCE_PRIORITY = {
    ConfidenceLevel.CONFIRMED: 4,
    ConfidenceLevel.INFERRED: 3,
    ConfidenceLevel.ASSUMED: 2,
    ConfidenceLevel.UNKNOWN: 1,
}


class ConflictResolver:
    """
    Merges account data from multiple stages (demo -> onboarding -> form)
    with proper conflict detection and resolution.
    """

    def __init__(self):
        self.conflicts: List[ConflictRecord] = []

    def merge_accounts(
        self,
        base: AccountData,
        update: AccountData,
    ) -> AccountData:
        """
        Merge update data into base account data.
        Onboarding/form data takes precedence over demo data.
        Returns a new AccountData with merged fields.
        """
        self.conflicts = []
        import copy
        merged = copy.deepcopy(base)
        merged.updated_at = datetime.utcnow()

        # Merge company name
        if update.company_name:
            if base.company_name and base.company_name != update.company_name:
                self._record_conflict(
                    "company_name", base.data_sources[0].value if base.data_sources else "demo",
                    base.company_name,
                    update.data_sources[0].value if update.data_sources else "onboarding",
                    update.company_name,
                    "Onboarding data takes precedence",
                    update.company_name,
                )
            merged.company_name = update.company_name

        # Merge business type
        if update.business_type and update.business_type.value != "other":
            if base.business_type and base.business_type != update.business_type:
                self._record_conflict(
                    "business_type",
                    "demo", base.business_type.value,
                    "onboarding", update.business_type.value,
                    "Onboarding confirmation preferred",
                    update.business_type.value,
                )
            merged.business_type = update.business_type

        # Merge contacts
        merged.contacts = self._merge_contacts(base.contacts, update.contacts)

        # Merge business hours
        if update.business_hours:
            merged.business_hours = self._merge_business_hours(
                base.business_hours, update.business_hours
            )
        
        # Merge emergency definitions
        if update.emergency_definitions:
            merged.emergency_definitions = self._merge_emergency_definitions(
                base.emergency_definitions, update.emergency_definitions
            )

        # Merge routing rules
        if update.routing_rules:
            merged.routing_rules = self._merge_routing_rules(
                base.routing_rules, update.routing_rules
            )

        # Merge integrations
        if update.integrations:
            merged.integrations = self._merge_integrations(
                base.integrations, update.integrations
            )

        # Merge transfer config
        if update.transfer_config:
            if base.transfer_config:
                merged.transfer_config = self._merge_transfer_config(
                    base.transfer_config, update.transfer_config
                )
            else:
                merged.transfer_config = update.transfer_config

        # Merge after-hours transfer config
        if update.after_hours_transfer_config:
            merged.after_hours_transfer_config = update.after_hours_transfer_config

        # Merge services (union)
        if update.services_offered:
            merged.services_offered = list(set(base.services_offered + update.services_offered))

        # Merge special instructions (append new ones)
        if update.special_instructions:
            for instr in update.special_instructions:
                if instr not in merged.special_instructions:
                    merged.special_instructions.append(instr)

        # Update data sources
        for src in update.data_sources:
            if src not in merged.data_sources:
                merged.data_sources.append(src)

        # Recompute unknowns
        from backend.services.transcript_parser import TranscriptParser
        parser = TranscriptParser()
        merged.questions_or_unknowns = parser.identify_questions_or_unknowns(merged)

        return merged

    def _merge_contacts(self, base_contacts: List[ContactInfo], update_contacts: List[ContactInfo]) -> List[ContactInfo]:
        """Merge contact lists, avoiding duplicates, preferring higher-confidence data."""
        merged = list(base_contacts)

        for uc in update_contacts:
            match = None
            for i, bc in enumerate(merged):
                # Match by email or phone
                if (uc.email and bc.email and uc.email.lower() == bc.email.lower()) or \
                   (uc.phone and bc.phone and self._normalize_phone(uc.phone) == self._normalize_phone(bc.phone)) or \
                   (uc.name and bc.name and uc.name.lower() == bc.name.lower()):
                    match = i
                    break

            if match is not None:
                # Merge: update fields if higher confidence
                mc = merged[match]
                if uc.name and (not mc.name or CONFIDENCE_PRIORITY.get(uc.confidence, 0) >= CONFIDENCE_PRIORITY.get(mc.confidence, 0)):
                    mc.name = uc.name
                if uc.email and (not mc.email or CONFIDENCE_PRIORITY.get(uc.confidence, 0) >= CONFIDENCE_PRIORITY.get(mc.confidence, 0)):
                    mc.email = uc.email
                if uc.phone and (not mc.phone or CONFIDENCE_PRIORITY.get(uc.confidence, 0) >= CONFIDENCE_PRIORITY.get(mc.confidence, 0)):
                    mc.phone = uc.phone
                if uc.role and not mc.role:
                    mc.role = uc.role
                # Promote confidence
                if CONFIDENCE_PRIORITY.get(uc.confidence, 0) > CONFIDENCE_PRIORITY.get(mc.confidence, 0):
                    mc.confidence = uc.confidence
                    mc.source = uc.source
            else:
                merged.append(uc)

        return merged

    def _merge_business_hours(self, base: Optional[BusinessHours], update: BusinessHours) -> BusinessHours:
        """Merge business hours, with update taking precedence."""
        if not base:
            return update

        import copy
        merged = copy.deepcopy(update)

        # Only fall back to base for fields update doesn't have
        if not merged.timezone and base.timezone:
            merged.timezone = base.timezone
        for day in ['monday', 'tuesday', 'wednesday', 'thursday', 'friday', 'saturday', 'sunday']:
            if not getattr(merged, day) and getattr(base, day):
                setattr(merged, day, getattr(base, day))

        # Promote confidence
        if CONFIDENCE_PRIORITY.get(update.confidence, 0) > CONFIDENCE_PRIORITY.get(base.confidence, 0):
            merged.confidence = update.confidence
            merged.source = update.source

        return merged

    def _merge_emergency_definitions(
        self, base: List[EmergencyDefinition], update: List[EmergencyDefinition]
    ) -> List[EmergencyDefinition]:
        """Merge emergency definitions. Onboarding definitions override demo ones."""
        if not base:
            return update
        if not update:
            return base

        # Onboarding definitions are authoritative
        merged = list(update)

        # Carry forward base keywords not in update
        update_keywords = set()
        for ed in update:
            update_keywords.update(kw.lower() for kw in ed.keywords)

        for bed in base:
            new_keywords = [kw for kw in bed.keywords if kw.lower() not in update_keywords]
            if new_keywords and merged:
                merged[0].keywords.extend(new_keywords)

        return merged

    def _merge_routing_rules(
        self, base: List[RoutingRule], update: List[RoutingRule]
    ) -> List[RoutingRule]:
        """Merge routing rules. Update rules override base rules for same conditions."""
        if not base:
            return update
        if not update:
            return base

        # Use update rules as primary
        merged = list(update)
        update_conditions = {r.condition.lower() for r in update}

        # Add base rules that don't conflict
        for br in base:
            if br.condition.lower() not in update_conditions:
                merged.append(br)

        return sorted(merged, key=lambda r: r.priority, reverse=True)

    def _merge_integrations(
        self, base: List[IntegrationConfig], update: List[IntegrationConfig]
    ) -> List[IntegrationConfig]:
        """Merge integration configs."""
        merged = {}
        for integ in base:
            merged[integ.platform.lower()] = integ
        for integ in update:
            key = integ.platform.lower()
            if key in merged:
                # Merge constraints
                existing = merged[key]
                for c in integ.constraints:
                    if c not in existing.constraints:
                        existing.constraints.append(c)
                existing.enabled = integ.enabled
                existing.create_jobs = integ.create_jobs
                if CONFIDENCE_PRIORITY.get(integ.confidence, 0) > CONFIDENCE_PRIORITY.get(existing.confidence, 0):
                    existing.confidence = integ.confidence
                    existing.source = integ.source
            else:
                merged[key] = integ
        return list(merged.values())

    def _merge_transfer_config(self, base: TransferConfig, update: TransferConfig) -> TransferConfig:
        """Merge transfer configurations."""
        import copy
        merged = copy.deepcopy(update)

        if not merged.transfer_number and base.transfer_number:
            merged.transfer_number = base.transfer_number
        if merged.timeout_seconds == 30 and base.timeout_seconds != 30:
            # 30 is default, keep base if it was explicitly set
            merged.timeout_seconds = base.timeout_seconds

        return merged

    def _normalize_phone(self, phone: str) -> str:
        """Normalize phone number for comparison."""
        import re
        return re.sub(r'[^\d]', '', phone)[-10:]

    def _record_conflict(self, field: str, source_a: str, value_a: Any,
                         source_b: str, value_b: Any, resolution: str, resolved_value: Any):
        """Record a detected conflict."""
        self.conflicts.append(ConflictRecord(
            field=field,
            source_a=source_a,
            value_a=value_a,
            source_b=source_b,
            value_b=value_b,
            resolution=resolution,
            resolved_value=resolved_value,
        ))

    def get_conflicts(self) -> List[Dict[str, Any]]:
        """Return all detected conflicts as dictionaries."""
        return [c.to_dict() for c in self.conflicts]
