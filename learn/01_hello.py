# /// script
# requires-python = ">=3.10"
# dependencies = ["google-genai>=1.0"]
# ///
"""Lesson 2, step 1: check the API key works and see what one model call returns."""
from pathlib import Path

from google import genai
import sys


ROOT = Path(__file__).resolve().parents[1]                      # learn/ → repo root
key = (ROOT / ".config" / "gemini_api_key").read_text().strip()
client = genai.Client(api_key=key)

print("Gemma models this key can use:")
for m in client.models.list():
    if "gemma" in m.name:
        print("  ", m.name)

reply = client.models.generate_content(
    model="gemma-4-31b-it",
    contents="In one sentence: what is a token in a language model?",
)
print("\nAnswer:", reply.text)
print("\nUsage:", reply.usage_metadata)