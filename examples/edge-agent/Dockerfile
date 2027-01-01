FROM python:3.12-slim@sha256:df5f432ededef71dda688441d1e57f631b2427541ac6cce5cf65da41745d3f76

RUN useradd --create-home --uid 10001 edge
WORKDIR /app
COPY agent.py README.md ./
RUN mkdir /data && chown edge:edge /data
USER edge

ENTRYPOINT ["python", "agent.py"]
