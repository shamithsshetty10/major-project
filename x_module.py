# twitter_summary_fixed.py
import asyncio
import json
import os
import re
from typing import Optional
from playwright.async_api import async_playwright

# ========== CONFIG ==========
MODE = "likes"   # "likes" or "views"
COOKIES_FILE = "cookies.json"
MAX_POSTS = 15
HEADLESS = False
# ============================

def parse_human_number(s: str) -> int:
    """Convert 35.6K -> 35600, 2M -> 2000000 etc."""
    if not s:
        return 0
    s = s.strip()
    s = s.replace(",", "")
    m = re.match(r"([0-9]+(?:\.[0-9]+)?)([kKmMbB]?)", s)
    if not m:
        return 0
    val = float(m.group(1))
    suffix = m.group(2).lower()
    if suffix == "k":
        val *= 1_000
    elif suffix == "m":
        val *= 1_000_000
    elif suffix == "b":
        val *= 1_000_000_000
    return int(val)

class TwitterSummary:
    def __init__(self, cookies_file=COOKIES_FILE, headless=HEADLESS):
        self.cookies_file = cookies_file
        self.headless = headless
        self.browser = None
        self.context = None

    async def ensure_cookies(self, playwright):
        """Load cookies if available, else ask user to log in manually once."""
        self.browser = await playwright.chromium.launch(headless=self.headless)
        self.context = await self.browser.new_context()

        if os.path.exists(self.cookies_file):
            try:
                with open(self.cookies_file, "r", encoding="utf-8") as f:
                    cookies = json.load(f)
                await self.context.add_cookies(cookies)
                print("[+] Loaded cookies from", self.cookies_file)
                return
            except Exception as e:
                print("[!] Failed to load cookies:", e)

        # no cookies -> ask user to log in
        page = await self.context.new_page()
        print("[!] No cookies found. Please log into X in the opened browser.")
        await page.goto("https://x.com/login")
        input(">>> Press Enter here AFTER you log in...")
        cookies = await self.context.cookies()
        with open(self.cookies_file, "w", encoding="utf-8") as f:
            json.dump(cookies, f, indent=2)
        print("[+] Cookies saved to", self.cookies_file)
        await page.close()

    async def _open_page(self):
        return await self.context.new_page()

    async def get_top_metric(self, search_query: str, metric: str = "likes", max_posts: int = MAX_POSTS) -> int:
        """Search for query and return total likes/views of top posts."""
        page = await self._open_page()
        search_url = f"https://x.com/search?q={search_query}"
        print(f"\n[+] Searching: {search_url}")
        await page.goto(search_url)
        await page.wait_for_selector("article", timeout=15000)

        total = 0
        seen = set()

        while len(seen) < max_posts:
            articles = await page.locator("article").all()
            for art in articles:
                if len(seen) >= max_posts:
                    break
                try:
                    link_el = art.locator("a[href*='/status/']").first
                    href = await link_el.get_attribute("href")
                    if not href or href in seen:
                        continue
                    seen.add(href)

                    raw_metric = ""
                    if metric == "likes":
                        try:
                            raw_metric = await art.locator("button[data-testid='like']").inner_text()
                        except:
                            pass
                    else:  # views
                        try:
                            raw_metric = await art.locator("span:has-text('Views')").first.inner_text()
                        except:
                            pass

                    val = parse_human_number(raw_metric)
                    print(f"[{metric.upper()}] {href} -> raw: '{raw_metric}' -> parsed: {val}")
                    total += val
                except:
                    continue

            if len(seen) < max_posts:
                await page.mouse.wheel(0, 2000)
                await page.wait_for_timeout(1000)

        await page.close()
        print(f"[=] Total {metric} for '{search_query}' (Top {len(seen)} posts): {total}")
        return total

    async def get_community_members(self, community_url: str) -> Optional[str]:
        """Return community members count as raw string like '35.6K'."""
        page = await self._open_page()
        print(f"\n[+] Opening community page: {community_url}")
        await page.goto(community_url)
        await page.wait_for_timeout(2000)

        raw_found = await page.evaluate(
            """() => {
                const nodes = Array.from(document.querySelectorAll('div, span, p, a, strong, h1, h2, h3'));
                for (const n of nodes) {
                    const t = (n.innerText || '').replace(/\\u00A0/g,' ');
                    if (/members/i.test(t) && /[0-9]/.test(t)) return t.trim();
                }
                return null;
            }"""
        )

        if not raw_found:
            print("[!] Could not find members count.")
            await page.close()
            return None

        print(f"[COMMUNITY] Raw matched text:\n{raw_found}\n")

        # Extract number with suffix (keep raw e.g. '35.6K')
        m = re.search(r"([0-9]+(?:\.[0-9]+)?\s*[KkMmBb]?)", raw_found)
        await page.close()
        if not m:
            return None
        return m.group(1).replace(" ", "")

    async def close(self):
        if self.context:
            await self.context.close()
        if self.browser:
            await self.browser.close()

async def main():
    ticker = input("Enter ticker (include $): ").strip() or "$IRYNA"
    ca = input("Enter contract address (CA): ").strip() or "2LsescRjhcxoUwEQLpcsd3Gh6AHUyqEHANDakkoSpump"
    community_link = input("Enter community link (or leave blank): ").strip() or "https://x.com/i/communities/1761182781692850326"

    mode = MODE.lower()
    async with async_playwright() as p:
        ts = TwitterSummary(headless=HEADLESS)
        await ts.ensure_cookies(p)

        ticker_total = await ts.get_top_metric(ticker, metric=mode, max_posts=MAX_POSTS)
        ca_total = await ts.get_top_metric(ca, metric=mode, max_posts=MAX_POSTS)

        members = None
        if community_link:
            members = await ts.get_community_members(community_link)

        metric_label = "Likes" if mode == "likes" else "Views"
        print("\n===== SUMMARY =====")
        print(f"{ticker} {metric_label}: {ticker_total}")
        print(f"CA {metric_label}: {ca_total}")
        if community_link:
            print(f"Community Members: {members if members else 'N/A'}")

        await ts.close()

if __name__ == "__main__":
    asyncio.run(main())
