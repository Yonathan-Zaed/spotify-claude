"""Turns the Wrapped HTML into a PDF that looks exactly like it does in the browser.

Uses Chromium (via Playwright) and renders one long page at desktop width, so no chart
gets split across pages.
"""
from pathlib import Path

WIDTH = 1100  # px


def html_to_pdf(html_path: Path, pdf_path: Path | None = None) -> Path:
    from playwright.sync_api import sync_playwright

    pdf_path = pdf_path or html_path.with_suffix(".pdf")
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": WIDTH, "height": 900})
        page.emulate_media(media="print", reduced_motion="reduce")
        page.goto(html_path.resolve().as_uri(), wait_until="networkidle", timeout=60_000)
        page.evaluate("document.fonts.ready")
        # Load every Spotify image (the ones further down are lazy-loaded and would never load)
        page.evaluate("document.querySelectorAll('img[loading=lazy]').forEach(i => i.loading = 'eager')")
        try:
            page.wait_for_function("[...document.images].every(i => i.complete)", timeout=30_000)
        except Exception:
            print("Warning: some images did not load in time; generating the PDF anyway.")
        height = page.evaluate("Math.ceil(document.documentElement.scrollHeight)")
        page.pdf(path=str(pdf_path), width=f"{WIDTH}px", height=f"{height + 2}px",
                 print_background=True, margin={"top": "0", "right": "0", "bottom": "0", "left": "0"})
        browser.close()
    print(f"PDF: {pdf_path}")
    return pdf_path


CARD_WIDTH, CARD_SCALE = 400, 3   # 1200 x 2133 px, a bit above Instagram's 1080 x 1920


def share_card_png(html: str) -> bytes:
    """Screenshot of the Wrapped's 9:16 summary card, ready to post as a story."""
    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": CARD_WIDTH + 80, "height": 1000}, device_scale_factor=CARD_SCALE)
        page.emulate_media(reduced_motion="reduce")
        page.set_content(html, wait_until="networkidle", timeout=60_000)
        page.add_style_tag(content=f".share{{width:{CARD_WIDTH}px!important;border-radius:0!important}}")
        page.evaluate("document.fonts.ready")
        page.evaluate("document.querySelectorAll('.share img').forEach(i => i.loading = 'eager')")
        try:
            page.wait_for_function("[...document.querySelectorAll('.share img')].every(i => i.complete)", timeout=20_000)
        except Exception:
            pass
        png = page.locator(".share").screenshot(type="png")
        browser.close()
    return png


if __name__ == "__main__":
    import sys
    html_to_pdf(Path(sys.argv[1]))
