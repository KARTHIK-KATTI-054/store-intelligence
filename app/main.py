import time
import uuid
import logging
from datetime import datetime
from typing import Optional
from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.responses import JSONResponse
from pydantic import ValidationError

from app.models import IngestBatch, IngestResponse, StoreMetricsResponse, FunnelResponse, HeatmapResponse, AnomaliesResponse, HealthResponse, ZoneHeatmap
from app.ingestion import init_db, ingest_events_batch, get_db_connection
from app.metrics import get_store_metrics
from app.funnel import get_store_funnel
from app.anomalies import check_store_anomalies
from app.health import get_system_health

# Initialize structured logging
logging.basicConfig(level=logging.INFO, format="%(message)s")
logger = logging.getLogger("store_intelligence_api")

app = FastAPI(
    title="Store Intelligence REST API",
    description="REST API for real-time offline retail metrics and camera-based customer intelligence.",
    version="1.0.0"
)

# Startup DB Initialization
@app.on_event("startup")
def startup_event():
    init_db()
    logger.info("Database initialized successfully.")

# Custom Middleware for Structured Request/Response Logging
@app.middleware("http")
async def log_requests(request: Request, call_next):
    trace_id = request.headers.get("X-Trace-ID", str(uuid.uuid4()))
    start_time = time.time()
    
    # Exclude health endpoints from logs to avoid noise
    path = request.url.path
    is_health = path == "/health"
    
    # Run request
    try:
        response = await call_next(request)
        status_code = response.status_code
    except Exception as e:
        # DB connection failure / other critical errors -> Return 503 structured body
        status_code = 503
        response = JSONResponse(
            status_code=503,
            content={
                "error": "Service Unavailable",
                "details": "Database connection lost or internal system error.",
                "message": str(e)
            }
        )
        
    duration = (time.time() - start_time) * 1000
    
    # Structured logging format: trace_id, store_id, endpoint, latency_ms, event_count, status_code
    # Pull store_id if present in path or query
    store_id = "N/A"
    path_parts = path.split("/")
    if "stores" in path_parts:
        try:
            store_id = path_parts[path_parts.index("stores") + 1]
        except IndexError:
            pass
            
    # Estimate event count for ingest endpoint
    event_count = 0
    if path == "/events/ingest" and request.method == "POST":
        # We don't read body to avoid duplicating streaming reader, but log it if passed in headers
        event_count = int(request.headers.get("X-Event-Count", 0))

    if not is_health:
        logger.info(
            f"trace_id={trace_id} | store_id={store_id} | endpoint={path} | "
            f"latency_ms={round(duration, 2)} | event_count={event_count} | status_code={status_code}"
        )
        
    # Append trace ID to response header
    response.headers["X-Trace-ID"] = trace_id
    return response

# Core Endpoints

@app.post("/events/ingest", response_model=IngestResponse)
async def post_events(payload: IngestBatch):
    try:
        res = ingest_events_batch(payload.events)
        return res
    except Exception as e:
        raise HTTPException(status_code=503, detail=f"Database unavailable: {str(e)}")

@app.get("/stores/{id}/metrics", response_model=StoreMetricsResponse)
async def get_metrics(id: str, date: Optional[str] = None):
    try:
        return get_store_metrics(id, date)
    except Exception as e:
        raise HTTPException(status_code=503, detail=f"Database query failed: {str(e)}")

@app.get("/stores/{id}/funnel", response_model=FunnelResponse)
async def get_funnel(id: str, date: Optional[str] = None):
    try:
        return get_store_funnel(id, date)
    except Exception as e:
        raise HTTPException(status_code=503, detail=f"Database query failed: {str(e)}")

@app.get("/stores/{id}/heatmap", response_model=HeatmapResponse)
async def get_heatmap(id: str, date: Optional[str] = None):
    if not date:
        date = datetime.utcnow().strftime("%Y-%m-%d")
        
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        
        # Count total sessions for today to determine confidence threshold
        cursor.execute("""
        SELECT COUNT(DISTINCT visitor_id) FROM events 
        WHERE store_id = ? 
          AND is_staff = 0 
          AND date(timestamp) = date(?)
        """, (id, date))
        
        total_sessions = cursor.fetchone()[0] or 0
        data_confidence = total_sessions >= 20
        
        # Fetch zone visits and dwells
        cursor.execute("""
        SELECT zone_id, COUNT(DISTINCT visitor_id) as visit_freq, AVG(dwell_ms) as avg_dwell FROM events
        WHERE store_id = ? 
          AND zone_id IS NOT NULL 
          AND zone_id != ''
          AND zone_id != 'BILLING'
          AND is_staff = 0
          AND date(timestamp) = date(?)
        GROUP BY zone_id
        """, (id, date))
        
        rows = cursor.fetchall()
        
        zone_heatmaps = []
        if rows:
            raw_scores = []
            for row in rows:
                freq = row['visit_freq'] or 0
                dwell = row['avg_dwell'] or 0.0
                score = freq * dwell
                raw_scores.append((row['zone_id'], freq, dwell, score))
                
            max_score = max(x[3] for x in raw_scores) if raw_scores else 1.0
            min_score = min(x[3] for x in raw_scores) if raw_scores else 0.0
            score_range = max_score - min_score
            
            for zone_id, freq, dwell, score in raw_scores:
                # Normalize between 0 and 100
                normalized = (score - min_score) / score_range * 100.0 if score_range > 0 else 100.0
                zone_heatmaps.append(ZoneHeatmap(
                    zone_id=zone_id,
                    visit_frequency=freq,
                    avg_dwell_ms=float(dwell),
                    normalized_score=round(normalized, 2)
                ))
                
        conn.close()
        return HeatmapResponse(
            store_id=id,
            heatmap=zone_heatmaps,
            data_confidence=data_confidence
        )
    except Exception as e:
        raise HTTPException(status_code=503, detail=f"Database query failed: {str(e)}")

@app.get("/stores/{id}/anomalies", response_model=AnomaliesResponse)
async def get_anomalies(id: str, date: Optional[str] = None):
    try:
        return check_store_anomalies(id, date)
    except Exception as e:
        raise HTTPException(status_code=503, detail=f"Database query failed: {str(e)}")

@app.get("/health", response_model=HealthResponse)
async def get_health():
    res = get_system_health()
    if res.status == "unhealthy":
        raise HTTPException(status_code=503, detail="Service is unhealthy.")
    return res
