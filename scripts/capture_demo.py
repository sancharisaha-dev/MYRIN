import argparse
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent


def main() -> None:
    parser = argparse.ArgumentParser(description="Capture screenshots of a fictional Twin demo.")
    parser.add_argument("--url", default="http://127.0.0.1:8501")
    parser.add_argument("--chromium", help="Path to an installed Chromium executable.")
    args = parser.parse_args()
    base_url = args.url.rstrip("/")
    output = ROOT / "docs" / "screenshots"

    with sync_playwright() as runtime:
        browser = runtime.chromium.launch(headless=True, executable_path=args.chromium)
        page = browser.new_page(
            viewport={"width": 1440, "height": 1050}, reduced_motion="reduce"
        )

        def open_demo(url: str) -> None:
            page.goto(url)
            page.get_by_text("Fictional demo data", exact=True).wait_for()

        def save(filename: str) -> None:
            output.mkdir(parents=True, exist_ok=True)
            page.screenshot(path=output / filename, full_page=True)

        open_demo(base_url)
        page.get_by_role("heading", name="Your digital twin").wait_for()
        page.get_by_role("textbox", name="Describe a new situation").wait_for()
        save("dashboard.png")

        open_demo(f"{base_url}/?view=evaluation")
        page.get_by_role("heading", name="Evaluation", exact=True).wait_for()
        page.get_by_role(
            "textbox", name="What would you actually think, say, or do?"
        ).wait_for()
        save("evaluation.png")
        browser.close()

    print(f"Saved demo screenshots to {output}")


if __name__ == "__main__":
    main()