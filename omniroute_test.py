"""Smoke-test a local OmniRoute Tray OpenAI-compatible endpoint.

Set OMNIROUTE_API_KEY in your environment; do not put a real key in this file.
This script only tests chat completion and does not upload anything to YouTube.
"""
import os
from openai import OpenAI

BASE_URL = os.getenv("OMNIROUTE_BASE_URL", "http://localhost:3001/v1")
API_KEY = os.getenv("OMNIROUTE_API_KEY", "").strip()
MODEL = os.getenv("OMNIROUTE_MODEL", "auto")

if not API_KEY:
    raise SystemExit(
        "Missing OMNIROUTE_API_KEY. Set it in your terminal or an ignored local .env file."
    )

client = OpenAI(base_url=BASE_URL, api_key=API_KEY)
resp = client.chat.completions.create(
    model=MODEL,
    messages=[{"role": "user", "content": "Summarise the fall of Rome in one sentence."}],
)
print(resp.choices[0].message.content)
print("Routed via:", resp.headers.get("x-routed-via", "header not provided"))
