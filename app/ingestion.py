import os
import sqlite3
import csv
from typing import List, Tuple
from app.models import Event, IngestErrorDetail, IngestResponse

def get_db_path() -> str:
    return os.environ.get("DB_PATH", "store_intelligence.db")

def get_pos_csv_path() -> str:
    return os.environ.get("POS_CSV_PATH", "pos_transactions.csv")

def get_db_connection() -> sqlite3.Connection:
    conn = sqlite3.connect(get_db_path())
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    conn = get_db_connection()
    cursor = conn.cursor()
    
    # Create events table
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS events (
        event_id TEXT PRIMARY KEY,
        store_id TEXT,
        camera_id TEXT,
        visitor_id TEXT,
        event_type TEXT,
        timestamp TEXT,
        zone_id TEXT,
        dwell_ms INTEGER,
        is_staff INTEGER,
        confidence REAL,
        queue_depth INTEGER,
        sku_zone TEXT,
        session_seq INTEGER
    )
    """)
    
    # Create indexes for optimization
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_events_store_time ON events (store_id, timestamp)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_events_visitor ON events (visitor_id)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_events_type_store ON events (event_type, store_id)")
    
    # Create POS transactions table
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS pos_transactions (
        store_id TEXT,
        transaction_id TEXT PRIMARY KEY,
        timestamp TEXT,
        basket_value_inr REAL
    )
    """)
    
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_pos_store_time ON pos_transactions (store_id, timestamp)")
    
    conn.commit()
    
    # Pre-populate POS Transactions CSV into Database if table is empty
    cursor.execute("SELECT COUNT(*) FROM pos_transactions")
    if cursor.fetchone()[0] == 0 and os.path.exists(get_pos_csv_path()):
        try:
            with open(get_pos_csv_path(), 'r') as f:
                reader = csv.DictReader(f)
                tx_batch = []
                for row in reader:
                    tx_batch.append((
                        row.get('store_id', '').strip(),
                        row.get('transaction_id', '').strip(),
                        row.get('timestamp', '').strip(),
                        float(row.get('basket_value_inr', '0').strip() or 0)
                    ))
                if tx_batch:
                    cursor.executemany("""
                    INSERT OR IGNORE INTO pos_transactions 
                    (store_id, transaction_id, timestamp, basket_value_inr)
                    VALUES (?, ?, ?, ?)
                    """, tx_batch)
                    conn.commit()
        except Exception as e:
            print(f"Error loading POS CSV: {e}")
            
    conn.close()

def ingest_events_batch(events: List[Event]) -> IngestResponse:
    conn = get_db_connection()
    cursor = conn.cursor()
    
    inserted = 0
    failed = 0
    errors = []
    
    for event in events:
        try:
            # Enforce validation and metadata mapping
            metadata = event.metadata or Event.Config
            q_depth = getattr(metadata, 'queue_depth', None)
            sku = getattr(metadata, 'sku_zone', None)
            seq = getattr(metadata, 'session_seq', None)
            
            # Enforce Idempotency by INSERT OR IGNORE
            cursor.execute("""
            INSERT INTO events (
                event_id, store_id, camera_id, visitor_id, event_type, 
                timestamp, zone_id, dwell_ms, is_staff, confidence, 
                queue_depth, sku_zone, session_seq
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                event.event_id,
                event.store_id,
                event.camera_id,
                event.visitor_id,
                event.event_type,
                event.timestamp,
                event.zone_id,
                event.dwell_ms,
                1 if event.is_staff else 0,
                event.confidence,
                q_depth,
                sku,
                seq
            ))
            inserted += 1
        except sqlite3.IntegrityError:
            # IntegrityError occurs if event_id already exists. 
            # Per idempotency specs, this is a safe operation (duplicate is ignored but counted as successful or handled gracefully)
            # We treat duplicates as successfully received (idempotency requirement)
            inserted += 1
        except Exception as e:
            failed += 1
            errors.append(IngestErrorDetail(event_id=event.event_id, error=str(e)))
            
    conn.commit()
    conn.close()
    
    status = "success" if failed == 0 else "partial_success" if inserted > 0 else "failed"
    
    return IngestResponse(
        status=status,
        inserted=inserted,
        failed=failed,
        errors=errors
    )
