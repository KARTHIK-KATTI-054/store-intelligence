# PROMPT: "Write pytest suites evaluating operational anomalies (queue depth spikes, daily conversion drops, and dead zone inactive periods) with mock SQLite fixtures."
# CHANGES MADE: Customized baseline historical transactions to build stable conversion rate comparisons, and asserted correct Suggested Action strings.

import pytest
import sqlite3
from app.ingestion import ingest_events_batch, init_db, get_db_connection
from app.models import Event, EventMetadata
from app.anomalies import check_store_anomalies

@pytest.fixture(autouse=True)
def setup_test_db(monkeypatch, tmp_path):
    test_db = str(tmp_path / "test_store_anomalies.db")
    monkeypatch.setenv("DB_PATH", test_db)
    init_db()
    
    # Insert mock transactions to establish baseline
    conn = sqlite3.connect(test_db)
    cursor = conn.cursor()
    # Historic conversions
    cursor.execute("""
    INSERT INTO pos_transactions (store_id, transaction_id, timestamp, basket_value_inr)
    VALUES ('STORE_TEST_002', 'TXN_OLD_01', '2026-05-29T14:05:00Z', 1000.00)
    """)
    conn.commit()
    conn.close()
    
    yield

def test_queue_spike_anomaly():
    # Ingest a BILLING event with queue_depth = 12 (Critical threshold > 8)
    event = Event(
        event_id="q_spike_evt_01",
        store_id="STORE_TEST_002",
        camera_id="CAM_TEST_01",
        visitor_id="VIS_SPIKE_01",
        event_type="BILLING_QUEUE_JOIN",
        timestamp="2026-05-30T14:00:00Z",
        zone_id="BILLING",
        dwell_ms=0,
        is_staff=False,
        confidence=0.95,
        metadata=EventMetadata(session_seq=2, queue_depth=12)
    )
    
    ingest_events_batch([event])
    
    res = check_store_anomalies("STORE_TEST_002", "2026-05-30")
    anomalies = {a.anomaly_type: a for a in res.anomalies}
    
    assert "BILLING_QUEUE_SPIKE" in anomalies
    assert anomalies["BILLING_QUEUE_SPIKE"].severity == "CRITICAL"
    assert "backup register" in anomalies["BILLING_QUEUE_SPIKE"].suggested_action.lower()

def test_dead_zone_anomaly():
    # Insert an event in Skincare at 12:00:00Z, and check anomalies at 12:45:00Z (45 min gap, dead zone > 30 mins)
    e1 = Event(
        event_id="dead_evt_01",
        store_id="STORE_TEST_002",
        camera_id="CAM_TEST_01",
        visitor_id="VIS_DEAD_01",
        event_type="ZONE_ENTER",
        timestamp="2026-05-30T12:00:00Z",
        zone_id="SKINCARE",
        dwell_ms=0,
        is_staff=False,
        confidence=0.90,
        metadata=EventMetadata(session_seq=2)
    )
    
    # We add a dummy event at 12:45:00Z to move the "latest simulation time" forward
    e2 = Event(
        event_id="dead_evt_02",
        store_id="STORE_TEST_002",
        camera_id="CAM_TEST_01",
        visitor_id="VIS_DEAD_02",
        event_type="ENTRY",
        timestamp="2026-05-30T12:45:00Z",
        zone_id=None,
        dwell_ms=0,
        is_staff=False,
        confidence=0.90,
        metadata=EventMetadata(session_seq=1)
    )
    
    ingest_events_batch([e1, e2])
    
    res = check_store_anomalies("STORE_TEST_002", "2026-05-30")
    anomalies = {a.anomaly_type: a for a in res.anomalies}
    
    assert "DEAD_ZONE" in anomalies
    assert anomalies["DEAD_ZONE"].severity == "INFO"
    assert "skincare" in anomalies["DEAD_ZONE"].details.lower()
