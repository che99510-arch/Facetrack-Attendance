FROM python:3.11-slim

# System dependencies for face_recognition (dlib) and OpenCV
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    cmake \
    libopenblas-dev \
    liblapack-dev \
    libx11-dev \
    libgtk-3-dev \
    libboost-python-dev \
    libboost-thread-dev \
    libpq-dev \
    curl \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Install Python dependencies
COPY requirements.txt .
# On Linux gcc/cmake are available so face-recognition builds from source normally.
# Replace the Windows-only dlib-bin line with the real package for Docker.
RUN pip install --no-cache-dir --upgrade pip && \
    sed 's/^dlib-bin$/dlib==19.24.4/' requirements.txt > requirements_docker.txt && \
    sed -i 's/^# face-recognition.*$/face-recognition==1.3.0/' requirements_docker.txt && \
    pip install --no-cache-dir -r requirements_docker.txt

# Copy project
COPY . .

# Create required directories
RUN mkdir -p logs media/students media/snapshots staticfiles

# Collect static files
RUN python manage.py collectstatic --noinput --settings=facetrack.settings.production || true

EXPOSE 8000

CMD ["gunicorn", "facetrack.wsgi:application", "--bind", "0.0.0.0:8000", "--workers", "4", "--timeout", "120"]
