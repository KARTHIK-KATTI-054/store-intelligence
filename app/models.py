import datetime
from typing import Optional, Dict, Any, List
from pydantic import BaseModel, Field

# Event Ingestion Schemas
class EventMetadata(BaseModel):
    queue_depth: Optional[int] = None
    sku_zone: Optional[str] = None
    session_seq: Optional[int] = None

class Event(BaseModel):
    event_id: str = Field(..., description="UUIDv4 event identifier")
    store_id: str = Field(..., description="Store unique identifier")
    camera_id: str = Field(..., description="Camera unique identifier")
    visitor_id: str = Field(..., description="Unique token per visitor session")
    event_type: str = Field(..., description="ENTRY, EXIT, ZONE_ENTER, ZONE_EXIT, ZONE_DWELL, BILLING_QUEUE_JOIN, BILLING_QUEUE_ABANDON, REENTRY")
    timestamp: str = Field(..., description="ISO-8601 UTC timestamp")
    zone_id: Optional[str] = Field(None, description="Null for ENTRY/EXIT events")
    dwell_ms: int = Field(0, description="Dwell duration in milliseconds")
    is_staff: bool = Field(False, description="True if visitor is store staff")
    confidence: float = Field(..., description="Detection confidence rating")
    metadata: Optional[EventMetadata] = None

class IngestBatch(BaseModel):
    events: List[Event]

# Ingestion Response Schemas
class IngestErrorDetail(BaseModel):
    event_id: Optional[str] = None
    error: str

class IngestResponse(BaseModel):
    status: str
    inserted: int
    failed: int
    errors: List[IngestErrorDetail]

# Store Analytics Response Schemas
class ZoneDwell(BaseModel):
    zone_id: str
    avg_dwell_ms: float

class StoreMetricsResponse(BaseModel):
    store_id: str
    date: str
    unique_visitors: int
    conversion_rate: float
    avg_dwell_per_zone: List[ZoneDwell]
    current_queue_depth: int
    abandonment_rate: float

# Funnel Stage Schema
class FunnelStage(BaseModel):
    stage_name: str
    count: int
    drop_off_pct: float

class FunnelResponse(BaseModel):
    store_id: str
    funnel: List[FunnelStage]

# Heatmap Schema
class ZoneHeatmap(BaseModel):
    zone_id: str
    visit_frequency: int
    avg_dwell_ms: float
    normalized_score: float

class HeatmapResponse(BaseModel):
    store_id: str
    heatmap: List[ZoneHeatmap]
    data_confidence: bool

# Anomaly Schema
class Anomaly(BaseModel):
    anomaly_id: str
    store_id: str
    anomaly_type: str  # BILLING_QUEUE_SPIKE, CONVERSION_DROP, DEAD_ZONE
    severity: str      # INFO, WARN, CRITICAL
    timestamp: str
    details: str
    suggested_action: str

class AnomaliesResponse(BaseModel):
    store_id: str
    anomalies: List[Anomaly]

# Health Schema
class StoreLag(BaseModel):
    store_id: str
    last_event_timestamp: Optional[str]
    lag_seconds: float
    is_stale: bool

class HealthResponse(BaseModel):
    status: str
    db_connected: bool
    last_event_timestamp: Optional[str]
    feeds: List[StoreLag]
