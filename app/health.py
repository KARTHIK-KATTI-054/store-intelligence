from datetime import datetime
import sqlite3
from typing import List
from app.ingestion import get_db_connection
from app.models import HealthResponse, StoreLag

def get_system_health() -> HealthResponse:
    db_connected = False
    last_event_timestamp = None
    feeds: List[StoreLag] = []
    
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        
        # Test connection
        cursor.execute("SELECT 1")
        db_connected = True
        
        # Get overall last event timestamp
        cursor.execute("SELECT timestamp FROM events ORDER BY timestamp DESC LIMIT 1")
        row = cursor.fetchone()
        if row:
            last_event_timestamp = row['timestamp']
            
        # Get list of unique stores in system
        cursor.execute("SELECT DISTINCT store_id FROM events")
        stores = [r['store_id'] for r in cursor.fetchall()]
        
        # Fallback to defaults from store_layout if table is empty
        if not stores:
            stores = ["STORE_BLR_002", "STORE_MUM_001"]
            
        # For each store, check lag
        current_time = datetime.utcnow()
        for store_id in stores:
            cursor.execute("""
            SELECT timestamp FROM events 
            WHERE store_id = ? 
            ORDER BY timestamp DESC LIMIT 1
            """, (store_id,))
            
            store_row = cursor.fetchone()
            if store_row:
                s_timestamp = store_row['timestamp']
                try:
                    s_time = datetime.strptime(s_timestamp.replace('Z', ''), "%Y-%m-%dT%H:%M:%S")
                    lag_seconds = (current_time - s_time).total_seconds()
                    # Make sure lag is not negative due to future synthetic times
                    lag_seconds = max(0.0, lag_seconds)
                except Exception:
                    lag_seconds = 0.0
                    
                is_stale = lag_seconds > 600.0  # Stale if lag > 10 minutes
                
                feeds.append(StoreLag(
                    store_id=store_id,
                    last_event_timestamp=s_timestamp,
                    lag_seconds=round(lag_seconds, 2),
                    is_stale=is_stale
                ))
            else:
                feeds.append(StoreLag(
                    store_id=store_id,
                    last_event_timestamp=None,
                    lag_seconds=99999.0,
                    is_stale=True
                ))
                
        conn.close()
    except Exception as e:
        print(f"Health check failed: {e}")
        db_connected = False
        
    status = "healthy"
    # If any feed is stale, report as warning. If DB disconnected, report unhealthy.
    if not db_connected:
        status = "unhealthy"
    elif any(f.is_stale for f in feeds):
        status = "warning"
        
    return HealthResponse(
        status=status,
        db_connected=db_connected,
        last_event_timestamp=last_event_timestamp,
        feeds=feeds
    )
