FROM node:24-trixie@sha256:5ffe5257ec2b129ff7cd44198959ffcd67fd4db2360a0c19208d38efb1fe93ce

# Install Python, patched Debian Trixie FFmpeg (CVE-2026-8461 fix >=7.1.5),
# local Tesseract English OCR, and Remotion Chromium headless dependencies.
RUN apt-get update && apt-get install -y --no-install-recommends \
    ca-certificates \
    python3 \
    python3-pip \
    python3-venv \
    ffmpeg \
    tesseract-ocr \
    tesseract-ocr-eng \
    libnspr4 \
    libnss3 \
    libatk1.0-0t64 \
    libatk-bridge2.0-0t64 \
    libcups2t64 \
    libatspi2.0-0t64 \
    libasound2t64 \
    libxcomposite1 \
    libxdamage1 \
    libxrandr2 \
    libgbm1 \
    libgtk-3-0t64 \
    libxss1 \
    libxtst6 \
    libxshmfence1 \
    libx11-xcb1 \
    && rm -rf /var/lib/apt/lists/*

# Enforce the CVE-2026-8461 release floor at build time.
COPY build/check-ffmpeg-security.py /app/build/check-ffmpeg-security.py
RUN python3 /app/build/check-ffmpeg-security.py

WORKDIR /app

# Setup Python Virtual Environment
ENV VIRTUAL_ENV=/opt/venv
RUN python3 -m venv $VIRTUAL_ENV
ENV PATH="$VIRTUAL_ENV/bin:$PATH"

# Install Python dependencies from binary wheels with verified hashes
COPY requirements.lock /app/requirements.lock
RUN pip install --no-cache-dir --only-binary=:all: --require-hashes -r /app/requirements.lock

# Copy Remotion manifests and install pinned Node dependencies
COPY remotion/package.json remotion/package-lock.json /app/remotion/
RUN cd /app/remotion && npm ci --no-audit --no-fund --ignore-scripts
COPY build/ensure-browser.cjs /app/build/ensure-browser.cjs
WORKDIR /app/remotion
RUN node /app/build/ensure-browser.cjs
COPY remotion/ /app/remotion/
RUN cd /app/remotion && npm run typecheck

# Copy server code and offline evidence worker
COPY app/ /app/
COPY capture/ /app/capture/
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1
RUN mkdir -p /app/data /tmp/opencode && python -c "from video_factory.server import app; assert app"

EXPOSE 50090
CMD ["uvicorn", "server:app", "--host", "0.0.0.0", "--port", "50090"]
