"""Optional minimal text request. No desktop data or user files are sent."""
import argparse
import json
import os
import time
import urllib.request
import urllib.error

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--send", action="store_true", help="send one potentially billable test")
    args = parser.parse_args()
    key = os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY")
    if not key:
        print("SKIP: GEMINI_API_KEY / GOOGLE_API_KEY unavailable")
        return 2
    if not args.send:
        print("Key present. Offline check only.")
        return 0
    model = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite")
    if not all(c.isalnum() or c in ".-_" for c in model):
        raise ValueError("Invalid model ID")
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
    payload = {"contents":[{"parts":[{"text":"Reply with exactly OK"}]}]}
    req = urllib.request.Request(url, json.dumps(payload).encode(),
        headers={"x-goog-api-key":key, "Content-Type":"application/json"})
    start = time.perf_counter()
    try:
        with urllib.request.build_opener(NoRedirect()).open(req, timeout=25) as response:
            data = json.load(response)
    except urllib.error.HTTPError as error:
        print("API HTTP status", error.code)
        return 1
    except (OSError, ValueError):
        print("Transport or response error")
        return 1
    parts = (data.get("candidates") or [{}])[0].get("content", {}).get("parts", [])
    ok = any(p.get("text", "").strip() == "OK" for p in parts)
    print("Expected response:", ok, "Elapsed ms:", round(1000*(time.perf_counter()-start)))
    return 0 if ok else 1

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None

if __name__ == "__main__":
    raise SystemExit(main())
