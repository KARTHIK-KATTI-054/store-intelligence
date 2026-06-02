import os
import sys
import time
import argparse
from datetime import datetime, timedelta
import cv2
from pipeline.tracker import PersonTracker
from pipeline.emit import EventEmitter

# Try importing ultralytics for YOLOv8
try:
    from ultralytics import YOLO
    HAS_YOLO = True
except ImportError:
    HAS_YOLO = False

def simulate_frame_detections(frame_idx: int, width: int, height: int) -> list:
    """
    Generates highly realistic synthetic visitor coordinate trajectories.
    Simulates visitors entering the store, walking to skincare/haircare, 
    joining the billing queue, and exiting.
    Allows testing the entire analytics system without heavy deep learning overhead.
    """
    detections = []
    
    # Customer 1 (Skincare enthusiast)
    # Enters at frame 10, goes to Skincare, then Billing, exits at frame 400
    if 10 <= frame_idx <= 400:
        if frame_idx < 100: # entering
            x = 100
            y = 100 + (frame_idx - 10) * 2
        elif frame_idx < 250: # skincare zone
            x = 120 + (frame_idx % 20)
            y = 180 + (frame_idx % 10)
        elif frame_idx < 350: # billing queue
            x = 200
            y = 420
        else: # exiting
            x = 100
            y = 300 - (frame_idx - 350) * 3
        detections.append((x-15, y-40, x+15, y+40, 0.95))
        
    # Customer 2 (Haircare shopper)
    # Enters at frame 80, goes to Haircare, exits at frame 300
    if 80 <= frame_idx <= 300:
        if frame_idx < 150: # entering
            x = 250
            y = 100 + (frame_idx - 80) * 1.5
        elif frame_idx < 250: # haircare zone
            x = 320 + (frame_idx % 15)
            y = 200 + (frame_idx % 10)
        else: # exiting
            x = 400
            y = 200 - (frame_idx - 250) * 2
        detections.append((x-15, y-40, x+15, y+40, 0.88))
        
    # Customer 3 (Staff member)
    # Walks around all zones continuously, classified as staff by upper body color
    if 50 <= frame_idx <= 450:
        x = 220 + 100 * np.sin(frame_idx / 40.0)
        y = 250 + 80 * np.cos(frame_idx / 40.0)
        # Using a marker value so the mock frame generator draws a blue uniform shirt
        detections.append((x-15, y-40, x+15, y+40, 0.99))
        
    return detections

# Small local import support for math in simulation
import numpy as np

def run_detection_pipeline(video_path: str, store_id: str, camera_id: str, api_url: str, simulate: bool = False):
    print(f"Starting detection pipeline on video: {video_path}")
    print(f"Config: Store={store_id} | Camera={camera_id} | IngestAPI={api_url}")
    
    # Initialize components
    tracker = PersonTracker()
    emitter = EventEmitter(api_url=api_url)
    
    cap = cv2.VideoCapture(video_path)
    if not cap.isOpened() and not simulate:
        print(f"Error: Could not open video file {video_path}. Switching to simulation mode automatically.")
        simulate = True
        
    width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)) if not simulate else 640
    height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT)) if not simulate else 480
    fps = int(cap.get(cv2.CAP_PROP_FPS)) if not simulate else 15
    if fps <= 0: fps = 15
    
    # Initialize YOLO if available and requested
    yolo_model = None
    if HAS_YOLO and not simulate:
        try:
            print("Loading YOLOv8 model for human detection...")
            yolo_model = YOLO("yolov8m.pt")
        except Exception as e:
            print(f"Error loading YOLO model: {e}. Falling back to simulation.")
            simulate = True
            
    frame_idx = 0
    start_sim_time = datetime.utcnow() - timedelta(minutes=20)
    
    while True:
        frame = None
        if not simulate:
            ret, frame = cap.read()
            if not ret:
                break
        else:
            # Build mock frame with simulated colors for shirt uniform checks
            frame = np.zeros((height, width, 3), dtype=np.uint8)
            # Staff uniform mock draw: draw blue/purple circles where staff walks
            if 50 <= frame_idx <= 450:
                sx = int(220 + 100 * np.sin(frame_idx / 40.0))
                sy = int(250 + 80 * np.cos(frame_idx / 40.0))
                # Fill top part of bounding box with solid uniform blue color
                cv2.rectangle(frame, (sx-15, sy-40), (sx+15, sy), (200, 50, 50), -1)  # BGR blue/purple uniform
                cv2.rectangle(frame, (sx-15, sy), (sx+15, sy+40), (50, 50, 50), -1)   # black pants
                
            if frame_idx >= 500: # Sim ends at 500 frames
                break
                
        # Get frame timestamp (simulated UTC timestamp offsets)
        frame_timestamp = start_sim_time + timedelta(seconds=frame_idx / fps)
        
        # 1. Obtain detections
        detections = []
        if simulate:
            detections = simulate_frame_detections(frame_idx, width, height)
        else:
            # Run YOLOv8 detection
            results = yolo_model(frame, classes=[0], verbose=False) # class 0 = Person
            for box in results[0].boxes:
                coords = box.xyxy[0].tolist()
                conf = float(box.conf[0])
                if conf >= 0.35: # Confidence threshold
                    detections.append((coords[0], coords[1], coords[2], coords[3], conf))
                    
        # 2. Update multi-object tracks
        tracks = tracker.update(frame, detections)
        
        # 3. Process spatial zones and publish events
        emitter.process_tracks(tracks, store_id, camera_id, frame_timestamp)
        
        # 4. Expire inactive sessions
        active_vids = [t['visitor_id'] for t in tracks]
        emitter.expire_sessions(active_vids, store_id, camera_id, frame_timestamp)
        
        frame_idx += 1
        if frame_idx % 50 == 0:
            print(f"Processed {frame_idx} frames... Ingested events for {len(tracks)} active visitors.")
            
    if not simulate:
        cap.release()
        
    print("Pipeline run completed successfully.")

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Purplle Store Intelligence Camera Processing Pipeline")
    parser.add_argument("--video", type=str, default="CCTV Footage/CAM 1.mp4", help="Path to raw CCTV video file")
    parser.add_argument("--store", type=str, default="STORE_BLR_002", help="Store Identifier")
    parser.add_argument("--camera", type=str, default="CAM_ENTRY_01", help="Camera Identifier")
    parser.add_argument("--api", type=str, default="http://localhost:8000/events/ingest", help="Ingestion Endpoint")
    parser.add_argument("--simulate", action="store_true", help="Run in accelerated simulation mode")
    
    args = parser.parse_args()
    
    # Auto-detect if simulation is required because of video file unavailability
    is_sim = args.simulate
    if not os.path.exists(args.video) and not is_sim:
        print(f"Video file not found at {args.video}. Running in simulation mode.")
        is_sim = True
        
    run_detection_pipeline(
        video_path=args.video,
        store_id=args.store,
        camera_id=args.camera,
        api_url=args.api,
        simulate=is_sim
    )
