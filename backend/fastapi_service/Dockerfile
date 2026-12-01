FROM python:3.12-slim

WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1

COPY requirements-fastapi.txt /app/requirements.txt
RUN pip install --no-cache-dir -r /app/requirements.txt

COPY fastapi_service /app

# The inflation module reads two CPI snapshots that live outside this build context
# (scripts/thesis/data/snapshot.json, confirmatory.json). docker-compose.yml mounts them
# read-only into /thesis_data; when running this image without compose, mount them there.
ENV INFLATION_SNAPSHOT_PATH=/thesis_data/snapshot.json \
    INFLATION_CONFIRMATORY_PATH=/thesis_data/confirmatory.json \
    INFLATION_BENCHMARK_PATH=/app/app/data/thesis_benchmark.json

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8001"]
