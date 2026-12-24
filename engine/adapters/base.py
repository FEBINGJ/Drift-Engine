"""Every data source is wrapped in an adapter that produces the common event format."""
from __future__ import annotations

from abc import ABC, abstractmethod

import pandas as pd


class BaseAdapter(ABC):
    """Turns one source (CERT files, a college export, a CSV) into events and user records."""

    def __init__(self, org_id: str):
        self.org_id = org_id

    @abstractmethod
    def load_events(self) -> pd.DataFrame:
        """Return events in the common format (see engine.schema.validate_frame)."""

    @abstractmethod
    def load_users(self) -> pd.DataFrame:
        """Return user records (org_id, user_id, role, department, group)."""
