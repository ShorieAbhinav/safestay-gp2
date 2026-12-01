import os, requests
from config import LLM_ENDPOINTS

def chat(system, user, provider="groq", model="openai/gpt-oss-120b"):
    cfg = LLM_ENDPOINTS[provider]
    headers = {}
    if cfg["key_env"]:
        headers["Authorization"] = f"Bearer {os.environ[cfg['key_env']]}"
    body = {
        "model": model,
        "temperature": 0,
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ],
    }
    r = requests.post(cfg["url"], headers=headers, json=body, timeout=120)
    r.raise_for_status()
    return r.json()["choices"][0]["message"]["content"]