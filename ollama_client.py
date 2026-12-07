"""Ollama의 로컬 생성 및 임베딩 API 클라이언트."""
import json
import os
from urllib.request import Request, urlopen


def ollama_request(endpoint, payload):
    base_url = os.environ.get("OLLAMA_BASE_URL", "http://127.0.0.1:11434").rstrip("/")
    request = Request(
        f"{base_url}/api/{endpoint}",
        data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"},
    )
    with urlopen(request, timeout=120) as response:
        return json.load(response)
