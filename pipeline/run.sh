#!/bin/bash
# Purplle Tech Challenge 2026 - Master Video Processing Script
# Processes all raw camera clips and emits events into the FastAPI Ingest API

API_ENDPOINT="http://localhost:8000/events/ingest"
VIDEO_DIR="CCTV Footage"
STORE_ID="STORE_BLR_002"

echo "============================================="
echo "  Apex Retail Store Intelligence Pipeline    "
echo "============================================="

# Check if API is running
echo "Checking if REST Ingestion API is active..."
curl -s -f http://localhost:8000/health > /dev/null
if [ $? -ne 0 ]; then
  echo "WARNING: Ingestion API does not appear to be running on localhost:8000."
  echo "Please start the API server first using 'uvicorn app.main:app --reload' or 'docker-compose up'."
  echo "Press Enter to run in offline/request-silent mode, or Ctrl+C to abort..."
  read
fi

# Process Entry Camera
if [ -f "$VIDEO_DIR/CAM 1.mp4" ]; then
  echo "Processing Entry/Exit Threshold (CAM 1.mp4)..."
  python -m pipeline.detect --video "$VIDEO_DIR/CAM 1.mp4" --store "$STORE_ID" --camera "CAM_ENTRY_01" --api "$API_ENDPOINT"
else
  echo "Entry clip CAM 1.mp4 not found in $VIDEO_DIR. Running Entry simulation..."
  python -m pipeline.detect --simulate --store "$STORE_ID" --camera "CAM_ENTRY_01" --api "$API_ENDPOINT"
fi

# Process Floor Camera (Main zone coverage)
if [ -f "$VIDEO_DIR/CAM 2.mp4" ]; then
  echo "Processing Floor Zone Coverage (CAM 2.mp4)..."
  python -m pipeline.detect --video "$VIDEO_DIR/CAM 2.mp4" --store "$STORE_ID" --camera "CAM_FLOOR_01" --api "$API_ENDPOINT"
else
  echo "Floor clip CAM 2.mp4 not found in $VIDEO_DIR. Running Floor simulation..."
  python -m pipeline.detect --simulate --store "$STORE_ID" --camera "CAM_FLOOR_01" --api "$API_ENDPOINT"
fi

# Process Billing Counter Area Camera
if [ -f "$VIDEO_DIR/CAM 3.mp4" ]; then
  echo "Processing Billing Queue Coverage (CAM 3.mp4)..."
  python -m pipeline.detect --video "$VIDEO_DIR/CAM 3.mp4" --store "$STORE_ID" --camera "CAM_BILLING_01" --api "$API_ENDPOINT"
else
  echo "Billing clip CAM 3.mp4 not found in $VIDEO_DIR. Running Billing simulation..."
  python -m pipeline.detect --simulate --store "$STORE_ID" --camera "CAM_BILLING_01" --api "$API_ENDPOINT"
fi

echo "============================================="
echo "  Video Processing Runs Completed.           "
echo "============================================="
