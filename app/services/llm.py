"""Route travel planning to DeepSeek or a selected local Ollama model."""
import json
import os
import re
import urllib.request
from urllib.parse import urlsplit

from dotenv import load_dotenv
from openai import OpenAI


load_dotenv()

OLLAMA_BASE_URL = os.getenv("OLLAMA_BASE_URL", "http://127.0.0.1:11434").rstrip("/")
LLM_BASE_URL = os.getenv("LLM_BASE_URL", OLLAMA_BASE_URL + "/v1").rstrip("/")
LLM_API_KEY = os.getenv("LLM_API_KEY", "ollama")
DEEPSEEK_API_KEY = os.getenv("DEEPSEEK_API_KEY", "").strip()
_configured_model = os.getenv("LLM_MODEL", "").strip()
if _configured_model in {"deepseek-chat", "deepseek-reasoner", "deepseek-v4-flash"}:
    _configured_model = "deepseek-flash"
DEFAULT_PROVIDER = os.getenv("LLM_PROVIDER", "").strip().lower() or (
    "ollama" if _configured_model and not _configured_model.startswith("deepseek-")
    else "deepseek" if DEEPSEEK_API_KEY else "ollama"
)
if DEFAULT_PROVIDER not in {"deepseek", "ollama"}:
    raise ValueError("LLM_PROVIDER must be 'deepseek' or 'ollama'")
DEFAULT_MODEL = _configured_model or (
    "deepseek-flash" if DEFAULT_PROVIDER == "deepseek" else "qwen3:8b"
)
LLM_TIMEOUT = float(os.getenv("LLM_TIMEOUT", "180"))

client = OpenAI(
    api_key=LLM_API_KEY,
    base_url=LLM_BASE_URL,
    timeout=LLM_TIMEOUT,
)
deepseek_client = (OpenAI(
    api_key=DEEPSEEK_API_KEY,
    base_url="https://api.deepseek.com",
    timeout=LLM_TIMEOUT,
) if DEEPSEEK_API_KEY else None)


def resolve_model(provider=None, model=None):
    """Honor explicit choices and recognize old requests that only supplied a model."""
    name = (model or "").strip()
    service = (provider or "").strip().lower()
    if not service:
        service = "deepseek" if name.startswith("deepseek-") else "ollama" if name else DEFAULT_PROVIDER
    if service not in {"ollama", "deepseek"}:
        raise ValueError("不支持的 AI 服务")
    if not name:
        name = DEFAULT_MODEL if service == DEFAULT_PROVIDER else (
            "deepseek-flash" if service == "deepseek" else "qwen3:8b"
        )
    if service == "deepseek" and name in {"deepseek-chat", "deepseek-reasoner", "deepseek-v4-flash"}:
        name = "deepseek-flash"
    return service, name


def list_available_models(timeout=3):
    """Discover local Ollama models; custom remote services retain their configured default."""
    parsed = urlsplit(OLLAMA_BASE_URL)
    uses_ollama = LLM_BASE_URL in {OLLAMA_BASE_URL, OLLAMA_BASE_URL + "/v1"}
    is_local = (
        uses_ollama
        and parsed.scheme == "http"
        and parsed.hostname in {"localhost", "127.0.0.1", "::1", "host.docker.internal"}
        and parsed.path in {"", "/"}
    )
    if not is_local:
        return [DEFAULT_MODEL]
    with urllib.request.urlopen(OLLAMA_BASE_URL + "/api/tags", timeout=timeout) as response:
        payload = json.loads(response.read(4 * 1024 * 1024).decode("utf-8"))
    models = [item.get("name", "").strip() for item in payload.get("models", [])]
    return sorted((name for name in models if name), key=str.casefold)


def create_chat_completion(messages, model=None, temperature=0.7, provider=None):
    """Call the selected model without adding thinking or token restrictions."""
    service, name = resolve_model(provider, model)
    selected_client = client if service == "ollama" else deepseek_client
    if selected_client is None:
        raise RuntimeError("DeepSeek 尚未配置 API 密钥；请在项目 .env 中设置 DEEPSEEK_API_KEY。")
    return selected_client.chat.completions.create(
        model=name,
        messages=messages,
        temperature=temperature,
    )


def parse_json_response(content):
    """Accept plain JSON, fenced JSON, or JSON following a visible reasoning block."""
    if not isinstance(content, str):
        raise json.JSONDecodeError("模型没有返回文本", "", 0)
    text = re.sub(r"(?is)<(?:think|analysis)\b[^>]*>.*?</(?:think|analysis)>", "", content).strip()
    text = re.sub(r"(?is)^```(?:json)?\s*|\s*```$", "", text).strip()
    start = text.find("{")
    end = text.rfind("}")
    if start < 0 or end < start:
        raise json.JSONDecodeError("模型回复中没有 JSON 对象", text, 0)
    return json.loads(text[start:end + 1])
