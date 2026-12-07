from __future__ import annotations

import random
import time
from playwright.sync_api import BrowserContext, Page, sync_playwright
from config import BROWSER_DATA_DIR, HEADLESS, LINKEDIN_BASE_URL


def human_delay(min_sec: float = 1.2, max_sec: float = 3.0) -> None:
    time.sleep(random.uniform(min_sec, max_sec))


class LinkedInSession:
    """Manages a persistent Chromium browser context for LinkedIn."""

    def __init__(self, headless: bool = HEADLESS) -> None:
        self.headless = headless
        self._pw = None
        self.context: BrowserContext | None = None
        self.page: Page | None = None

    def __enter__(self) -> "LinkedInSession":
        BROWSER_DATA_DIR.mkdir(parents=True, exist_ok=True)
        self._pw = sync_playwright().start()
        self.context = self._pw.chromium.launch_persistent_context(
            user_data_dir=str(BROWSER_DATA_DIR),
            headless=self.headless,
            viewport={"width": 1366, "height": 860},
            args=["--disable-blink-features=AutomationControlled"],
        )
        self.page = self.context.pages[0] if self.context.pages else self.context.new_page()
        self.page.set_default_timeout(15000)
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        if self.context:
            self.context.close()
        if self._pw:
            self._pw.stop()

    def ensure_logged_in(self) -> Page:
        assert self.page is not None
        self.page.goto(f"{LINKEDIN_BASE_URL}/feed/", wait_until="domcontentloaded")
        human_delay(2.0, 3.5)

        if self._is_logged_in():
            return self.page

        print("\n[LOGIN REQUIRED] Please log in to LinkedIn in the opened browser window.")
        print("Complete any 2FA/checkpoint if prompted. Waiting up to 180 seconds...")
        self.page.goto(f"{LINKEDIN_BASE_URL}/login", wait_until="domcontentloaded")

        deadline = time.time() + 180
        while time.time() < deadline:
            if self._is_logged_in():
                print("[LOGIN OK] LinkedIn session saved to .browser_profile/")
                human_delay(1.5, 2.5)
                return self.page
            time.sleep(2.0)

        raise TimeoutError("Timed out waiting for LinkedIn login.")

    def _is_logged_in(self) -> bool:
        assert self.page is not None
        assert self.context is not None
        url = self.page.url.lower()
        if any(seg in url for seg in ["/login", "/uas/login", "/checkpoint", "/authwall"]):
            return False

        # Most reliable check: LinkedIn sets the 'li_at' auth cookie once logged in
        try:
            cookies = self.context.cookies("https://www.linkedin.com")
            if any(c.get("name") == "li_at" and c.get("value") for c in cookies):
                return True
        except Exception:
            pass

        return (
            self.page.locator(
                "nav.global-nav, input[aria-label*='Search'], "
                "input[placeholder*='Search'], input.search-global-typeahead__input"
            ).count() > 0
            or "/feed" in url
            or "/jobs" in url
        )
