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


def make_tricky_docx() -> bytes:
    """Content python-docx's simple API misses: header/footer, tracked changes, content control, nested table."""
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn

    def run(text: str, tag: str = "w:t"):
        r = OxmlElement("w:r")
        t = OxmlElement(tag)
        t.text = text
        r.append(t)
        return r

    document = docx.Document()
    document.sections[0].header.paragraphs[0].text = "HEADER Contract No. 2027-114"
    document.sections[0].footer.paragraphs[0].text = "FOOTER Confidential"
    paragraph = document.add_paragraph("The fee is ")
    inserted = OxmlElement("w:ins")
    inserted.set(qn("w:id"), "1")
    inserted.set(qn("w:author"), "a")
    inserted.append(run("USD 9,000 per month"))
    paragraph._p.append(inserted)
    deleted = OxmlElement("w:del")
    deleted.set(qn("w:id"), "2")
    deleted.set(qn("w:author"), "a")
    deleted.append(run("DELETED-TEXT", "w:delText"))
    paragraph._p.append(deleted)

    control = OxmlElement("w:sdt")
    content = OxmlElement("w:sdtContent")
    inner = OxmlElement("w:p")
    inner.append(run("Governing law: laws of the Kingdom"))
    content.append(inner)
    control.append(content)
    document.element.body.insert(len(document.element.body) - 1, control)

    nested = document.add_table(rows=1, cols=1).cell(0, 0).add_table(rows=1, cols=2)
    nested.cell(0, 0).text = "Penalty"
    nested.cell(0, 1).text = "SAR 500 per day"
    buffer = io.BytesIO()
    document.save(buffer)
    return buffer.getvalue()
