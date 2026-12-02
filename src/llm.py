import os, requests, json, re
from config import LLM_ENDPOINTS

def chat(system, user, provider="groq", model="openai/gpt-oss-120b", max_tokens=8000, **extra):
    cfg = LLM_ENDPOINTS[provider]
    headers = {}
    if cfg["key_env"]:
        headers["Authorization"] = f"Bearer {os.environ[cfg['key_env']]}"
    body = {
        "model": model,
        "temperature": 0,
        "max_tokens": max_tokens,
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ],
    }
    body.update(extra)
    r = requests.post(cfg["url"], headers=headers, json=body, timeout=180)
    r.raise_for_status()
    choice = r.json()["choices"][0]
    if choice["finish_reason"] == "length":
        raise RuntimeError("LLM reply was cut off; raise max_tokens")
    return choice["message"]["content"]

def chat_json(system, user, required_keys, **kwargs):
    text = chat(system + "\nReply with a single JSON object and nothing else.", user, **kwargs)
    text = re.sub(r"^```(?:json)?|```$", "", text.strip(), flags=re.MULTILINE).strip()
    data = json.loads(text)
    missing = [k for k in required_keys if k not in data]
    if missing:
        raise ValueError(f"missing keys: {missing}")
    return data