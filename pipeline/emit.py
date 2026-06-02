import json
import requests
import uuid
from datetime import datetime, timedelta
from typing import Dict, List, Tuple, Optional

class EventEmitter:
    def __init__(self, api_url: str = "http://localhost:8000/events/ingest"):
        self.api_url = api_url
        # Tracks current zone state of active visitors: visitor_id -> {'zone_id': str, 'enter_time': datetime, 'last_dwell_emission': datetime, 'session_seq': int}
        self.visitor_states: Dict[str, Dict] = {}
        # Stores layout data
        self.store_layouts: Dict = {}
        self.load_layouts()
        
    def load_layouts(self):
        try:
            with open("store_layout.json", "r") as f:
                self.store_layouts = json.load(f).get("stores", {})
        except Exception as e:
            print(f"Error loading store layout in emitter: {e}")
            # Dynamic fallback store layout
            self.store_layouts = {
                "STORE_BLR_002": {
                    "zones": {
                        "SKINCARE": {"polygon": [[50, 100], [200, 100], [200, 300], [50, 300]]},
                        "HAIRCARE": {"polygon": [[250, 100], [450, 100], [450, 300], [250, 300]]},
                        "BILLING": {"polygon": [[100, 350], [400, 350], [400, 500], [100, 500]]}
                    }
                }
            }

    def _point_in_polygon(self, x: float, y: float, polygon: List[List[float]]) -> bool:
        num = len(polygon)
        j = num - 1
        c = False
        for i in range(num):
            if ((polygon[i][1] > y) != (polygon[j][1] > y)) and \
               (x < (polygon[j][0] - polygon[i][0]) * (y - polygon[i][1]) / (polygon[j][1] - polygon[i][1]) + polygon[i][0]):
                c = not c
            j = i
        return c

    def _get_current_zone(self, store_id: str, x: float, y: float) -> Optional[str]:
        store = self.store_layouts.get(store_id, {})
        zones = store.get("zones", {})
        for zone_id, zone_data in zones.items():
            poly = zone_data.get("polygon", [])
            if poly and self._point_in_polygon(x, y, poly):
                return zone_id
        return None

    def _get_active_billing_queue_depth(self, store_id: str) -> int:
        count = 0
        for state in self.visitor_states.values():
            if state.get('zone_id') == 'BILLING':
                count += 1
        return count

    def emit_event(self, event_type: str, track: Dict, store_id: str, camera_id: str, zone_id: Optional[str], dwell_ms: int, timestamp: datetime, queue_depth: Optional[int] = None) -> Dict:
        """
        Structures and posts an event payload to the REST API database.
        """
        visitor_id = track['visitor_id']
        is_staff = track['is_staff']
        conf = track['confidence']
        
        # Track session sequence number
        if visitor_id not in self.visitor_states:
            self.visitor_states[visitor_id] = {
                'zone_id': None,
                'enter_time': timestamp,
                'last_dwell_emission': timestamp,
                'session_seq': 0
            }
            
        self.visitor_states[visitor_id]['session_seq'] += 1
        seq = self.visitor_states[visitor_id]['session_seq']
        
        # Populate metadata
        metadata = {
            "session_seq": seq,
            "sku_zone": None,
            "queue_depth": queue_depth
        }
        
        # Retrieve sku zones if applicable
        store = self.store_layouts.get(store_id, {})
        zones = store.get("zones", {})
        if zone_id and zone_id in zones:
            skus = zones[zone_id].get("sku_groups", [])
            if skus:
                metadata["sku_zone"] = skus[0]

        event_payload = {
            "event_id": str(uuid.uuid4()),
            "store_id": store_id,
            "camera_id": camera_id,
            "visitor_id": visitor_id,
            "event_type": event_type,
            "timestamp": timestamp.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "zone_id": zone_id,
            "dwell_ms": int(dwell_ms),
            "is_staff": is_staff,
            "confidence": round(conf, 2),
            "metadata": metadata
        }
        
        # Post to Ingestion API
        try:
            headers = {"X-Trace-ID": str(uuid.uuid4()), "X-Event-Count": "1"}
            requests.post(self.api_url, json={"events": [event_payload]}, headers=headers, timeout=2.0)
        except Exception as e:
            # Silence request errors during offline processing so detection doesn't stop
            pass
            
        return event_payload

    def process_tracks(self, tracks: List[Dict], store_id: str, camera_id: str, timestamp: datetime) -> List[Dict]:
        """
        Monitors spatial track updates and manages state transition events (ZONE_ENTER, ZONE_EXIT, DWELLS).
        """
        emitted_events = []
        
        for track in tracks:
            visitor_id = track['visitor_id']
            bbox = track['bbox']
            
            # Bottom center coordinate represents person ground position
            cx = (bbox[0] + bbox[2]) / 2.0
            cy = bbox[3]
            
            # Initialize visitor state if new
            if visitor_id not in self.visitor_states:
                self.visitor_states[visitor_id] = {
                    'zone_id': None,
                    'enter_time': timestamp,
                    'last_dwell_emission': timestamp,
                    'session_seq': 0
                }
                # Emit ENTRY event
                evt = self.emit_event("ENTRY", track, store_id, camera_id, None, 0, timestamp)
                emitted_events.append(evt)
                
            state = self.visitor_states[visitor_id]
            current_zone = self._get_current_zone(store_id, cx, cy)
            previous_zone = state['zone_id']
            
            if current_zone != previous_zone:
                # Visitor transitioned to a new zone!
                if previous_zone:
                    # 1. Exit previous zone
                    dwell_ms = (timestamp - state['enter_time']).total_seconds() * 1000.0
                    
                    # Log BILLING_QUEUE_ABANDON if visitor exits billing without completing transaction (handled by API)
                    evt_type = "ZONE_EXIT"
                    evt = self.emit_event(evt_type, track, store_id, camera_id, previous_zone, dwell_ms, timestamp)
                    emitted_events.append(evt)
                    
                if current_zone:
                    # 2. Enter new zone
                    state['zone_id'] = current_zone
                    state['enter_time'] = timestamp
                    state['last_dwell_emission'] = timestamp
                    
                    evt_type = "BILLING_QUEUE_JOIN" if current_zone == "BILLING" else "ZONE_ENTER"
                    q_depth = self._get_active_billing_queue_depth(store_id) if current_zone == "BILLING" else None
                    
                    evt = self.emit_event(evt_type, track, store_id, camera_id, current_zone, 0, timestamp, queue_depth=q_depth)
                    emitted_events.append(evt)
                else:
                    state['zone_id'] = None
                    
            elif current_zone:
                # Visitor remains in same zone. Monitor for continuous ZONE_DWELL (every 30 seconds)
                time_in_zone = (timestamp - state['enter_time']).total_seconds()
                time_since_last_dwell = (timestamp - state['last_dwell_emission']).total_seconds()
                
                if time_in_zone >= 30.0 and time_since_last_dwell >= 30.0:
                    state['last_dwell_emission'] = timestamp
                    dwell_ms = time_in_zone * 1000.0
                    evt = self.emit_event("ZONE_DWELL", track, store_id, camera_id, current_zone, dwell_ms, timestamp)
                    emitted_events.append(evt)
                    
        return emitted_events

    def expire_sessions(self, active_visitor_ids: List[str], store_id: str, camera_id: str, timestamp: datetime) -> List[Dict]:
        """
        Emits EXIT events for tracks that are no longer active in the frame.
        """
        emitted_events = []
        for visitor_id in list(self.visitor_states.keys()):
            if visitor_id not in active_visitor_ids:
                state = self.visitor_states[visitor_id]
                
                # Exit active zone if any
                if state['zone_id']:
                    dwell_ms = (timestamp - state['enter_time']).total_seconds() * 1000.0
                    evt = self.emit_event("ZONE_EXIT", {"visitor_id": visitor_id, "is_staff": False, "confidence": 1.0}, store_id, camera_id, state['zone_id'], dwell_ms, timestamp)
                    emitted_events.append(evt)
                    
                # Emit EXIT event
                evt = self.emit_event("EXIT", {"visitor_id": visitor_id, "is_staff": False, "confidence": 1.0}, store_id, camera_id, None, 0, timestamp)
                emitted_events.append(evt)
                
                del self.visitor_states[visitor_id]
                
        return emitted_events
