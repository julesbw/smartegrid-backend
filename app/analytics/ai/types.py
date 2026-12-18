"""Internal AI integration structures.

The public Phase 1 AI result dataclasses remain unchanged.  These structures
retain evidence and stable identities that the current public contracts cannot
yet expose.
"""

from dataclasses import dataclass
from datetime import datetime
from enum import Enum

import pandas as pd

from app.contracts.analytics import AIAnalysisResult, AnalysisAlert


class AIAnalysisMode(str, Enum):
    """Whether results are retrospective batch output or causal live output."""

    RETROSPECTIVE_BATCH = "retrospective_batch"
    LIVE_CAUSAL = "live_causal"


@dataclass(frozen=True)
class AIInputBatch:
    """Hourly AI input and its source coverage evidence for one meter."""

    meter_id: str
    frame: object
    start: datetime
    end: datetime
    source_interval_seconds: int
    analysis_interval_seconds: int
    source_reading_count: int
    complete_window_count: int
    incomplete_window_count: int
    insufficient_history: bool


@dataclass(frozen=True)
class AIAlertRecord:
    """Stable internal alert identity before public contract projection."""

    alert_id: str
    meter_id: str
    alert_type: str
    severity: str
    timestamp: datetime
    message: str
    action: str | None = None

    def to_contract(self) -> AnalysisAlert:
        return AnalysisAlert(
            alert_type=f"ai_{self.alert_type}",
            severity=self.severity,
            timestamp=self.timestamp,
            message=self.message,
            action=self.action,
        )


@dataclass(frozen=True)
class AIExecution:
    """Internal result envelope retaining evidence and stable result identity."""

    result_id: str
    meter_id: str
    mode: AIAnalysisMode
    source_interval_seconds: int
    analysis_interval_seconds: int
    source_reading_count: int
    complete_window_count: int
    incomplete_window_count: int
    insufficient_history: bool
    alert_ids: tuple[str, ...]
    result: AIAnalysisResult


@dataclass(frozen=True)
class AIEngineOutput:
    """Unmapped output from the selectively ported rules engine."""

    results: pd.DataFrame
    hourly_profile: pd.DataFrame
    daily_trends: pd.DataFrame
    load_shifting: dict | None
    recommendations: tuple[dict, ...]
    alerts: tuple[AIAlertRecord, ...]
