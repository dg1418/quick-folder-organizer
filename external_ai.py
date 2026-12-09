"""Gemini client for optional external classification."""
import json
import os
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import quote
from urllib.request import Request, urlopen


def external_classification(system, prompt, count):
    settings = {}
    env_file = Path(__file__).resolve().with_name(".env")
    try:
        lines = env_file.read_text(encoding="utf-8-sig").splitlines()
    except FileNotFoundError:
        lines = []
    for line in lines:
        name, separator, value = line.strip().removeprefix("export ").partition("=")
        if separator and name.strip() in {"AI_API", "AI_MODEL"}:
            value = value.strip()
            if len(value) >= 2 and value[0] == value[-1] and value[0] in "\'\"":
                value = value[1:-1]
            settings[name.strip()] = value

    api_key = (os.environ.get("AI_API") or settings.get("AI_API") or "").strip()
    if not api_key:
        raise ValueError("프로젝트 폴더의 .env에 Gemini API 키를 AI_API로 저장하세요.")

    model = os.environ.get("AI_MODEL") or settings.get("AI_MODEL") or "gemini-3.1-flash-lite"
    data = {
        "systemInstruction": {"parts": [{"text": system}]},
        "contents": [{"role": "user", "parts": [{"text": prompt}]}],
        "generationConfig": {
            "responseMimeType": "application/json",
            "responseJsonSchema": {
                "type": "object",
                "properties": {"assignments": {
                    "type": "array", "minItems": count, "maxItems": count,
                    "items": {
                        "type": "object",
                        "properties": {"id": {"type": "integer"}, "category": {"type": "string"}},
                        "required": ["id", "category"],
                    },
                }},
                "required": ["assignments"],
            },
        },
    }
    request = Request(
        "https://generativelanguage.googleapis.com/v1beta/models/"
        + quote(model.removeprefix("models/"), safe="") + ":generateContent",
        data=json.dumps(data).encode("utf-8"),
        headers={"Content-Type": "application/json", "x-goog-api-key": api_key},
    )
    try:
        with urlopen(request, timeout=120) as response:
            result = json.load(response)
    except HTTPError as error:
        raise ValueError(f"Gemini API 요청 실패 (HTTP {error.code})") from None
    candidates = result.get("candidates") if isinstance(result, dict) else None
    if not candidates:
        raise ValueError("Gemini에서 분류 응답을 받지 못했습니다.")
    parts = candidates[0].get("content", {}).get("parts", [])
    content = "".join(part.get("text", "") for part in parts if not part.get("thought"))
    if not content.strip():
        raise ValueError("Gemini의 분류 응답이 비어 있습니다.")
    return content
