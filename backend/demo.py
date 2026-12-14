"""Original, deterministic teaching material. No data from a published paper."""

from io import BytesIO
from itertools import pairwise
from pathlib import Path

from reportlab.lib.colors import HexColor
from reportlab.pdfgen.canvas import Canvas

DEMO_CSV = Path(__file__).resolve().parents[1] / "samples/csv/response-simulated.csv"
TITLE = "Light response of a model sensor"
INK, TEAL, GRAY, GRID = "#152D42", "#007B73", "#485E72", "#DDE6EA"
REFERENCE_MV = (0, 48, 91, 129, 162, 191, 215, 236, 254, 269, 281)


def demo_pdf() -> bytes:
    stream = BytesIO()
    c = Canvas(stream, pagesize=(540, 604), invariant=1)
    c.setAuthor("Paper2Lab")
    c.setTitle(TITLE)
    c.setSubject("Simulated example for software testing")

    def line(x, y, value, size=12, font="Helvetica", color=INK):
        c.setFillColor(HexColor(color))
        c.setFont(font, size)
        c.drawString(x, y, value)

    def frame(page):
        line(40, 566, "PAPER2LAB     /     METHODS NOTE", 10, "Helvetica-Bold", TEAL)
        line(383, 566, "SIMULATED DATA", 10, "Helvetica-Bold", TEAL)
        c.setStrokeColor(HexColor(GRID))
        c.line(40, 551, 500, 551)
        c.line(40, 49, 500, 49)
        line(40, 27, "Synthetic teaching example. No physical measurements.", 10, color=GRAY)
        line(475, 27, f"{page} / 2", 10, "Helvetica-Bold")

    frame(1)
    line(40, 493, TITLE, 29, "Times-Bold")
    line(40, 462, "Paper2Lab   /   An exercise in evidence review", 13, color=GRAY)
    line(40, 395, "01    Purpose", 19, "Times-Bold")
    line(40, 362, "We use a simulated light sensor to compare a reference curve with a")
    line(40, 342, "second series. The fixtures include a deliberate difference between")
    line(40, 322, "the method and figure caption for reviewers to investigate.")
    line(40, 268, "02    Method", 19, "Times-Bold")
    line(40, 236, "The nominal sensor temperature was 23 °C.")
    line(40, 216, "The integration time was 50 ms for each simulated measurement.")
    line(40, 196, "The sensor was positioned at a distance of 10 cm from the source.")
    line(40, 176, "The response was evaluated at eleven equally spaced light levels.")
    line(40, 115, "REVIEW QUESTION", 10, "Helvetica-Bold", TEAL)
    line(40, 93, "Which conditions are explicitly linked to Figure 1?", 14, "Times-Italic")
    c.showPage()

    frame(2)
    line(40, 508, "03    Reference response", 23, "Times-Bold")
    line(40, 478, "The simulated response increases more slowly at higher light levels.")
    line(40, 458, "Each marker represents one value in the reference series.")
    line(82, 412, "Voltage (mV)", 10, "Helvetica-Bold", GRAY)
    c.setLineWidth(0.7)
    for mv in range(0, 301, 50):
        y = 205 + mv * 0.63
        c.line(82, y, 482, y)
        line(55, y - 4, str(mv), 10, color=GRAY)
    for lx in range(0, 501, 100):
        line(78 + lx * 0.8, 185, str(lx), 10, color=GRAY)
    line(234, 161, "Illuminance (lx)", 10, "Helvetica-Bold", GRAY)
    c.setStrokeColor(HexColor(TEAL))
    c.setLineWidth(2)
    coords = [(82 + 40 * i, 205 + value * 0.63) for i, value in enumerate(REFERENCE_MV)]
    for a, b in pairwise(coords):
        c.line(*a, *b)
    c.setFillColor(HexColor("#FFFFFF"))
    for x, y in coords:
        c.circle(x, y, 3.5, fill=1, stroke=1)
    line(
        40,
        112,
        "Figure 1. Simulated response at a sensor temperature of 25 °C.",
        12,
        "Helvetica-Bold",
    )
    line(40, 91, "Integration time was 50 ms. The markers show simulated data only.")
    c.save()
    return stream.getvalue()
