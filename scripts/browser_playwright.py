"""Portable browser integration checks for CI. pip install playwright first."""

import sys
import tempfile
import threading
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import uvicorn
from playwright.sync_api import sync_playwright

from backend.app.config import Settings
from backend.app.main import create_app


def main():
    with tempfile.TemporaryDirectory() as temp:
        server = uvicorn.Server(
            uvicorn.Config(
                create_app(
                    Settings(database=temp + "/browser.db", origins=("http://127.0.0.1:8099",), api_key="a" * 32)
                ),
                host="127.0.0.1",
                port=8099,
                log_level="error",
            )
        )
        thread = threading.Thread(target=server.run, daemon=True)
        thread.start()
        try:
            with sync_playwright() as p:
                browser = p.chromium.launch()
                page = browser.new_page(viewport={"width": 1440, "height": 1000})
                errors = []
                page.on("pageerror", lambda error: errors.append(str(error)))
                page.goto("http://127.0.0.1:8099", wait_until="networkidle")
                page.get_by_role("heading", name="Sign in to RecallOps AI").wait_for()
                page.locator("#auth-form input").fill("a" * 32)
                page.get_by_role("button", name="Sign in", exact=True).click()
                page.get_by_role("button", name="Load demo workspace").click()
                page.locator("tbody tr").first.wait_for()
                page.locator('a[data-page="incidents"]').click()
                page.get_by_role("button", name="New incident").click()
                page.locator('[name="title"]').fill("Browser database timeout")
                page.locator('[name="service"]').fill("browser-api")
                page.locator('textarea[name="description"]').fill("Database connection pool exhausted after deployment")
                page.get_by_role("button", name="Create incident").click()
                page.get_by_role("button", name="Investigate incident").click()
                page.locator(".analysis-top").wait_for()
                page.locator('[name="root_cause"]').fill("Connection pool pressure across replicas")
                page.locator('[name="resolution"]').fill("Reduced per-replica pool and verified")
                page.get_by_role("button", name="Save outcome").click()
                page.get_by_role("heading", name="Verified outcome", exact=True).wait_for()
                page.locator('a[data-page="compare"]').click()
                page.locator("#compare-incident").select_option("DEMO-1002")
                page.get_by_role("button", name="Run comparison").click()
                page.locator(".compare-grid").wait_for()
                assert page.locator(".compare-grid .evidence").count() > 0
                for route in ("overview", "memories", "history", "analytics", "settings"):
                    page.evaluate("(route) => location.hash = route", route)
                    page.locator("h1").wait_for()
                page.locator('a[data-page="overview"]').click()
                page.get_by_role("button", name="60-second demo").click()
                page.locator(".compare-grid").wait_for()
                page.set_viewport_size({"width": 390, "height": 844})
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
                assert not errors, errors
                browser.close()
                print("Browser workflow passed")
        finally:
            server.should_exit = True
            thread.join(timeout=10)


if __name__ == "__main__":
    main()
