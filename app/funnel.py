from datetime import datetime, timedelta
import sqlite3
from typing import List
from app.ingestion import get_db_connection
from app.models import FunnelResponse, FunnelStage

def get_store_funnel(store_id: str, date_str: str = None) -> FunnelResponse:
    if not date_str:
        date_str = datetime.utcnow().strftime("%Y-%m-%d")
        
    conn = get_db_connection()
    cursor = conn.cursor()
    
    # Exclude staff members
    is_staff_filter = "is_staff = 0"
    
    # Stage 1: Entry - Total unique visitors who entered the store today
    cursor.execute("""
    SELECT DISTINCT visitor_id FROM events
    WHERE store_id = ? 
      AND is_staff = 0 
      AND date(timestamp) = date(?)
    """, (store_id, date_str))
    
    stage1_visitors = {row['visitor_id'] for row in cursor.fetchall()}
    s1_count = len(stage1_visitors)
    
    if s1_count == 0:
        conn.close()
        return FunnelResponse(
            store_id=store_id,
            funnel=[
                FunnelStage(stage_name="Entry", count=0, drop_off_pct=0.0),
                FunnelStage(stage_name="Zone Visit", count=0, drop_off_pct=0.0),
                FunnelStage(stage_name="Billing Queue", count=0, drop_off_pct=0.0),
                FunnelStage(stage_name="Purchase", count=0, drop_off_pct=0.0)
            ]
        )
        
    # Stage 2: Zone Visit - Unique visitors in Stage 1 who visited at least one product zone (excluding BILLING)
    # i.e., zone_id is not null and not BILLING
    cursor.execute("""
    SELECT DISTINCT visitor_id FROM events
    WHERE store_id = ? 
      AND is_staff = 0 
      AND zone_id IS NOT NULL 
      AND zone_id != '' 
      AND zone_id != 'BILLING'
      AND date(timestamp) = date(?)
    """, (store_id, date_str))
    
    stage2_visitors = {row['visitor_id'] for row in cursor.fetchall()} & stage1_visitors
    s2_count = len(stage2_visitors)
    
    # Stage 3: Billing Queue - Unique visitors in Stage 2 who entered the BILLING zone
    cursor.execute("""
    SELECT DISTINCT visitor_id FROM events
    WHERE store_id = ? 
      AND is_staff = 0 
      AND zone_id = 'BILLING'
      AND date(timestamp) = date(?)
    """, (store_id, date_str))
    
    stage3_visitors = {row['visitor_id'] for row in cursor.fetchall()} & stage2_visitors
    s3_count = len(stage3_visitors)
    
    # Stage 4: Purchase - Unique visitors in Stage 3 who correlated with a POS transaction
    # Fetch all transaction times today
    cursor.execute("""
    SELECT transaction_id, timestamp FROM pos_transactions 
    WHERE store_id = ? 
      AND date(timestamp) = date(?)
    """, (store_id, date_str))
    transactions = cursor.fetchall()
    
    stage4_visitors = set()
    for tx in transactions:
        tx_time = datetime.strptime(tx['timestamp'].replace('Z', ''), "%Y-%m-%dT%H:%M:%S")
        window_start = (tx_time - timedelta(minutes=5)).strftime("%Y-%m-%dT%H:%M:%SZ")
        window_end = tx['timestamp']
        
        # Check if any stage 3 visitors were in the billing zone in the 5 minutes before this transaction
        cursor.execute("""
        SELECT DISTINCT visitor_id FROM events 
        WHERE store_id = ? 
          AND is_staff = 0 
          AND zone_id = 'BILLING' 
          AND timestamp >= ? 
          AND timestamp <= ?
        """, (store_id, window_start, window_end))
        
        for row in cursor.fetchall():
            v_id = row['visitor_id']
            if v_id in stage3_visitors:
                stage4_visitors.add(v_id)
                
    s4_count = len(stage4_visitors)
    conn.close()
    
    # Calculate Drop-Off Percentages
    s1_drop = 0.0
    s2_drop = ((s1_count - s2_count) / s1_count * 100.0) if s1_count > 0 else 0.0
    s3_drop = ((s2_count - s3_count) / s2_count * 100.0) if s2_count > 0 else 0.0
    s4_drop = ((s3_count - s4_count) / s3_count * 100.0) if s3_count > 0 else 0.0
    
    return FunnelResponse(
        store_id=store_id,
        funnel=[
            FunnelStage(stage_name="Entry", count=s1_count, drop_off_pct=round(s1_drop, 2)),
            FunnelStage(stage_name="Zone Visit", count=s2_count, drop_off_pct=round(s2_drop, 2)),
            FunnelStage(stage_name="Billing Queue", count=s3_count, drop_off_pct=round(s3_drop, 2)),
            FunnelStage(stage_name="Purchase", count=s4_count, drop_off_pct=round(s4_drop, 2))
        ]
    )
