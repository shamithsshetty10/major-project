import requests
import time
from collections import deque

# Rate limiting setup: max 60 calls per minute
last_calls = deque(maxlen=60)

def _throttle():
    """Internal: sleep if we’ve already done 60 calls in the last 60 seconds."""
    now = time.time()
    if len(last_calls) >= 60 and now - last_calls[0] < 60:
        time.sleep(60 - (now - last_calls[0]) + 0.1)

def fetch_latest_tokens():
    """Fetch latest Solana tokens from Dexscreener (returns a list of token dicts)."""
    _throttle()
    try:
        resp = requests.get(
            "https://api.dexscreener.com/token-profiles/latest/v1",
            headers={"Accept": "*/*"},
            params={"chainId": "solana"}
        )
        resp.raise_for_status()
        data = resp.json()
        last_calls.append(time.time())

        # Dexscreener returns a list here
        return [tok for tok in data if tok.get("chainId") == "solana"]
    except Exception as e:
        print(f"Dexscreener error: {e}")
        return []

def fetch_token_details(token_address):
    """
    Fetch details for one token.
    Handles both list-and-dict responses from Dexscreener and returns the first pair or {}.
    """
    _throttle()
    try:
        resp = requests.get(
            f"https://api.dexscreener.com/tokens/v1/solana/{token_address}",
            headers={"Accept": "*/*"}
        )
        resp.raise_for_status()
        data = resp.json()
        last_calls.append(time.time())

        # If API returned a list of pairs directly, use that; otherwise look for "pairs" key
        if isinstance(data, list):
            pairs = data
        else:
            pairs = data.get("pairs", [])

        if isinstance(pairs, list) and pairs:
            return pairs[0]
        else:
            return {}
    except Exception as e:
        print(f"Dexscreener details error: {e}")
        return {}
