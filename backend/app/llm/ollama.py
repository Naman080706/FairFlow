import base64
import json

import httpx

from app.config import settings


class OllamaAdapter:
    """Local LLM through Ollama. Temperature 0 and JSON output for reproducibility (NFR-7)."""

    def __init__(self, model: str = settings.llm_model, vision: bool = settings.llm_vision):
        self.model, self.vision = model, vision

    def chat_json(self, system: str, user: str, image_png: bytes | None = None) -> dict:
        msg = {"role": "user", "content": user}
        if image_png and self.vision:
            msg["images"] = [base64.b64encode(image_png).decode()]
        r = httpx.post(
            f"{settings.ollama_url}/api/chat",
            json={
                "model": self.model,
                "messages": [{"role": "system", "content": system}, msg],
                "format": "json",
                "stream": False,
                "options": {"temperature": 0},
            },
            timeout=180,
        )
        r.raise_for_status()
        return json.loads(r.json()["message"]["content"])
