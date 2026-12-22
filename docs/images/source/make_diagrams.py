"""Draws the README diagrams as SVG (diagrams as code).

Run:  python docs/images/source/make_diagrams.py
Then open each .svg in a browser and save a screenshot as docs/images/<name>.png (1.5x scale,
skipping the empty top 55 px),
or convert it with any SVG-to-PNG tool. Edit the boxes and arrows below to change a diagram.
"""
import sys
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from svgkit import *

# ======================= 1. PROCESS FLOW (swimlanes) =======================
s = SVG(1840, 750)
# (no title: the README heading names the diagram)
s.lane(20, 70, 1800, 170, "Customer", "#fbfdfc", GREEN)
s.lane(20, 240, 1800, 240, "SupportPilot", BLUE_BG, BLUE)
s.lane(20, 480, 1800, 250, "Support team", "#fbfdfc", "#7a6a3a")

# customer lane
s.pill(140, 155, 150, 46, "Opens SupportPilot")
s.box(300, 155, 130, 60, ["Signs in", "password check"])
s.box(470, 155, 150, 60, ["Asks a question"])
s.box(1150, 155, 200, 70, ["Gets a reply", "the answer with its source,", "or \"a colleague will reply\""])
s.diamond(1390, 155, 190, 118, ["Anything else?", "(after 6 s quiet)"])
s.box(1600, 155, 160, 60, ["Thank-you message", "memory saved"])
s.pill(1755, 155, 110, 46, "Signs out")
s.arrow([(215, 155), (233, 155)])
s.arrow([(365, 155), (393, 155)])
s.arrow([(1250, 155), (1293, 155)])
s.arrow([(1485, 155), (1518, 155)], label="no", label_at=(1502, 138))
s.arrow([(1680, 155), (1698, 155)])
s.arrow([(1390, 96), (1390, 84), (470, 84), (470, 123)], label="yes: ask again", label_at=(930, 84))

# SupportPilot lane
s.box(470, 320, 200, 64, ["Loads customer memory", "preferences · open tickets"], fill="#fff", stroke=BLUE)
s.box(690, 320, 200, 64, ["AI agent decides", "LLM router: Groq, Gemini backup"], fill="#fff", stroke=BLUE)
s.box(690, 420, 220, 56, ["Looks things up", "orders · policy search (pgvector)"], fill="#fff", stroke=BLUE)
s.diamond(920, 320, 170, 120, ["Answer check:", "every fact backed", "by the data?"])
s.box(1215, 320, 190, 70, ["Creates a ticket", "urgency · mood ·", "AI draft reply"], fill="#fff", stroke=BLUE)
s.arrow([(470, 185), (470, 286)])
s.arrow([(570, 320), (588, 320)])
s.arrow([(690, 352), (690, 390)], both=True, label="up to 5 steps", label_at=(702, 371), label_anchor="start")
s.arrow([(790, 320), (833, 320)])
s.arrow([(920, 260), (920, 212), (1100, 212), (1100, 192)], label="yes: send the answer", label_at=(1005, 212))
s.arrow([(1005, 320), (1118, 320)], label="no / needs a person", label_at=(1062, 296))
s.arrow([(1215, 285), (1215, 192)], label="\"a colleague will reply\"", label_at=(1215, 245))

# Support team lane
s.pill(985, 580, 170, 46, "Colleague signs in")
s.box(1215, 580, 190, 64, ["Review queue", "most urgent first"])
s.diamond(1425, 580, 190, 118, ["Approve, edit", "or reject?"])
s.pill(1700, 580, 200, 46, "Reply sent to customer")
s.box(1425, 690, 250, 44, ["Stays open for a manual reply"])
s.arrow([(1215, 355), (1215, 546)], dashed=True, label="ticket appears in the queue", label_at=(1215, 512))
s.arrow([(1070, 580), (1118, 580)])
s.arrow([(1310, 580), (1328, 580)])
s.arrow([(1520, 580), (1598, 580)], label="approve / edit", label_at=(1559, 560))
s.arrow([(1425, 639), (1425, 666)], label="reject", label_at=(1437, 652), label_anchor="start")
open(HERE / "process-flow.svg", "w").write(s.render())

# ======================= 2. ARCHITECTURE =======================
a = SVG(1480, 610)
# (no title: the README heading names the diagram)
for x, label in [(130, "People"), (380, "Interfaces"), (695, "Core"), (1030, "AI models"), (1310, "Data")]:
    a.add(f'<text x="{x}" y="82" text-anchor="middle" font-family="{FONT}" font-size="12" font-weight="700" '
          f'letter-spacing="1.5" fill="{MUTED}">{label.upper()}</text>')

for y, lines in [(180, ["Customer"]), (255, ["Support team"]), (380, ["Other systems"]), (500, ["Staff AI assistant", "Claude, Cursor…"])]:
    a.box(130, y, 150, 52 if len(lines) == 1 else 60, lines, fill=GREEN_BG, stroke=GREEN, r=26)

a.box(380, 215, 170, 64, ["Web app", "Streamlit · sign-in"])
a.box(380, 380, 170, 64, ["REST API", "FastAPI · JWT tokens"])
a.box(380, 500, 170, 64, ["MCP server", "staff tools · least privilege"])

a.group(530, 135, 330, 355, "Message pipeline", "#f7faff", BLUE)
steps = [(205, ["1 · Customer memory", "preferences · open tickets"]),
         (280, ["2 · Agent loop", "calls tools, max. 5 steps"]),
         (355, ["3 · Answer check", "every fact vs. the evidence"]),
         (430, ["4 · Ticket triage", "category · urgency · draft reply"])]
for y, lines in steps:
    a.box(695, y, 260, 54, lines, stroke=BLUE)
for (y1, _), (y2, _) in zip(steps, steps[1:]):
    a.arrow([(695, y1 + 27), (695, y2 - 29)])

a.group(930, 135, 200, 175, "", "#fbfaf4", GOLD)
a.box(1030, 180, 170, 56, ["LLM router", "timeouts · retries · fallback"], stroke=GOLD)
a.box(980, 272, 80, 40, ["Groq"], stroke=GOLD, size=13)
a.box(1080, 272, 80, 40, ["Gemini"], stroke=GOLD, size=13, dash="5 4")
a.arrow([(1010, 208), (985, 250)])
a.arrow([(1050, 208), (1075, 250)], dashed=True)

a.box(1310, 340, 250, 120, ["PostgreSQL + pgvector", "orders · tickets", "customer memories", "policy index (embeddings)"], stroke=INK)
a.box(1310, 530, 230, 56, ["Policy documents", "chunked and embedded"], fill="#fafafa", stroke=LINE)

a.arrow([(205, 186), (293, 205)])
a.arrow([(205, 250), (293, 226)])
a.arrow([(205, 380), (293, 380)])
a.arrow([(205, 500), (293, 500)])
a.arrow([(465, 215), (528, 215)])
a.arrow([(465, 380), (528, 380)])
a.arrow([(860, 205), (943, 185)], label="prompts", label_at=(902, 178))
a.arrow([(860, 345), (1183, 345)], label="tools · tickets · memory", label_at=(1040, 345))
a.arrow([(465, 500), (1130, 500), (1130, 375), (1183, 375)], label="same tools, staff role", label_at=(800, 500))
a.arrow([(380, 183), (380, 104), (1310, 104), (1310, 278)], dashed=True, label="review queue", label_at=(850, 104))
a.arrow([(1310, 502), (1310, 402)], label="ingest", label_at=(1338, 452), label_anchor="start")
open(HERE / "architecture.svg", "w").write(a.render())
print("written")
