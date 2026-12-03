FROM python:3.12-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

RUN apt-get update && apt-get install -y --no-install-recommends \
    iproute2 \
    iputils-ping \
    openssl \
    procps \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY protocol.py server.py udp_server.py diagnostics.py https_test.py entrypoint.sh /app/
RUN openssl req -x509 -newkey rsa:2048 -nodes -keyout /app/lab-key.pem -out /app/lab-cert.pem -days 3650 -subj '/CN=chatlab.local'

RUN sed -i 's/\r$//' /app/entrypoint.sh && chmod +x /app/entrypoint.sh

EXPOSE 5000/tcp 5001/udp 8090/tcp

ENTRYPOINT ["/app/entrypoint.sh"]
