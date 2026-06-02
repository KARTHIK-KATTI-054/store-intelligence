FROM python:3.10-slim

WORKDIR /app

# Install system dependencies for OpenCV
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    libgl1-mesa-glx \
    libglib2.0-0 \
    curl \
    && rm -rf /var/lib/apt/lists/*

# Copy requirements
COPY requirements.txt .

# Create fallback empty requirements file if not exists and install
RUN pip install --no-cache-dir fastapi uvicorn pydantic requests numpy opencv-python-headless pytest pytest-cov

# Copy application code
COPY . .

# Initialize DB during build
RUN python -c "from app.ingestion import init_db; init_db()"

EXPOSE 8000

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
