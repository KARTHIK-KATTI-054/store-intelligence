from datetime import datetime, timedelta
import sqlite3
from typing import List, Dict, Any
from app.ingestion import get_db_connection
from app.models import StoreMetricsResponse, ZoneDwell

def get_store_metrics(store_id: str, date_str: str = None) -> StoreMetricsResponse:
    if not date_str:
        # Default to today's date based on available data
        date_str = datetime.utcnow().strftime("%Y-%m-%d")
        
    conn = get_db_connection()
    cursor = conn.cursor()
    
    # 1. Total Unique Visitors (excluding staff) in the selected store today
    cursor.execute("""
    SELECT COUNT(DISTINCT visitor_id) FROM events 
    WHERE store_id = ? 
      AND is_staff = 0 
      AND date(timestamp) = date(?)
    """, (store_id, date_str))
    
    unique_visitors = cursor.fetchone()[0] or 0
    
    # If no visitors, conversion is 0
    if unique_visitors == 0:
        conn.close()
        return StoreMetricsResponse(
            store_id=store_id,
            date=date_str,
            unique_visitors=0,
            conversion_rate=0.0,
            avg_dwell_per_zone=[],
            current_queue_depth=0,
            abandonment_rate=0.0
        )
        
    # 2. POS Transaction Correlation & Conversion Rate
    # Standard Rule: A visitor who was in the billing zone in the 5-minute window before a transaction timestamp counts as converted.
    # Get all transactions for this store today
    cursor.execute("""
    SELECT transaction_id, timestamp FROM pos_transactions 
    WHERE store_id = ? 
      AND date(timestamp) = date(?)
    """, (store_id, date_str))
    transactions = cursor.fetchall()
    
    converted_visitors = set()
    for tx in transactions:
        tx_time = datetime.strptime(tx['timestamp'].replace('Z', ''), "%Y-%m-%dT%H:%M:%S")
        # 5 minutes before transaction
        window_start = (tx_time - timedelta(minutes=5)).strftime("%Y-%m-%dT%H:%M:%SZ")
        window_end = tx['timestamp']
        
        # Find non-staff visitors in the billing zone in this window
        cursor.execute("""
        SELECT DISTINCT visitor_id FROM events 
        WHERE store_id = ? 
          AND is_staff = 0 
          AND zone_id = 'BILLING' 
          AND timestamp >= ? 
          AND timestamp <= ?
        """, (store_id, window_start, window_end))
        
        for row in cursor.fetchall():
            converted_visitors.add(row['visitor_id'])
            
    num_converted = len(converted_visitors)
    conversion_rate = float(num_converted) / unique_visitors
    
    # 3. Average Dwell per Zone
    cursor.execute("""
    SELECT zone_id, AVG(dwell_ms) as avg_dwell FROM events 
    WHERE store_id = ? 
      AND zone_id IS NOT NULL 
      AND zone_id != ''
      AND date(timestamp) = date(?)
    GROUP BY zone_id
    """, (store_id, date_str))
    
    dwell_records = cursor.fetchall()
    avg_dwell_per_zone = [
        ZoneDwell(zone_id=row['zone_id'], avg_dwell_ms=float(row['avg_dwell'] or 0))
        for row in dwell_records
    ]
    
    # 4. Current Queue Depth
    # Find the last queue_depth reported in metadata for the BILLING zone
    cursor.execute("""
    SELECT queue_depth FROM events 
    WHERE store_id = ? 
      AND zone_id = 'BILLING' 
      AND queue_depth IS NOT NULL
      AND date(timestamp) = date(?)
    ORDER BY timestamp DESC LIMIT 1
    """, (store_id, date_str))
    
    q_row = cursor.fetchone()
    current_queue_depth = q_row['queue_depth'] if q_row else 0
    
    # 5. Abandonment Rate
    # Heuristic: Visitors who entered/joined the BILLING queue but left the billing queue
    # and did NOT trigger any transaction in the subsequent 10 minutes.
    cursor.execute("""
    SELECT DISTINCT visitor_id, timestamp FROM events 
    WHERE store_id = ? 
      AND zone_id = 'BILLING' 
      AND event_type IN ('ZONE_ENTER', 'BILLING_QUEUE_JOIN')
      AND is_staff = 0
      AND date(timestamp) = date(?)
    """, (store_id, date_str))
    
    queue_entries = cursor.fetchall()
    total_queue_entrants = len(queue_entries)
    abandonments = 0
    
    for entry in queue_entries:
        v_id = entry['visitor_id']
        entry_time = datetime.strptime(entry['timestamp'].replace('Z', ''), "%Y-%m-%dT%H:%M:%S")
        window_end = (entry_time + timedelta(minutes=10)).strftime("%Y-%m-%dT%H:%M:%SZ")
        
        # Check if this visitor had a transaction in the subsequent 10-minute window
        # POS has no visitor_id, so we correlate by checking if there's any transaction in the store 
        # in the [entry_time, entry_time + 10 mins] window that was correlated to this visitor.
        # i.e. visitor was in billing zone in [tx_time - 5 mins, tx_time]
        # which is mathematically equivalent to checking if there is a transaction at tx_time where
        # tx_time is in [entry_time, entry_time + 5 mins] (since window is 5 minutes).
        tx_window_end = (entry_time + timedelta(minutes=5)).strftime("%Y-%m-%dT%H:%M:%SZ")
        cursor.execute("""
        SELECT COUNT(*) FROM pos_transactions 
        WHERE store_id = ? 
          AND timestamp >= ? 
          AND timestamp <= ?
        """, (store_id, entry['timestamp'], tx_window_end))
        
        tx_count = cursor.fetchone()[0] or 0
        if tx_count == 0:
            # Also check BILLING_QUEUE_ABANDON events
            cursor.execute("""
            SELECT COUNT(*) FROM events 
            WHERE store_id = ? 
              AND visitor_id = ? 
              AND event_type = 'BILLING_QUEUE_ABANDON'
              AND timestamp >= ? 
              AND timestamp <= ?
            """, (store_id, v_id, entry['timestamp'], window_end))
            
            abandon_events = cursor.fetchone()[0] or 0
            if abandon_events > 0 or tx_count == 0:
                abandonments += 1
                
    abandonment_rate = float(abandonments) / total_queue_entrants if total_queue_entrants > 0 else 0.0
    
    conn.close()
    
    return StoreMetricsResponse(
        store_id=store_id,
        date=date_str,
        unique_visitors=unique_visitors,
        conversion_rate=conversion_rate,
        avg_dwell_per_zone=avg_dwell_per_zone,
        current_queue_depth=current_queue_depth,
        abandonment_rate=abandonment_rate
    )
