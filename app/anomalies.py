import uuid
from datetime import datetime, timedelta
import sqlite3
from typing import List
from app.ingestion import get_db_connection
from app.models import AnomaliesResponse, Anomaly
from app.metrics import get_store_metrics

def check_store_anomalies(store_id: str, date_str: str = None) -> AnomaliesResponse:
    if not date_str:
        date_str = datetime.utcnow().strftime("%Y-%m-%d")
        
    conn = get_db_connection()
    cursor = conn.cursor()
    
    anomalies: List[Anomaly] = []
    current_time_str = datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%SZ")
    
    # 1. BILLING_QUEUE_SPIKE
    # Triggered if queue_depth > 5 (WARN) or > 8 (CRITICAL)
    # Check the most recent queue depth
    cursor.execute("""
    SELECT queue_depth, timestamp FROM events 
    WHERE store_id = ? 
      AND zone_id = 'BILLING' 
      AND queue_depth IS NOT NULL
      AND date(timestamp) = date(?)
    ORDER BY timestamp DESC LIMIT 1
    """, (store_id, date_str))
    
    q_row = cursor.fetchone()
    if q_row:
        q_depth = q_row['queue_depth']
        if q_depth > 8:
            anomalies.append(Anomaly(
                anomaly_id=str(uuid.uuid4()),
                store_id=store_id,
                anomaly_type="BILLING_QUEUE_SPIKE",
                severity="CRITICAL",
                timestamp=current_time_str,
                details=f"Billing queue depth has spiked to {q_depth} customers. Standard counter capacity exceeded.",
                suggested_action="Deploy support cashier. Open backup register 3 immediately."
            ))
        elif q_depth > 5:
            anomalies.append(Anomaly(
                anomaly_id=str(uuid.uuid4()),
                store_id=store_id,
                anomaly_type="BILLING_QUEUE_SPIKE",
                severity="WARN",
                timestamp=current_time_str,
                details=f"Billing queue depth is high ({q_depth} customers). Waiting time increasing.",
                suggested_action="Alert store floor manager to assist billing area."
            ))
            
    # 2. CONVERSION_DROP
    # Triggered if today's conversion rate drops significantly compared to 7-day average.
    # First, let's calculate today's metrics
    today_metrics = get_store_metrics(store_id, date_str)
    today_rate = today_metrics.conversion_rate
    
    # Calculate 7-day historic average (excluding today)
    historic_rates = []
    for i in range(1, 8):
        prev_date = (datetime.strptime(date_str, "%Y-%m-%d") - timedelta(days=i)).strftime("%Y-%m-%d")
        # Check if there are events for this date
        cursor.execute("SELECT COUNT(*) FROM events WHERE store_id = ? AND date(timestamp) = date(?)", (store_id, prev_date))
        if cursor.fetchone()[0] > 0:
            m = get_store_metrics(store_id, prev_date)
            historic_rates.append(m.conversion_rate)
            
    if len(historic_rates) >= 3:
        avg_historic = sum(historic_rates) / len(historic_rates)
        drop_pct = (avg_historic - today_rate) / avg_historic if avg_historic > 0 else 0.0
        
        if drop_pct >= 0.30:  # 30% drop or more compared to average
            anomalies.append(Anomaly(
                anomaly_id=str(uuid.uuid4()),
                store_id=store_id,
                anomaly_type="CONVERSION_DROP",
                severity="CRITICAL",
                timestamp=current_time_str,
                details=f"Conversion rate ({round(today_rate * 100, 1)}%) has dropped by {round(drop_pct * 100, 1)}% below the 7-day historical average of {round(avg_historic * 100, 1)}%.",
                suggested_action="Review pricing promotions, check for system checkout anomalies or lack of staff assistance on the floor."
            ))
        elif drop_pct >= 0.15:  # 15% drop or more
            anomalies.append(Anomaly(
                anomaly_id=str(uuid.uuid4()),
                store_id=store_id,
                anomaly_type="CONVERSION_DROP",
                severity="WARN",
                timestamp=current_time_str,
                details=f"Conversion rate ({round(today_rate * 100, 1)}%) is trending {round(drop_pct * 100, 1)}% lower than historic levels.",
                suggested_action="Floor team should actively prompt customers near the billing counter."
            ))
    else:
        # Fallback when there is insufficient historical data
        # Flag warning if conversion rate is extremely low (< 5%) and there are at least 15 unique visitors
        if today_rate < 0.05 and today_metrics.unique_visitors >= 15:
            anomalies.append(Anomaly(
                anomaly_id=str(uuid.uuid4()),
                store_id=store_id,
                anomaly_type="CONVERSION_DROP",
                severity="WARN",
                timestamp=current_time_str,
                details=f"Low baseline conversion rate alert: Only {round(today_rate * 100, 1)}% conversion with {today_metrics.unique_visitors} unique visitors today.",
                suggested_action="Inspect billing hardware, check connection with credit card processor, or inspect cash register."
            ))

    # 3. DEAD_ZONE
    # Dead zone: zone with 0 visits in the last 30 minutes during open hours.
    # We query the latest timestamp in the database to represent "current simulation time"
    cursor.execute("SELECT timestamp FROM events WHERE store_id = ? ORDER BY timestamp DESC LIMIT 1", (store_id,))
    latest_row = cursor.fetchone()
    if latest_row:
        latest_time = datetime.strptime(latest_row['timestamp'].replace('Z', ''), "%Y-%m-%dT%H:%M:%S")
        window_start = (latest_time - timedelta(minutes=30)).strftime("%Y-%m-%dT%H:%M:%SZ")
        
        # Get all active zones (excluding BILLING) from store layouts or existing events in the database
        cursor.execute("""
        SELECT DISTINCT zone_id FROM events 
        WHERE store_id = ? 
          AND zone_id IS NOT NULL 
          AND zone_id != '' 
          AND zone_id != 'BILLING'
        """, (store_id,))
        
        zones = [row['zone_id'] for row in cursor.fetchall()]
        
        for zone in zones:
            # Check how many visits in the last 30 minutes of database activity
            cursor.execute("""
            SELECT COUNT(*) FROM events 
            WHERE store_id = ? 
              AND zone_id = ? 
              AND timestamp >= ? 
              AND event_type = 'ZONE_ENTER'
            """, (store_id, zone, window_start))
            
            visits = cursor.fetchone()[0] or 0
            if visits == 0:
                anomalies.append(Anomaly(
                    anomaly_id=str(uuid.uuid4()),
                    store_id=store_id,
                    anomaly_type="DEAD_ZONE",
                    severity="INFO",
                    timestamp=current_time_str,
                    details=f"Product zone '{zone}' has recorded 0 customer entries in the last 30 minutes.",
                    suggested_action=f"Check if zone '{zone}' displays require restocking or if store pathing is blocked."
                ))
                
    conn.close()
    
    return AnomaliesResponse(
        store_id=store_id,
        anomalies=anomalies
    )
