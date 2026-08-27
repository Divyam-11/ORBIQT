from pathlib import Path
from textwrap import wrap

from PIL import Image
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.utils import ImageReader, simpleSplit
from reportlab.pdfgen.canvas import Canvas


ROOT = Path(__file__).resolve().parents[2]
SCREENSHOTS = ROOT / "tmp" / "pdfs" / "ui-guide-screenshots"
CROPS = ROOT / "tmp" / "pdfs" / "ui-guide-crops"
OUTPUT = ROOT / "output" / "pdf" / "orbiqt-ui-walkthrough.pdf"
CROPS.mkdir(parents=True, exist_ok=True)
OUTPUT.parent.mkdir(parents=True, exist_ok=True)

PAGE_W, PAGE_H = landscape(A4)
MARGIN = 36

BG = colors.HexColor("#0b0f0e")
PANEL = colors.HexColor("#131816")
PANEL_ALT = colors.HexColor("#171c1a")
TEXT = colors.HexColor("#f2f2ed")
MUTED = colors.HexColor("#a7aaa1")
FAINT = colors.HexColor("#73786f")
ORANGE = colors.HexColor("#ff8a1f")
GREEN = colors.HexColor("#73e69c")
BLUE = colors.HexColor("#92bbff")
LINE = colors.HexColor("#2b322e")


def crop_image(name: str, ymax: int, x0: int = 0, xmax: int = 2510) -> Path:
    source = SCREENSHOTS / name
    key = f"{source.stem}-{x0}-{xmax}-{ymax}.png"
    target = CROPS / key
    if not target.exists():
        with Image.open(source) as image:
            right = min(xmax, image.width)
            bottom = min(ymax, image.height)
            left = min(x0, right - 1)
            image.crop((left, 0, right, bottom)).save(target, format="PNG")
    return target


def fit_image(canvas: Canvas, image_path: Path, x: float, y: float, width: float, height: float) -> None:
    with Image.open(image_path) as image:
        iw, ih = image.size
    scale = min(width / iw, height / ih)
    draw_w = iw * scale
    draw_h = ih * scale
    draw_x = x + (width - draw_w) / 2
    draw_y = y + (height - draw_h) / 2
    canvas.setStrokeColor(LINE)
    canvas.setLineWidth(0.8)
    canvas.roundRect(x, y, width, height, 8, stroke=1, fill=0)
    canvas.drawImage(ImageReader(str(image_path)), draw_x, draw_y, draw_w, draw_h, mask="auto")


def paragraph(canvas: Canvas, text: str, x: float, y: float, width: float, font: str = "Helvetica", size: float = 10,
              leading: float | None = None, color=TEXT, max_lines: int | None = None) -> float:
    leading = leading or size * 1.35
    canvas.setFont(font, size)
    canvas.setFillColor(color)
    lines = []
    for part in text.split("\n"):
        if not part:
            lines.append("")
        else:
            lines.extend(simpleSplit(part, font, size, width))
    if max_lines is not None:
        lines = lines[:max_lines]
    cursor = y
    for line in lines:
        canvas.drawString(x, cursor, line)
        cursor -= leading
    return cursor


def bullet_list(canvas: Canvas, items: list[str], x: float, y: float, width: float, color=TEXT, size: float = 9.5,
                leading: float = 13) -> float:
    cursor = y
    for item in items:
        canvas.setFillColor(ORANGE)
        canvas.circle(x + 3, cursor + 3, 2, stroke=0, fill=1)
        cursor = paragraph(canvas, item, x + 13, cursor, width - 13, size=size, leading=leading, color=color)
        cursor -= 4
    return cursor


def rounded_panel(canvas: Canvas, x: float, y: float, width: float, height: float, fill=PANEL, stroke=LINE) -> None:
    canvas.setFillColor(fill)
    canvas.setStrokeColor(stroke)
    canvas.setLineWidth(0.8)
    canvas.roundRect(x, y, width, height, 10, stroke=1, fill=1)


