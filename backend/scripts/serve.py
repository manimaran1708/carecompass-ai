"""Start the CareCompass web server on this computer only.

Run:  .venv\\Scripts\\python backend\\scripts\\serve.py [--port 8000]
Then open http://127.0.0.1:8000/
Binds to 127.0.0.1 (not reachable from other devices). Reads GROQ_API_KEY from .env.
"""
import argparse
import logging
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))


def main() -> None:
    import uvicorn
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8000)
    args = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    uvicorn.run("backend.app.server:app", host="127.0.0.1", port=args.port, server_header=False,
                proxy_headers=False, access_log=False, log_level="info")


if __name__ == "__main__":
    main()
