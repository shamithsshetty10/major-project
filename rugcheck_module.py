import requests
import time
from collections import deque

# Replace with your Rugcheck JWT token
JWT_TOKEN ="eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJleHAiOjE3NDg4NzkxMzAsImlkIjoiSGtZRG1KMzNTeXVrRlpBVGExa0JnTFR3bkhzNVdYd3VUWkRISE5xZ2hGUmkifQ.LCjCKU-XCb5DVOSxnTZFkEJ_QthV5lAheYX4kNb240w"

_last_rugcheck = deque(maxlen=4)

def _throttle_rugcheck():
    now = time.time()
    if len(_last_rugcheck) == _last_rugcheck.maxlen and now - _last_rugcheck[0] < 1:
        sleep_for = 1 - (now - _last_rugcheck[0])
        time.sleep(sleep_for + 0.05)

def fetch_rugcheck_report(token_mint: str) -> dict:
    """
    Fetch token security report from Rugcheck.
    
    Returns a dict on success, or {} on failure / unexpected response shape.
    Rate-limited to 4 calls per second.
    """
    _throttle_rugcheck()
    try:
        url = f"https://api.rugcheck.xyz/v1/tokens/{token_mint}/report"
        headers = {"Authorization": f"Bearer {JWT_TOKEN}"}
        resp = requests.get(url, headers=headers, timeout=15)
        resp.raise_for_status()

        report = resp.json()
        _last_rugcheck.append(time.time())

        # Ensure we got a dict (not a list or some other shape)
        if not isinstance(report, dict):
            print(
                f"Rugcheck error: unexpected response type "
                f"{type(report).__name__}, expected dict. "
                "Returning empty report."
            )
            return {}

        return report

    except Exception as e:
        print(f"Rugcheck error: {e}")
        return {}
