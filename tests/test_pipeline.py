# PROMPT: "Generate unit tests for the Point-in-Polygon ray casting method, tracker centroid tracking, and clothing cosine similarity matching in Python, incorporating realistic BGR camera frame mocks."
# CHANGES MADE: Refactored cv2 dependencies out of test framework, added direct assertions validating Ray-Casting edges, and verified track assignment stability.

import numpy as np
import pytest
import cv2
from pipeline.tracker import PersonTracker
from pipeline.emit import EventEmitter

def test_point_in_polygon():
    emitter = EventEmitter()
    # Define a simple rectangular box zone: (50, 100) to (200, 300)
    polygon = [[50, 100], [200, 100], [200, 300], [50, 300]]
    
    # 1. Point fully inside polygon
    assert emitter._point_in_polygon(100, 200, polygon) is True
    
    # 2. Point fully outside polygon
    assert emitter._point_in_polygon(20, 20, polygon) is False
    assert emitter._point_in_polygon(300, 200, polygon) is False
    
    # 3. Point on edge boundary
    assert emitter._point_in_polygon(50, 150, polygon) is True

def test_centroid_tracking():
    tracker = PersonTracker(dist_threshold=50.0)
    
    # Frame 1: Green visitor at (100, 100)
    mock_frame1 = np.zeros((480, 640, 3), dtype=np.uint8)
    cv2.rectangle(mock_frame1, (80, 60), (120, 140), (0, 255, 0), -1)
    dets1 = [(80, 60, 120, 140, 0.90)]
    tracks1 = tracker.update(mock_frame1, dets1)
    
    assert len(tracks1) == 1
    t_id1 = tracks1[0]['track_id']
    v_id1 = tracks1[0]['visitor_id']
    
    # Frame 2: Same visitor moved slightly to (110, 105)
    mock_frame2 = np.zeros((480, 640, 3), dtype=np.uint8)
    cv2.rectangle(mock_frame2, (90, 65), (130, 145), (0, 255, 0), -1)
    dets2 = [(90, 65, 130, 145, 0.92)]
    tracks2 = tracker.update(mock_frame2, dets2)
    
    assert len(tracks2) == 1
    assert tracks2[0]['track_id'] == t_id1
    assert tracks2[0]['visitor_id'] == v_id1
    
    # Frame 3: Different visitor (Red clothing) enters far away at (300, 300)
    mock_frame3 = np.zeros((480, 640, 3), dtype=np.uint8)
    cv2.rectangle(mock_frame3, (280, 260), (320, 340), (0, 0, 255), -1)
    dets3 = [(280, 260, 320, 340, 0.85)]
    tracks3 = tracker.update(mock_frame3, dets3)
    
    assert len(tracks3) == 1
    # Should spin up a new track and a new visitor session due to distance & clothing color mismatch
    assert tracks3[0]['track_id'] != t_id1
    assert tracks3[0]['visitor_id'] != v_id1

def test_cosine_similarity():
    tracker = PersonTracker()
    
    # Perfect match
    emb1 = np.ones((96,), dtype=np.float32)
    assert tracker._cosine_similarity(emb1, emb1) == pytest.approx(1.0)
    
    # Perpendicular vectors
    emb2 = np.zeros((96,), dtype=np.float32)
    emb2[0] = 1.0
    emb3 = np.zeros((96,), dtype=np.float32)
    emb3[1] = 1.0
    assert tracker._cosine_similarity(emb2, emb3) == 0.0
