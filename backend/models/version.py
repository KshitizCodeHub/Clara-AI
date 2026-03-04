"""
Version management models for Clara AI agent configurations.
Handles version history, change logs, and diffing.
"""

from __future__ import annotations
from pydantic import BaseModel, Field
from typing import Optional, List, Dict, Any
from datetime import datetime
import uuid


class FieldChange(BaseModel):
    """Represents a single field change between versions."""
    field_path: str           # Dot-notation path, e.g., "business_hours.timezone"
    old_value: Any = None
    new_value: Any = None
    change_type: str          # "added", "modified", "removed", "unchanged"
    source: str               # "demo_call", "onboarding_call", "onboarding_form"
    reason: Optional[str] = None


class VersionRecord(BaseModel):
    """A single version record in the version history."""
    version_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    account_id: str
    version_label: str        # "v1", "v2", etc.
    version_number: int
    source: str               # What triggered this version
    description: str          # Human-readable description
    
    # Snapshot of the config at this version
    config_snapshot: Dict[str, Any] = Field(default_factory=dict)
    
    # Changes from previous version
    changes: List[FieldChange] = Field(default_factory=list)
    
    # Conflicts detected during merge
    conflicts_detected: List[Dict[str, Any]] = Field(default_factory=list)
    conflicts_resolved: List[Dict[str, Any]] = Field(default_factory=list)
    
    # Metadata
    created_at: datetime = Field(default_factory=datetime.utcnow)
    created_by: str = "system"

    class Config:
        json_encoders = {
            datetime: lambda v: v.isoformat()
        }


class VersionHistory(BaseModel):
    """Complete version history for an account."""
    account_id: str
    current_version: int = 1
    versions: List[VersionRecord] = Field(default_factory=list)
    
    def get_latest(self) -> Optional[VersionRecord]:
        if not self.versions:
            return None
        return max(self.versions, key=lambda v: v.version_number)
    
    def get_version(self, version_number: int) -> Optional[VersionRecord]:
        for v in self.versions:
            if v.version_number == version_number:
                return v
        return None

    class Config:
        json_encoders = {
            datetime: lambda v: v.isoformat()
        }
