"""Builds test documents in memory so no binary fixtures are committed."""

import io

import docx
import pymupdf


def make_pdf(page_texts: list[str]) -> bytes:
    document = pymupdf.open()
    for page_text in page_texts:
        page = document.new_page()
        if page_text:
            page.insert_text((72, 72), page_text, fontsize=12)
    data = document.tobytes()
    document.close()
    return data


def make_image_only_pdf() -> bytes:
    """Simulates a scanned PDF: a page with graphics and no text layer."""
    document = pymupdf.open()
    page = document.new_page()
    page.draw_rect(pymupdf.Rect(50, 50, 300, 300), color=(0, 0, 0), fill=(0.5, 0.5, 0.5))
    data = document.tobytes()
    document.close()
    return data


def make_encrypted_pdf() -> bytes:
    document = pymupdf.open()
    document.new_page().insert_text((72, 72), "Confidential terms")
    data = document.tobytes(encryption=pymupdf.PDF_ENCRYPT_AES_256, user_pw="secret", owner_pw="owner-secret")
    document.close()
    return data


def make_docx() -> bytes:
    document = docx.Document()
    document.add_heading("Service Agreement", level=1)
    document.add_paragraph("1. The Provider shall deliver the services described in Annex A.")
    document.add_paragraph("2. يلتزم الطرف الثاني بسداد المستحقات خلال ثلاثين يوماً.")
    table = document.add_table(rows=2, cols=2)
    table.cell(0, 0).text = "Fee"
    table.cell(0, 1).text = "USD 5,000"
    table.cell(1, 0).text = "Term"
    table.cell(1, 1).text = "12 months"
    document.add_paragraph("3. This Agreement renews automatically.")
    buffer = io.BytesIO()
    document.save(buffer)
    return buffer.getvalue()
