"""Check that the configured Groq model is available to this API key.
Prints model IDs only; never prints the key.

Run:  .venv\\Scripts\\python backend\\scripts\\check_groq.py
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from backend.app.config import groq_settings  # noqa: E402


def main() -> int:
    s = groq_settings()
    if not s.configured:
        print("GROQ_API_KEY is not set in .env. Add it, then run this again.")
        return 1
    from groq import Groq
    try:
        models = sorted(m.id for m in Groq(api_key=s.api_key, timeout=s.timeout_s).models.list().data)
    except Exception as e:  # report the type only, never request details that could echo headers
        print(f"Could not list models: {type(e).__name__}")
        return 1
    ok = s.model in models
    print(f"Configured model: {s.model} -> {'AVAILABLE' if ok else 'NOT AVAILABLE'}")
    print("gpt-oss models visible to this key:", ", ".join(m for m in models if "gpt-oss" in m) or "none")
    return 0 if ok else 2


if __name__ == "__main__":
    raise SystemExit(main())
