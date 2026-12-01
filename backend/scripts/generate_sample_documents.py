from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

from app.demo_data import (
    DEMO_ADDRESS,
    DEMO_APPLICANT_EMAIL,
    DEMO_APPLICANT_NAME,
    DEMO_DATE_OF_BIRTH,
    DEMO_DOCUMENTS,
)


OUTPUT_DIR = Path(__file__).resolve().parents[1] / "sample_documents"


def main() -> None:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    for document in DEMO_DOCUMENTS:
        path = OUTPUT_DIR / document["filename"]
        pdf = canvas.Canvas(str(path), pagesize=A4)
        width, height = A4

        pdf.setFillColor(colors.HexColor("#17243a"))
        pdf.rect(0, height - 90, width, 90, fill=1, stroke=0)
        pdf.setFillColor(colors.white)
        pdf.setFont("Helvetica-Bold", 17)
        pdf.drawString(48, height - 48, "SYNTHETIC SAMPLE")
        pdf.setFont("Helvetica", 9)
        pdf.drawString(48, height - 66, "NOT A VALID GOVERNMENT OR FINANCIAL DOCUMENT")

        pdf.setFillColor(colors.HexColor("#25334a"))
        pdf.setFont("Helvetica-Bold", 14)
        pdf.drawString(48, height - 130, document["title"])
        pdf.setFont("Helvetica", 11)
        details = [
            f"Applicant Name: {DEMO_APPLICANT_NAME}",
            f"Date of Birth: {DEMO_DATE_OF_BIRTH}",
            f"Address: {DEMO_ADDRESS}",
            f"Email: {DEMO_APPLICANT_EMAIL}",
            f"{document['identifier_label']}: {document['identifier']}",
        ]
        y = height - 165
        for detail in details:
            pdf.drawString(48, y, detail)
            y -= 25

        pdf.setStrokeColor(colors.HexColor("#dce2ed"))
        pdf.line(48, 105, width - 48, 105)
        pdf.setFillColor(colors.HexColor("#9a4f38"))
        pdf.setFont("Helvetica-Bold", 10)
        pdf.drawString(48, 82, "FOR SOFTWARE TESTING ONLY")
        pdf.setFillColor(colors.HexColor("#737e90"))
        pdf.setFont("Helvetica", 9)
        pdf.drawString(48, 64, "All names, addresses, dates, and identifiers above are fictional placeholders.")
        pdf.save()


if __name__ == "__main__":
    main()
