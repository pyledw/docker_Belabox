FROM joshfryup/rtmp-fallback:latest

ENV DEBIAN_FRONTEND=noninteractive

# Install dependencies including ffmpeg and build tools for srtla
RUN apt-get update && \
    apt-get install -y -qq \
    python3 \
    python3-pip \
    ffmpeg \
    git \
    build-essential \
    zlib1g-dev \
    libssl-dev \
    nginx \
    libnginx-mod-rtmp && \
    rm -rf /var/lib/apt/lists/*

# Build srtla
RUN git clone https://github.com/BELABOX/srtla.git /tmp/srtla && \
    cd /tmp/srtla && \
    make && \
    cp srtla_rec /usr/local/bin/ && \
    rm -rf /tmp/srtla

WORKDIR /app

# Install python requirements
COPY requirements.txt .
RUN pip3 install --no-cache-dir --break-system-packages -r requirements.txt

# Copy the rest of the app
COPY . .

# Expose ports
EXPOSE 8080/tcp
EXPOSE 1935/tcp
EXPOSE 5000/udp
EXPOSE 7000/udp

# Run the flask app
ENTRYPOINT []
CMD ["python3", "app.py"]
