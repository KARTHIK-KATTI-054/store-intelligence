# Store Intelligence System Architecture Design

This document details the software design, data pathways, and architectural choices implemented to translate physical CCTV frames into real-time retail store intelligence metrics.

## 1. System Architecture Diagram

```
[Raw CCTV Clips]
       │ (1080p, 15fps MP4 Files)
       ▼
 ┌───────────┐
 │ pipeline/ │ (Computer Vision Processing Layer)
 └─────┬─────┘
       │  (1. YOLOv8 Human Object Detection)
       │  (2. Centroid centroid trackers)
       │  (3. HSV Clothing Color Uniform Analysis for Staff Exclusion)
       │  (4. Ray Casting Point-in-Polygon calculations for Product Zones)
       │  (5. Cosine Similarity feature matching for Reentry Identification)
       ▼
 ┌───────────┐ (JSON Event Stream - uuid-v4, store_id, visitor_id, timestamps)
 │ POST Ingest
 └─────┬─────┘
       ▼
 ┌───────────┐
 │   app/    │ (REST API Backend & Core Logic Layer)
 └─────┬─────┘
       │  (1. FastAPI Endpoint validation via Pydantic)
       │  (2. Unique index DB constraints to enforce double-POST Idempotency)
       │  (3. Temporal POS correlations [T - 5 minutes] for Conversions)
       │  (4. Queue depth, Funnel progression, and Heatmap score normalization)
       ▼
 ┌───────────┐
 │ SQLite DB │ (Optimized transactional indexing on stores and visitor sessions)
 └───────────┘
```

---

## 2. AI-Assisted Decisions

During the engineering design of this system, we collaborated with an AI assistant to evaluate design trade-offs. Below are three key architectural decision boundaries where we inspected AI outputs, critiqued them, and implemented the finalized structures:

### Decision A: Deep Learning OSNet Re-ID vs. HSV Color-Histogram Embeddings
* **AI Recommendation**: The AI initially suggested compiling a PyTorch-based Deep Re-ID model (such as OSNet or ResNet-50 trained on Market-1501) for visitor feature extraction to detect customer re-entries.
* **Critique & Modification**: While PyTorch models offer high accuracy, they require compiled C++ extensions, heavy pip downloads ($>2\text{GB}$ package sizes), and CPU execution yields slow frame rates (under 2 FPS). We overrode the AI's proposal and engineered a custom **3-channel HSV color histogram descriptor** segmented by top (shirt) and bottom (pants) halves. 
* **Outcome**: This lightweight algorithm runs in real-time, features zero external deep learning compilation dependencies, and successfully discriminates between customers based on clothing colors while simultaneously functioning as a staff-uniform classifier.

### Decision B: Ingestion Deduplication: Redis Bloom Filter vs. SQLite Unique Constraint
* **AI Recommendation**: The AI proposed running a separate Redis Docker service using a Bloom Filter or Redis Hash keys to check for event deduplication before SQL insertion.
* **Critique & Modification**: Running Redis increases the operational footprint, complicates the `docker-compose.yml` networking, and poses data loss risks if Redis memory is not persisted. Since the SQLite database is highly performant on primary key indexing, we implemented a native database constraint (`event_id TEXT PRIMARY KEY`) coupled with an `INSERT OR IGNORE` strategy.
* **Outcome**: Perfect idempotency. Duplicate POST batches are ingested safely without 5xx errors or duplicate rows, and the API remains extremely fast and containerized without extra memory storage services.

### Decision C: POS Conversion Correlation Time Windows
* **AI Recommendation**: The AI suggested using a simple database join between POS transaction times and billing exits, assuming visitors leave the counter at the exact moment of sale.
* **Critique & Modification**: In practice, transaction timestamps on cash registers and CCTV clock times are rarely synchronized perfectly, and cashiers often process transactions slightly after a customer enters the queue. We implemented a **5-minute temporal window check prior to the transaction timestamp**.
* **Outcome**: High resilience. If a visitor enters the billing zone any time in the 5 minutes preceding a sale, they are correctly correlated as a converted customer, matching realistic cashier processing speeds.
