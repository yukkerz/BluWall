FROM python:3.12-alpine
ARG SERVER_VERSION=dev
RUN adduser -D -u 99 -G users bluwall 2>/dev/null || adduser -D -u 99 bluwall
WORKDIR /app
COPY server.py /app/server.py
COPY static/ /app/static/
# The app itself (BluWall Studio) is NOT in this image. It is read from the bluwall-app share, mounted at /app-web.
ENV BLUWALL_DATA=/data BLUWALL_WEB=/app-web BLUWALL_PORT=8080 BLUWALL_KEEP=300 BLUWALL_MAX_MB=64 BLUWALL_ART_MAX_MB=40 \
    BLUWALL_SERVER_VERSION=${SERVER_VERSION} PYTHONUNBUFFERED=1
LABEL org.opencontainers.image.title="BluWall Studio server" org.opencontainers.image.version="${SERVER_VERSION}" \
      net.unraid.docker.icon="https://raw.githubusercontent.com/yukkerz/BluWall/main/unraid/bluwall-icon.png" \
      net.unraid.docker.webui="http://[IP]:[PORT:8080]/"
VOLUME ["/data", "/app-web"]
EXPOSE 8080
USER 99:100
HEALTHCHECK --interval=60s --timeout=5s CMD wget -qO- http://127.0.0.1:8080/api/health || exit 1
CMD ["python", "/app/server.py"]
