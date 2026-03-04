"""
Account data models for Clara AI onboarding pipeline.
Represents the structured account information extracted from
demo calls, onboarding calls, and onboarding forms.
"""

from __future__ import annotations
from pydantic import BaseModel, Field
from typing import Optional, List, Dict, Any
from enum import Enum
from datetime import datetime
import uuid


class DataSource(str, Enum):
    DEMO_CALL = "demo_call"
    ONBOARDING_CALL = "onboarding_call"
    ONBOARDING_FORM = "onboarding_form"
    MANUAL_ENTRY = "manual_entry"


class ConfidenceLevel(str, Enum):
    CONFIRMED = "confirmed"          # Explicitly stated and confirmed
    INFERRED = "inferred"            # Reasonably inferred from context
    ASSUMED = "assumed"              # Default assumption, not confirmed
    UNKNOWN = "unknown"              # Not enough data


class BusinessType(str, Enum):
    FIRE_PROTECTION = "fire_protection"
    SPRINKLER_ALARM = "sprinkler_alarm"
    ELECTRICAL = "electrical"
    HVAC = "hvac"
    FACILITY_MAINTENANCE = "facility_maintenance"
    PRESSURE_WASHING = "pressure_washing"
    PLUMBING = "plumbing"
    GENERAL_CONTRACTOR = "general_contractor"
    OTHER = "other"


class ContactInfo(BaseModel):
    """Contact information for a person or business."""
    name: Optional[str] = None
    role: Optional[str] = None
    phone: Optional[str] = None
    email: Optional[str] = None
    is_primary: bool = False
    source: DataSource = DataSource.DEMO_CALL
    confidence: ConfidenceLevel = ConfidenceLevel.UNKNOWN


class BusinessHours(BaseModel):
    """Business hours configuration."""
    timezone: Optional[str] = None
    monday: Optional[str] = None
    tuesday: Optional[str] = None
    wednesday: Optional[str] = None
    thursday: Optional[str] = None
    friday: Optional[str] = None
    saturday: Optional[str] = None
    sunday: Optional[str] = None
    holidays: List[str] = Field(default_factory=list)
    source: DataSource = DataSource.DEMO_CALL
    confidence: ConfidenceLevel = ConfidenceLevel.UNKNOWN


class EmergencyDefinition(BaseModel):
    """Definition of what constitutes an emergency for this account."""
    description: str
    keywords: List[str] = Field(default_factory=list)
    examples: List[str] = Field(default_factory=list)
    source: DataSource = DataSource.DEMO_CALL
    confidence: ConfidenceLevel = ConfidenceLevel.UNKNOWN


class RoutingRule(BaseModel):
    """A single routing rule for call handling."""
    rule_id: str = Field(default_factory=lambda: str(uuid.uuid4())[:8])
    condition: str                    # When this rule applies
    action: str                       # What to do
    transfer_number: Optional[str] = None
    fallback_action: Optional[str] = None
    priority: int = 0                 # Higher = more important
    applies_during: str = "all"       # "business_hours", "after_hours", "all"
    source: DataSource = DataSource.DEMO_CALL
    confidence: ConfidenceLevel = ConfidenceLevel.UNKNOWN


class IntegrationConfig(BaseModel):
    """Configuration for third-party integrations."""
    platform: str                     # e.g., "ServiceTrade", "ServiceTitan"
    enabled: bool = False
    create_jobs: bool = True
    constraints: List[str] = Field(default_factory=list)
    api_details: Dict[str, Any] = Field(default_factory=dict)
    source: DataSource = DataSource.DEMO_CALL
    confidence: ConfidenceLevel = ConfidenceLevel.UNKNOWN


class TransferConfig(BaseModel):
    """Call transfer configuration."""
    transfer_number: Optional[str] = None
    timeout_seconds: int = 30
    max_retries: int = 2
    fallback_action: str = "collect_message"
    fallback_message: Optional[str] = None
    source: DataSource = DataSource.DEMO_CALL
    confidence: ConfidenceLevel = ConfidenceLevel.UNKNOWN


class AccountData(BaseModel):
    """
    Complete account data structure.
    This is the central data model that accumulates information
    from demo calls, onboarding calls, and forms.
    """
    # Identity
    account_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    company_name: Optional[str] = None
    business_type: BusinessType = BusinessType.OTHER
    industry_description: Optional[str] = None

    # Contacts
    contacts: List[ContactInfo] = Field(default_factory=list)

    # Operational Config
    business_hours: Optional[BusinessHours] = None
    emergency_definitions: List[EmergencyDefinition] = Field(default_factory=list)
    routing_rules: List[RoutingRule] = Field(default_factory=list)

    # Integration
    integrations: List[IntegrationConfig] = Field(default_factory=list)

    # Transfer Config
    transfer_config: Optional[TransferConfig] = None
    after_hours_transfer_config: Optional[TransferConfig] = None

    # Call Handling Preferences
    greeting_style: Optional[str] = None
    company_greeting_name: Optional[str] = None
    special_instructions: List[str] = Field(default_factory=list)
    services_offered: List[str] = Field(default_factory=list)

    # Questions and unknowns
    questions_or_unknowns: List[str] = Field(default_factory=list)
    assumptions_made: List[str] = Field(default_factory=list)

    # Metadata
    created_at: datetime = Field(default_factory=datetime.utcnow)
    updated_at: datetime = Field(default_factory=datetime.utcnow)
    data_sources: List[DataSource] = Field(default_factory=list)

    class Config:
        json_encoders = {
            datetime: lambda v: v.isoformat()
        }
