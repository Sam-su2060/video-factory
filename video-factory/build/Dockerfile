FROM node:20-bullseye

# Install Python and FFmpeg
RUN apt-get update && apt-get install -y \
    python3 \
    python3-pip \
    python3-venv \
    ffmpeg \
    libnspr4 \
    libnss3 \
    libatk1.0-0 \
    libatk-bridge2.0-0 \
    libcups2 \
    libatspi2.0-0 \
    libxcomposite1 \
    libxdamage1 \
    libxrandr2 \
    libgbm1 \
    libgtk-3-0 \
    libxss1 \
    libxtst6 \
    libxshmfence1 \
    libx11-xcb1 \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Setup Python Virtual Environment
ENV VIRTUAL_ENV=/opt/venv
RUN python3 -m venv $VIRTUAL_ENV
ENV PATH="$VIRTUAL_ENV/bin:$PATH"

# Install Python dependencies
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy Remotion project and install Node dependencies
COPY remotion ./remotion
RUN cd remotion && npm ci \
    && npm install --save-exact @remotion/noise@4.0.424 @remotion/shapes@4.0.424 @remotion/paths@4.0.424 @remotion/transitions@4.0.424 @remotion/google-fonts@4.0.424 lucide-react@1.14.0 \
    && npx remotion browser ensure \
    && npm cache clean --force \
    && rm -rf /root/.npm

# Copy server code
COPY server.py .

EXPOSE 50090
CMD ["uvicorn", "server:app", "--host", "0.0.0.0", "--port", "50090"]
