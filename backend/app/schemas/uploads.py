"""Request and response shapes for the upload workflow (file check, saved mapping, upload history)."""
from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, ConfigDict, Field


class MappingIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    column_map: Dict[str, str] = Field(default_factory=dict, description="our field -> your column, e.g. {\"user_id\": \"Employee\"}")
    event_type_map: Dict[str, str] = Field(default_factory=dict, description="your action word -> our event type, e.g. {\"LOGIN\": \"logon\"}")
    outcome_map: Dict[str, str] = Field(default_factory=dict, description="your result word -> success or failure")
    timezone: Optional[str] = Field(default=None, description="zone for times without an offset; empty = the organisation's")
    date_format: Optional[str] = Field(default=None, description="only for times that are not ISO 8601, e.g. %d/%m/%Y %H:%M")


class MappingOut(MappingIn):
    saved: bool
    updated_at: Optional[datetime] = None


class UploadOut(BaseModel):
    id: int
    source: str
    kind: str
    filename: str
    bytes: int
    status: str
    rows_read: int
    accepted: int
    duplicates: int
    rejected: int
    note: Optional[str] = None
    summary: Dict[str, Any] = {}
    scoring_status: str
    score_run_id: Optional[int] = None
    stored_rejections: int = 0
    same_file_as: Optional[int] = Field(default=None, description="id of an earlier upload with exactly the same content")
    created_at: datetime
    started_at: Optional[datetime] = None
    finished_at: Optional[datetime] = None


class UploadListOut(BaseModel):
    total: int
    items: List[UploadOut]


class EventTypeRow(BaseModel):
    word: str
    rows: int
    maps_to: Optional[str] = None
    known: bool
    suggestion: Optional[str] = None


class PreviewOut(BaseModel):
    ready: bool = Field(description="true when the file can be uploaded as it is (nothing is saved by the file check)")
    problems: List[str] = []
    warnings: List[str] = []
    columns: List[str] = []
    ignored_columns: List[str] = []
    suggested_column_map: Dict[str, str] = {}
    mapping_used: MappingIn
    mapping_source: Dict[str, str] = {}
    event_types: List[EventTypeRow] = []
    more_event_types: int = 0
    sample: List[Dict[str, Any]] = []
    rows_checked: int = 0
    rows_total_known: bool = Field(default=True, description="false when only the first rows were checked")
    would_accept: int = 0
    would_skip_as_repeats: int = 0
    would_reject: int = 0
    reject_reasons: Dict[str, int] = {}
    users: int = 0
    first_event: Optional[datetime] = None
    last_event: Optional[datetime] = None
    same_file_as: Optional[int] = None
