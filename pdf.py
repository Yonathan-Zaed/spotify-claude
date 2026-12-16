"""Convierte el HTML del Wrapped en un PDF que se ve igual que en el navegador.

Usa Chromium (vía Playwright) y arma una sola página larga, del ancho de una pantalla
de compu, para que no se corte ningún gráfico entre páginas.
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
        # Cargar todas las fotos de Spotify (las de abajo están en "lazy" y no cargarían solas)
        page.evaluate("document.querySelectorAll('img[loading=lazy]').forEach(i => i.loading = 'eager')")
        try:
            page.wait_for_function("[...document.images].every(i => i.complete)", timeout=30_000)
        except Exception:
            print("Aviso: algunas fotos no cargaron a tiempo; el PDF sale igual.")
        height = page.evaluate("Math.ceil(document.documentElement.scrollHeight)")
        page.pdf(path=str(pdf_path), width=f"{WIDTH}px", height=f"{height + 2}px",
                 print_background=True, margin={"top": "0", "right": "0", "bottom": "0", "left": "0"})
        browser.close()
    print(f"PDF: {pdf_path}")
    return pdf_path


if __name__ == "__main__":
    import sys
    html_to_pdf(Path(sys.argv[1]))
