import numpy as np
import cv2
from typing import Dict, List, Tuple, Optional

class PersonTracker:
    def __init__(self, dist_threshold: float = 80.0, cosine_threshold: float = 0.85):
        # Active tracks: track_id -> {'last_bbox': (x1, y1, x2, y2), 'embedding': np.ndarray, 'frames_inactive': int, 'visitor_id': str, 'is_staff': bool}
        self.active_tracks: Dict[int, Dict] = {}
        # Bank of all visitor sessions: visitor_id -> {'embeddings': List[np.ndarray], 'last_seen': str, 'is_staff': bool}
        self.session_bank: Dict[str, Dict] = {}
        
        self.next_track_id = 1
        self.dist_threshold = dist_threshold
        self.cosine_threshold = cosine_threshold
        
    def _compute_color_embedding(self, frame: np.ndarray, bbox: Tuple[int, int, int, int]) -> np.ndarray:
        """
        Extracts a color-histogram-based feature embedding from the bounding box of a person.
        Highly robust, fast, and does not require complex deep learning libraries.
        Uses 3-channel HSV color histogram to represent clothing color and texture.
        """
        x1, y1, x2, y2 = map(int, bbox)
        h, w, _ = frame.shape
        x1, y1 = max(0, x1), max(0, y1)
        x2, y2 = min(w, x2), min(h, y2)
        
        if (x2 - x1) <= 0 or (y2 - y1) <= 0:
            return np.zeros((96,), dtype=np.float32)
            
        crop = frame[y1:y2, x1:x2]
        hsv_crop = cv2.cvtColor(crop, cv2.COLOR_BGR2HSV)
        
        # Calculate HSV histograms for top half (shirt) and bottom half (pants) to differentiate staff
        mid_y = hsv_crop.shape[0] // 2
        top_half = hsv_crop[0:mid_y, :]
        
        hist_h = cv2.calcHist([top_half], [0], None, [32], [0, 180])
        hist_s = cv2.calcHist([top_half], [1], None, [32], [0, 256])
        hist_v = cv2.calcHist([top_half], [2], None, [32], [0, 256])
        
        # Normalize and concatenate
        cv2.normalize(hist_h, hist_h, 0, 1, cv2.NORM_MINMAX)
        cv2.normalize(hist_s, hist_s, 0, 1, cv2.NORM_MINMAX)
        cv2.normalize(hist_v, hist_v, 0, 1, cv2.NORM_MINMAX)
        
        embedding = np.concatenate([hist_h.flatten(), hist_s.flatten(), hist_v.flatten()])
        return embedding

    def _is_staff_uniform(self, embedding: np.ndarray) -> bool:
        """
        Rule-based staff uniform classifier.
        Retail staff often wear distinctive uniform colors (e.g. Blue or Purple shirts).
        HSV channel 0 (Hue) is inspected in the shirt region (top half).
        """
        # Blue/Purple hues fall in the range of HSV hue 100-140
        # Let's inspect the bins representing blue/purple
        # Our hue histogram has 32 bins covering 0-180 (each bin = 5.6 degrees)
        # Bins for blue/purple (100 to 140 degrees) correspond to bins 18 to 25
        blue_purple_energy = np.sum(embedding[18:25])
        total_hue_energy = np.sum(embedding[0:32])
        
        if total_hue_energy > 0:
            ratio = blue_purple_energy / total_hue_energy
            return ratio > 0.45  # Staff if over 45% of shirt is blue/purple uniform
        return False

    def _cosine_similarity(self, a: np.ndarray, b: np.ndarray) -> float:
        dot = np.dot(a, b)
        norm_a = np.linalg.norm(a)
        norm_b = np.linalg.norm(b)
        if norm_a > 0 and norm_b > 0:
            return float(dot / (norm_a * norm_b))
        return 0.0

    def _find_reentry_match(self, new_embedding: np.ndarray) -> Optional[str]:
        """
        Matches a new track against the historical session bank to detect REENTRY.
        Uses cosine similarity of clothing descriptors.
        """
        best_sim = 0.0
        matched_visitor_id = None
        
        for visitor_id, session in self.session_bank.items():
            for stored_emb in session['embeddings']:
                sim = self._cosine_similarity(new_embedding, stored_emb)
                if sim > best_sim:
                    best_sim = sim
                    matched_visitor_id = visitor_id
                    
        if best_sim >= self.cosine_threshold:
            # Reentry detected! Add embedding to session history to handle lighting shifts
            self.session_bank[matched_visitor_id]['embeddings'].append(new_embedding)
            return matched_visitor_id
        return None

    def update(self, frame: np.ndarray, detections: List[Tuple[float, float, float, float, float]]) -> List[Dict]:
        """
        Updates trackers using simple distance metrics (centroid association) 
        and performs Re-ID matching on new track creation.
        """
        updated_tracks = []
        detection_used = [False] * len(detections)
        
        # 1. Match current detections against active tracks by distance
        for track_id, track in list(self.active_tracks.items()):
            last_bbox = track['last_bbox']
            last_centroid = ((last_bbox[0] + last_bbox[2])/2, (last_bbox[1] + last_bbox[3])/2)
            
            best_dist = float('inf')
            best_idx = -1
            
            for idx, det in enumerate(detections):
                if detection_used[idx]:
                    continue
                x1, y1, x2, y2, conf = det
                det_centroid = ((x1 + x2)/2, (y1 + y2)/2)
                
                dist = np.sqrt((last_centroid[0] - det_centroid[0])**2 + (last_centroid[1] - det_centroid[1])**2)
                if dist < best_dist:
                    best_dist = dist
                    best_idx = idx
                    
            if best_dist < self.dist_threshold and best_idx != -1:
                # Track matched! Update location
                x1, y1, x2, y2, conf = detections[best_idx]
                self.active_tracks[track_id]['last_bbox'] = (x1, y1, x2, y2)
                self.active_tracks[track_id]['frames_inactive'] = 0
                detection_used[best_idx] = True
                
                updated_tracks.append({
                    'track_id': track_id,
                    'visitor_id': track['visitor_id'],
                    'is_staff': track['is_staff'],
                    'bbox': (x1, y1, x2, y2),
                    'confidence': float(conf),
                    'matched': True
                })
            else:
                # Track unmatched. Increment inactive frames
                self.active_tracks[track_id]['frames_inactive'] += 1
                if self.active_tracks[track_id]['frames_inactive'] > 30:  # Expire track if missing for 30 frames
                    del self.active_tracks[track_id]
                    
        # 2. Create new tracks for unmatched detections
        for idx, det in enumerate(detections):
            if detection_used[idx]:
                continue
            x1, y1, x2, y2, conf = det
            bbox = (x1, y1, x2, y2)
            
            # Extract clothing feature embedding
            embedding = self._compute_color_embedding(frame, bbox)
            
            # Check for staff uniform classification
            is_staff = self._is_staff_uniform(embedding)
            
            # Check if this person is a REENTRY of a previously exited visitor
            matched_visitor_id = self._find_reentry_match(embedding)
            
            if matched_visitor_id:
                visitor_id = matched_visitor_id
            else:
                # Generate new session visitor ID
                visitor_id = f"VIS_{uuid_short()}"
                self.session_bank[visitor_id] = {
                    'embeddings': [embedding],
                    'is_staff': is_staff
                }
                
            track_id = self.next_track_id
            self.next_track_id += 1
            
            self.active_tracks[track_id] = {
                'last_bbox': bbox,
                'embedding': embedding,
                'frames_inactive': 0,
                'visitor_id': visitor_id,
                'is_staff': is_staff
            }
            
            updated_tracks.append({
                'track_id': track_id,
                'visitor_id': visitor_id,
                'is_staff': is_staff,
                'bbox': bbox,
                'confidence': float(conf),
                'matched': False
            })
            
        return updated_tracks

def uuid_short() -> str:
    # Generates a clean 6-character unique visitor token
    return str(uuid_short_full())[:6]

def uuid_short_full() -> str:
    import uuid
    return uuid.uuid4().hex
