
import pymupdf

from flask import current_app
from weasyprint import HTML


def get_invoice_base_url():
    """
    Resolve the base URL for invoice assets.

    APP_BASE_URL should contain the deployed website URL.
    """

    base_url = current_app.config.get("APP_BASE_URL")

    if base_url:
        return base_url.rstrip("/") + "/"

    return current_app.root_path


def render_invoice_pdf(html_content):
    """
    Convert invoice HTML into PDF bytes.
    """

    if not html_content:
        raise ValueError("Invoice HTML content is required.")

    try:
        pdf_bytes = HTML(
            string=html_content,
            base_url=get_invoice_base_url()
        ).write_pdf()

        if not pdf_bytes:
            raise RuntimeError(
                "PDF generation returned empty data."
            )

        return pdf_bytes

    except Exception:
        current_app.logger.exception(
            "Invoice PDF generation failed."
        )
        raise


def render_invoice_png(pdf_bytes, page_number=0, zoom=2):
    """
    Convert a PDF page into PNG bytes for Telegram.
    """

    if not pdf_bytes:
        raise ValueError("PDF content is required.")

    if zoom <= 0:
        raise ValueError("Zoom must be greater than zero.")

    try:
        with pymupdf.open(
            stream=pdf_bytes,
            filetype="pdf"
        ) as document:

            if document.page_count == 0:
                raise ValueError(
                    "The invoice PDF has no pages."
                )

            if not 0 <= page_number < document.page_count:
                raise ValueError(
                    "Invalid invoice PDF page number."
                )

            page = document.load_page(page_number)

            pixmap = page.get_pixmap(
                matrix=pymupdf.Matrix(zoom, zoom),
                alpha=False
            )

            return pixmap.tobytes("png")

    except Exception:
        current_app.logger.exception(
            "Invoice PNG generation failed."
        )
        raise


def render_invoice_outputs(html_content):
    """
    Generate PDF and PNG from the same invoice PDF.
    """

    pdf_bytes = render_invoice_pdf(html_content)

    png_bytes = render_invoice_png(
        pdf_bytes,
        page_number=0,
        zoom=2
    )

    return {
        "pdf": pdf_bytes,
        "png": png_bytes
    }

