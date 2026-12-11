#!/usr/bin/env python3
"""Generate a synthetic 3-page invoice PDF: two born-digital pages and one
image-only "scanned" page. No real supplier data. Chapter 14 tests and Lab 14.1.
Status: [TESTED-OFFLINE]."""
import io
import sys

from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas


def sample_pdf():
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    c.setFont("Helvetica", 11)
    lines = ["ACME PAPER SUPPLY LLC   INVOICE INV-20931   Date 2026-11-28   Due 2026-12-28",
             "Bill to: CompanyASaaSProd sample tenant t-companyd, Accounts Payable, 1 Example Way",
             "PO 4500017733   Terms Net 30   Currency USD"]
    lines += [f"Line {i:02d}  A4 copy paper, 80 gsm, box of 5 reams   qty 2   unit 41.50   amount 83.00" for i in range(1, 13)]
    for page_lines in (lines, ["Subtotal 996.00  Tax 79.68  Total 1,075.68 USD"] * 6 +
                       ["Remit to: Example Bank, account ending 0000. Thank you for your business."] * 4):
        y = 800
        for ln in page_lines:
            c.drawString(40, y, ln)
            y -= 18
        c.showPage()
    # page 3: no text layer, only vector shapes (stands in for a scanned image)
    for i in range(40):
        c.rect(40 + (i % 8) * 60, 700 - (i // 8) * 40, 50, 20, fill=1)
    c.showPage()
    c.save()
    return buf.getvalue()


if __name__ == "__main__":
    out = sys.argv[1] if len(sys.argv) > 1 else "sample-invoice.pdf"
    open(out, "wb").write(sample_pdf())
    print("wrote", out)
