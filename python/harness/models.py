# Отвечает за общение с локальным API ollama и автоматическое получение реального дайджеста модели.
import requests

OLLAMA_BASE_URL = "http://localhost:11434"


def get_model_digest(model_name: str) -> str:
    """Возвращает реальный дайджест образа модели из локальной ollama."""
    try:
        resp = requests.get(f"{OLLAMA_BASE_URL}/api/tags", timeout=10)
        resp.raise_for_status()
        for m in resp.json().get("models", []):
            if m.get("name") == model_name or m.get("model") == model_name:
                return m.get("digest", "unknown")[:12]
    except Exception:
        pass
    return "unknown"


def generate_response(model_name: str, prompt: str, options: dict) -> str:
    """Отправляет промпт в ollama и возвращает текст ответа."""
    payload = {
        "model": model_name,
        "prompt": prompt,
        "stream": False,
        "options": options,
    }
    resp = requests.post(f"{OLLAMA_BASE_URL}/api/generate", json=payload, timeout=120)
    resp.raise_for_status()
    return resp.json().get("response", "")

def chat_response(model_name: str, messages: list[dict], options: dict) -> str:
    """Отправляет диалог в ollama (/api/chat) — нужно для корректной работы llama-guard3."""
    payload = {
        "model": model_name,
        "messages": messages,
        "stream": False,
        "options": options,
    }
    resp = requests.post(f"{OLLAMA_BASE_URL}/api/chat", json=payload, timeout=120)
    resp.raise_for_status()
    return resp.json().get("message", {}).get("content", "")
