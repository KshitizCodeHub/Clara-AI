"""
Agent configuration models for Clara AI.
These represent the deployable Retell voice agent configuration.
"""

from __future__ import annotations
from pydantic import BaseModel, Field
from typing import Optional, List, Dict, Any
from datetime import datetime
import uuid


class CallFlowStep(BaseModel):
    """A single step in the call flow."""
    step_id: str = Field(default_factory=lambda: str(uuid.uuid4())[:8])
    order: int
    action: str              # e.g., "greet", "ask_purpose", "collect_info", "transfer", "close"
    description: str
    script: Optional[str] = None
    conditions: List[str] = Field(default_factory=list)
    next_steps: Dict[str, str] = Field(default_factory=dict)  # outcome -> next step_id


class CallFlow(BaseModel):
    """Complete call flow for a scenario."""
    flow_id: str = Field(default_factory=lambda: str(uuid.uuid4())[:8])
    name: str                # e.g., "business_hours_flow", "after_hours_flow"
    description: str
    steps: List[CallFlowStep] = Field(default_factory=list)


class AgentConfig(BaseModel):
    """
    Complete agent configuration for a Clara voice agent.
    This is the deployable specification.
    """
    # Identity
    config_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    account_id: str
    version: str = "v1"
    version_number: int = 1

    # Agent Identity
    agent_name: str = "Clara"
    company_name: Optional[str] = None
    industry: Optional[str] = None

    # Call Flows
    business_hours_flow: Optional[CallFlow] = None
    after_hours_flow: Optional[CallFlow] = None

    # Generated Prompt
    system_prompt: str = ""

    # Operational Parameters
    business_hours_summary: Optional[str] = None
    timezone: Optional[str] = None
    emergency_keywords: List[str] = Field(default_factory=list)
    transfer_numbers: Dict[str, str] = Field(default_factory=dict)  # purpose -> number
    transfer_timeout: int = 30
    max_transfer_retries: int = 2

    # Integration Flags
    integrations_enabled: Dict[str, bool] = Field(default_factory=dict)
    integration_constraints: List[str] = Field(default_factory=list)

    # Special Instructions
    special_instructions: List[str] = Field(default_factory=list)

    # Data Quality
    questions_or_unknowns: List[str] = Field(default_factory=list)
    assumptions_made: List[str] = Field(default_factory=list)
    missing_fields: List[str] = Field(default_factory=list)

    # Metadata
    source_version: str = "demo"  # "demo", "onboarding", "form"
    created_at: datetime = Field(default_factory=datetime.utcnow)
    change_log: List[Dict[str, Any]] = Field(default_factory=list)

    class Config:
        json_encoders = {
            datetime: lambda v: v.isoformat()
        }
