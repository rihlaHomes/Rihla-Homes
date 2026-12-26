FROM python:3.11-slim

WORKDIR /app

COPY api/requirements.txt ./api/requirements.txt
COPY extract/requirements.txt ./extract/requirements.txt
RUN pip install --no-cache-dir -r api/requirements.txt -r extract/requirements.txt

COPY api ./api
COPY extract ./extract
COPY data ./data
COPY webapp ./webapp

RUN python -m api.load_data data/clean/listings_clean.csv

EXPOSE 8000
CMD ["sh", "-c", "uvicorn api.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
