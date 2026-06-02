# Store Intelligence System

## Overview

Store Intelligence System is an end-to-end retail analytics platform that transforms raw CCTV footage into actionable business insights.

The system processes customer movement within a retail store, generates behavioral events, and exposes real-time analytics through a REST API. The primary objective is to provide visibility into offline customer behavior by tracking visitor activity, zone engagement, queue dynamics, and store conversion metrics.

The platform consists of three major components:

* Computer Vision Pipeline
* Event Ingestion & Processing API
* Analytics & Monitoring Layer

---

## Key Features

### Customer Detection & Tracking

* Detects customers from CCTV footage using YOLOv8.
* Maintains visitor sessions through multi-object tracking.
* Handles re-identification of returning visitors.
* Filters store staff from customer analytics.

### Event Generation

Generates structured events such as:

* ENTRY
* EXIT
* ZONE_ENTER
* ZONE_EXIT
* ZONE_DWELL
* BILLING_QUEUE_JOIN
* BILLING_QUEUE_ABANDON
* REENTRY

All events are timestamped and associated with store, camera, and visitor metadata.

### Analytics Engine

Provides:

* Unique visitor count
* Conversion rate
* Average dwell time per zone
* Queue depth monitoring
* Queue abandonment tracking
* Visitor funnel analysis
* Zone heatmap analytics

### Operational Monitoring

Detects:

* Stale camera feeds
* Queue spikes
* Conversion drops
* Low-traffic zones

---

## System Architecture

```text
CCTV Footage
      │
      ▼
Detection Layer
(YOLOv8 + Tracking)
      │
      ▼
Event Generation
      │
      ▼
FastAPI Ingestion Service
      │
      ▼
SQLite Database
      │
      ▼
Analytics Engine
      │
      ▼
REST APIs
```

---

## Project Structure

```text
store-intelligence/
│
├── pipeline/
│   ├── detect.py
│   ├── tracker.py
│   ├── emit.py
│   └── run.sh
│
├── app/
│   ├── main.py
│   ├── models.py
│   ├── ingestion.py
│   ├── metrics.py
│   ├── funnel.py
│   ├── anomalies.py
│   └── health.py
│
├── tests/
│   ├── test_pipeline.py
│   ├── test_metrics.py
│   └── test_anomalies.py
│
├── docs/
│   ├── DESIGN.md
│   └── CHOICES.md
│
├── Dockerfile
├── docker-compose.yml
├── requirements.txt
└── README.md
```

---

## Technology Stack

### Backend

* Python
* FastAPI
* Pydantic

### Computer Vision

* OpenCV
* YOLOv8
* NumPy

### Data Storage

* SQLite

### Testing

* Pytest

### Deployment

* Docker
* Docker Compose

---

## Installation

Clone the repository:

```bash
git clone <repository-url>
cd store-intelligence
```

Create and activate a virtual environment:

### Windows

```cmd
python -m venv venv
venv\Scripts\activate
```

### Linux/macOS

```bash
python3 -m venv venv
source venv/bin/activate
```

Install dependencies:

```bash
pip install -r requirements.txt
```

---

## Running the Application

### Start the API Server

```bash
uvicorn app.main:app --reload
```

API Base URL:

```text
http://127.0.0.1:8000
```

Swagger Documentation:

```text
http://127.0.0.1:8000/docs
```

---

### Run Detection Pipeline

Simulation Mode:

```bash
python -m pipeline.detect --simulate
```

Video Mode:

```bash
python -m pipeline.detect --video "CCTV Footage/CAM 1.mp4"
```

Generated events are automatically published to the ingestion endpoint.

---

## API Endpoints

### Event Ingestion

```http
POST /events/ingest
```

Accepts batches of customer activity events.

---

### Store Metrics

```http
GET /stores/{id}/metrics
```

Returns:

* Unique visitors
* Conversion rate
* Average dwell time
* Queue depth
* Queue abandonment rate

---

### Conversion Funnel

```http
GET /stores/{id}/funnel
```

Returns visitor progression across:

```text
Entry → Zone Visit → Billing Queue → Purchase
```

---

### Heatmap Analytics

```http
GET /stores/{id}/heatmap
```

Provides normalized zone activity metrics suitable for visualization.

---

### Anomaly Detection

```http
GET /stores/{id}/anomalies
```

Reports active operational issues.

---

### Service Health

```http
GET /health
```

Returns service status and feed freshness information.

---

## Running Tests

Execute the complete test suite:

```bash
pytest -v
```

---

## Sample Store ID

Use the following store identifier while testing APIs:

```text
STORE_BLR_002
```

---

## Design Considerations

Several design decisions were made to ensure the system remains lightweight and easy to deploy:

* SQLite was selected for local development simplicity.
* Event ingestion is idempotent to avoid duplicate processing.
* Analytics are computed from stored events rather than static reports.
* Health monitoring is integrated to detect stale event streams.
* Detection confidence values are preserved instead of filtering all low-confidence observations.

---

## Future Improvements

* PostgreSQL support for production deployments
* Redis-based event streaming
* Real-time dashboard interface
* Multi-camera visitor reconciliation
* Advanced customer re-identification models
* Historical trend analysis

---

## Author

Karthik Katti

Computer Science & Engineering