def header(canvas: Canvas, page_num: int) -> None:
    canvas.setFillColor(ORANGE)
    canvas.circle(MARGIN - 10, PAGE_H - 27, 3, stroke=0, fill=1)
    canvas.setFillColor(TEXT)
    canvas.setFont("Helvetica-Bold", 8)
    canvas.drawString(MARGIN, PAGE_H - 30, "ORBIQT / UI WALKTHROUGH")
    canvas.setFillColor(FAINT)
    canvas.setFont("Helvetica", 8)
    canvas.drawRightString(PAGE_W - MARGIN, PAGE_H - 30, f"page {page_num}")
    canvas.setStrokeColor(LINE)
    canvas.line(MARGIN, PAGE_H - 43, PAGE_W - MARGIN, PAGE_H - 43)


def footer(canvas: Canvas) -> None:
    canvas.setStrokeColor(LINE)
    canvas.line(MARGIN, 28, PAGE_W - MARGIN, 28)
    canvas.setFillColor(FAINT)
    canvas.setFont("Helvetica", 7.5)
    canvas.drawString(MARGIN, 16, "Captured from the local ORBIQT frontend and backend on 22 Aug 2026.")
    canvas.drawRightString(PAGE_W - MARGIN, 16, "http://localhost:3000")


def page_title(canvas: Canvas, eyebrow: str, title: str, subtitle: str = "") -> None:
    canvas.setFillColor(ORANGE)
    canvas.setFont("Helvetica-Bold", 8)
    canvas.drawString(MARGIN, PAGE_H - 70, eyebrow.upper())
    canvas.setFillColor(TEXT)
    canvas.setFont("Helvetica-Bold", 27)
    canvas.drawString(MARGIN, PAGE_H - 105, title)
    if subtitle:
        paragraph(canvas, subtitle, MARGIN, PAGE_H - 126, PAGE_W - 2 * MARGIN, size=10.5, leading=14, color=MUTED,
                  max_lines=2)


def draw_step_card(canvas: Canvas, number: str, title: str, body: str, x: float, y: float, width: float, height: float,
                   accent=ORANGE) -> None:
    rounded_panel(canvas, x, y, width, height, fill=PANEL)
    canvas.setFillColor(accent)
    canvas.setFont("Helvetica-Bold", 9)
    canvas.drawString(x + 16, y + height - 24, number)
    canvas.setFillColor(TEXT)
    canvas.setFont("Helvetica-Bold", 12)
    paragraph(canvas, title, x + 16, y + height - 46, width - 32, font="Helvetica-Bold", size=10.5, leading=12, color=TEXT, max_lines=2)
    paragraph(canvas, body, x + 16, y + height - 73, width - 32, size=8.5, leading=11, color=MUTED, max_lines=3)


def workflow_page(canvas: Canvas, page_num: int, title: str, route: str, action: str, watch: str, meaning: str,
                  before_file: str, after_file: str, before_label: str = "BEFORE", after_label: str = "AFTER CLICK",
                  crop_y: int = 1900) -> None:
    canvas.setFillColor(BG)
    canvas.rect(0, 0, PAGE_W, PAGE_H, stroke=0, fill=1)
    header(canvas, page_num)
    page_title(canvas, "Workflow", title, f"Open {route}. {watch}")

    image_y = 178
    image_h = 250
    gap = 14
    image_w = (PAGE_W - 2 * MARGIN - gap) / 2
    before_x = MARGIN
    after_x = MARGIN + image_w + gap
    before = crop_image(before_file, crop_y)
    after = crop_image(after_file, crop_y)

    canvas.setFillColor(FAINT)
    canvas.setFont("Helvetica-Bold", 8)
    canvas.drawString(before_x, image_y + image_h + 10, before_label)
    canvas.drawString(after_x, image_y + image_h + 10, after_label)
    fit_image(canvas, before, before_x, image_y, image_w, image_h)
    fit_image(canvas, after, after_x, image_y, image_w, image_h)

    card_y = 68
    card_h = 100
    card_w = (PAGE_W - 2 * MARGIN - 2 * gap) / 3
    draw_step_card(canvas, "01 / CLICK", action, "Use the visible primary control in the input or empty-state panel.",
                   MARGIN, card_y, card_w, card_h, ORANGE)
    draw_step_card(canvas, "02 / WATCH", "Successful state", watch, MARGIN + card_w + gap, card_y, card_w, card_h, GREEN)
    draw_step_card(canvas, "03 / READ", "Interpret the result", meaning, MARGIN + 2 * (card_w + gap), card_y, card_w, card_h, BLUE)
    footer(canvas)
    canvas.showPage()


