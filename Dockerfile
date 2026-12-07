FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt requirements-api.txt ./
RUN pip install --no-cache-dir -r requirements-api.txt
COPY api.py organizer.py document_search.py ollama_client.py ./
CMD ["uvicorn", "api:app", "--host", "0.0.0.0", "--port", "8000"]
