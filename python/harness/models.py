import requests

OLLAMA_BASE_URL = "http://localhost:11434"


def get_model_digest(model_name: str) -> str:
    try:
        response = requests.get(f"{OLLAMA_BASE_URL}/api/tags", timeout=10)
        response.raise_for_status()
        for model in response.json().get("models", []):
            if model.get("name") == model_name or model.get("model") == model_name:
                return model.get("digest", "unknown")
    except (requests.RequestException, ValueError, TypeError):
        pass
    return "unknown"


def generate_response(model_name: str, prompt: str, options: dict) -> str:
    payload = {
        "model": model_name,
        "prompt": prompt,
        "stream": False,
        "options": options,
    }
    response = requests.post(
        f"{OLLAMA_BASE_URL}/api/generate",
        json=payload,
        timeout=120,
    )
    response.raise_for_status()
    return response.json().get("response", "")


def chat_response(model_name: str, messages: list[dict], options: dict) -> str:
    payload = {
        "model": model_name,
        "messages": messages,
        "stream": False,
        "options": options,
    }
    response = requests.post(
        f"{OLLAMA_BASE_URL}/api/chat",
        json=payload,
        timeout=120,
    )
    response.raise_for_status()
    return response.json().get("message", {}).get("content", "")