def build() -> None:
    canvas = Canvas(str(OUTPUT), pagesize=(PAGE_W, PAGE_H), pageCompression=1)
    canvas.setTitle("ORBIQT UI Walkthrough")
    page = 1

    # Cover page.
    canvas.setFillColor(BG)
    canvas.rect(0, 0, PAGE_W, PAGE_H, stroke=0, fill=1)
    header(canvas, page)
    canvas.setFillColor(ORANGE)
    canvas.setFont("Helvetica-Bold", 9)
    canvas.drawString(MARGIN, PAGE_H - 78, "OPERATOR GUIDE")
    canvas.setFillColor(TEXT)
    canvas.setFont("Helvetica-Bold", 34)
    canvas.drawString(MARGIN, PAGE_H - 122, "ORBIQT UI walkthrough")
    paragraph(canvas, "A click-by-click guide to the local satellite intelligence workspace. Each workflow shows the idle screen, the button to press, and the resulting state.",
              MARGIN, PAGE_H - 148, 430, size=11, leading=15, color=MUTED)
    canvas.setFillColor(GREEN)
    canvas.setFont("Helvetica-Bold", 9)
    canvas.drawString(MARGIN, PAGE_H - 207, "START HERE")
    bullet_list(canvas, [
        "Open http://localhost:3000 after the frontend and backend are running.",
        "Use the nav bar to move between CPSS, Tracker, Analytics, Simulator, Payloads, AI Logs, and Validation.",
        "Run Tracker or Analytics first when you want a shared pass result for the downstream views.",
    ], MARGIN, PAGE_H - 226, 430, size=9.5)
    home = crop_image("home.png", 1320)
    fit_image(canvas, home, 480, 117, 326, 350)
    canvas.setFillColor(FAINT)
    canvas.setFont("Helvetica", 8)
    canvas.drawString(480, 102, "Landing page and primary navigation")
    canvas.setFillColor(ORANGE)
    canvas.setFont("Helvetica-Bold", 9)
    canvas.drawString(MARGIN, 91, "Typical path: Tracker -> Analytics -> Simulator -> Payloads -> AI Logs")
    footer(canvas)
    canvas.showPage()
    page += 1

    # Quick path page.
    canvas.setFillColor(BG)
    canvas.rect(0, 0, PAGE_W, PAGE_H, stroke=0, fill=1)
    header(canvas, page)
    page_title(canvas, "Quick path", "Run one decision end to end.", "The app shares the calculated pass across the operational views, so you can inspect the same decision from multiple angles.")
    card_y = 270
    card_h = 150
    gap = 12
    card_w = (PAGE_W - 2 * MARGIN - 4 * gap) / 5
    steps = [
        ("01", "Tracker", "Calculate next pass", "Loads the next usable contact and payload windows."),
        ("02", "Analytics", "Run analysis", "Ranks minutes, computes SHAP, and writes the explanation."),
        ("03", "Simulator", "Apply and simulate", "Replays the scored pass minute by minute."),
        ("04", "Payloads", "Calculate windows", "Compares fixed-duration payload optima and overlap."),
        ("05", "AI Logs", "Inspect", "Audits stored SHAP receipts, narrative status, and latency."),
    ]
    for index, (number, title, action, body) in enumerate(steps):
        x = MARGIN + index * (card_w + gap)
        rounded_panel(canvas, x, card_y, card_w, card_h, fill=PANEL)
        canvas.setFillColor(ORANGE if index < 4 else GREEN)
        canvas.setFont("Helvetica-Bold", 9)
        canvas.drawString(x + 14, card_y + card_h - 23, number)
        canvas.setFillColor(TEXT)
        canvas.setFont("Helvetica-Bold", 12)
        canvas.drawString(x + 14, card_y + card_h - 49, title)
        canvas.setFillColor(ORANGE)
        canvas.setFont("Helvetica-Bold", 8.5)
        paragraph(canvas, action, x + 14, card_y + card_h - 70, card_w - 28, font="Helvetica-Bold", size=8.5, leading=11, color=ORANGE)
        paragraph(canvas, body, x + 14, card_y + card_h - 99, card_w - 28, size=8.5, leading=11, color=MUTED)
        if index < 4:
            canvas.setFillColor(FAINT)
            canvas.setFont("Helvetica-Bold", 15)
            canvas.drawString(x + card_w + 2, card_y + card_h / 2 - 4, ">")
    rounded_panel(canvas, MARGIN, 80, PAGE_W - 2 * MARGIN, 128, fill=PANEL_ALT)
    canvas.setFillColor(GREEN)
    canvas.setFont("Helvetica-Bold", 9)
    canvas.drawString(MARGIN + 18, 183, "WHEN A RUN IS COMPLETE")
    bullet_list(canvas, [
        "Green or ready states mean the numeric result is available in the page.",
        "The Gemini narrative is supporting context generated from the SHAP receipt. It does not replace the numeric rank or change the selected minute.",
        "If Gemini is unavailable, the numeric receipt still remains auditable in Analytics and AI Logs.",
    ], MARGIN + 18, 163, PAGE_W - 2 * MARGIN - 36, size=9.5)
    footer(canvas)
    canvas.showPage()
    page += 1

    workflows = [
        {
            "title": "Run CPSS on the fleet",
            "route": "/cpss",
            "action": "Start scheduling run",
            "watch": "The page changes from Ready to a live fleet run with a step counter, run totals, gate activity, and spacecraft decisions.",
            "meaning": "CPSS keeps semantic value, channel quality, and coordination as separate gates. A downlink opens only when the gates jointly support it.",
            "before": "cpss-before.png",
            "after": "cpss-after-click.png",
        },
        {
            "title": "Calculate the next pass",
            "route": "/tracker",
            "action": "Calculate next pass",
            "watch": "The empty Next Contact panel becomes Pass model ready and shows the UTC span, best minute, payload windows, and activity log.",
            "meaning": "This is the quickest way to create the shared pass result used by Analytics, Simulator, and Payloads.",
            "before": "tracker-before.png",
            "after": "tracker-after.png",
        },
        {
            "title": "Explain a pass decision",
            "route": "/analytics",
            "action": "Run analysis",
            "watch": "A pass profile, best-minute metadata, payload windows, SHAP feature contributions, and a Gemini narrative appear below the input panel.",
            "meaning": "Use the SHAP receipt for the numeric audit. The Gemini text explains the receipt in plain language; it is not the ranker itself.",
            "before": "analytics-before.png",
            "after": "analytics-after.png",
        },
        {
            "title": "Replay the scored pass",
            "route": "/simulator",
            "action": "Apply and simulate",
            "watch": "Playback controls appear with Restart, Previous, Play, Next, speed, a minute slider, and the SNR/rank charts.",
            "meaning": "The simulator is a replay of the already scored pass. Scrub the playhead to see geometry, weather, SNR, and ordinal rank together.",
            "before": "simulator-before.png",
            "after": "simulator-after.png",
        },
        {
            "title": "Compare payload windows",
            "route": "/payloads",
            "action": "Calculate windows",
            "watch": "The page returns one independent optimum for each fixed payload duration, then shows the conflict timeline and comparison table.",
            "meaning": "Window score is summed within a duration. Mean rank per minute is the cross-payload comparison; select Set as preferred to carry one choice forward.",
            "before": "payloads-before.png",
            "after": "payloads-after.png",
        },
        {
            "title": "Replay blind-test evidence",
            "route": "/validation",
            "action": "Draw random blind-test pass, or enter an ID and press Replay",
            "watch": "The result shows the evidence split, top-minute error, SNR opportunity gap, and the historical measured-SNR versus model-rank replay.",
            "meaning": "Blue measured SNR is historical ground truth. Orange model rank is an ordinal score. Compare which minute wins, not whether the two numeric scales match.",
            "before": "validation-before.png",
            "after": "validation-after.png",
        },
    ]
    for item in workflows:
        workflow_page(canvas, page, item["title"], item["route"], item["action"], item["watch"], item["meaning"], item["before"], item["after"])
        page += 1

    # AI Logs audit page.
    canvas.setFillColor(BG)
    canvas.rect(0, 0, PAGE_W, PAGE_H, stroke=0, fill=1)
    header(canvas, page)
    page_title(canvas, "Audit trail", "Inspect the stored explanation.", "After an Analytics run, open AI Logs from the navigation bar. Select the newest history item to review the stored decision.")
    logs = crop_image("ai-logs.png", 1500)
    fit_image(canvas, logs, 40, 100, 760, 330)
    canvas.setFillColor(FAINT)
    canvas.setFont("Helvetica", 8)
    canvas.drawString(40, 91, "AI Logs after an Analytics run: history, selected decision, rank, payload windows, and narrative status.")
    rounded_panel(canvas, 40, 42, 760, 45, fill=PANEL_ALT)
    canvas.setFillColor(GREEN)
    canvas.setFont("Helvetica-Bold", 8.5)
    canvas.drawString(56, 69, "CHECK THESE FIELDS")
    paragraph(canvas, "Narrative received means Gemini text was stored. Narrative failed or skipped means the numeric SHAP receipt still exists, but no narrative is available for that run.", 190, 69, 590, size=8.5, leading=11, color=MUTED, max_lines=2)
    footer(canvas)
    canvas.showPage()
    page += 1

    # Model-reading notes page.
    canvas.setFillColor(BG)
    canvas.rect(0, 0, PAGE_W, PAGE_H, stroke=0, fill=1)
    header(canvas, page)
    page_title(canvas, "Read the numbers", "Why the score and SNR look different.", "The UI intentionally keeps physical link evidence and model-ranking evidence on separate scales.")
    notes = [
        ("Measured SNR", "Pass Analytics and the Simulator use a link-budget estimate from geometry, slant range, frequency, EIRP, station G/T, and weather or atmospheric inputs. It is the modeled physical signal estimate for the scored pass."),
        ("Model rank", "The ranker is trained to order minutes within a pass. Its output is ordinal and unbounded: it is not dB, not a probability, and not meant to equal SNR numerically."),
        ("Validation", "The validation page compares the actual best measured-SNR minute with the predicted highest-rank minute. The SNR opportunity gap is the physical cost of choosing the wrong minute."),
        ("Gemini", "The Gemini explanation is generated from the SHAP receipt after the numeric decision. It explains why the ranker selected the minute but does not override the rank, SNR, or payload choice."),
    ]
    y = 390
    for index, (title, body) in enumerate(notes):
        x = MARGIN if index % 2 == 0 else PAGE_W / 2 + 4
        row = index // 2
        y = 300 - row * 170
        rounded_panel(canvas, x, y, PAGE_W / 2 - MARGIN - 12, 132, fill=PANEL)
        canvas.setFillColor(ORANGE if index in (0, 2) else GREEN)
        canvas.setFont("Helvetica-Bold", 12)
        canvas.drawString(x + 16, y + 101, title)
        paragraph(canvas, body, x + 16, y + 78, PAGE_W / 2 - MARGIN - 44, size=9.2, leading=12.5, color=MUTED)
    rounded_panel(canvas, MARGIN, 56, PAGE_W - 2 * MARGIN, 58, fill=PANEL_ALT)
    canvas.setFillColor(BLUE)
    canvas.setFont("Helvetica-Bold", 9)
    canvas.drawString(MARGIN + 16, 91, "RULE OF THUMB")
    paragraph(canvas, "Use SNR to understand physical link quality; use rank to choose the best minute within this pass; use SHAP and Gemini to explain that choice.", MARGIN + 130, 91, PAGE_W - 2 * MARGIN - 150, size=9.5, leading=12, color=TEXT)
    footer(canvas)
    canvas.showPage()

    canvas.save()
    print(OUTPUT)


if __name__ == "__main__":
    build()
