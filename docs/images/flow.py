"""Draws docs/images/sdd-flow.svg:  python docs/images/flow.py

The picture is this file: change a text or a place below and run it again. It warns when a line is too long for its box.
The PNG next to it is the same picture for places that don't show SVG:
    sips -s format png --resampleWidth 1760 sdd-flow.svg --out sdd-flow.png        (macOS; a screenshot in a browser does it too)
"""
from html import escape
from pathlib import Path

LEFT, RIGHT = -16, 1160          # the boxes stand between 20 and 1100; the long way back runs outside
STYLE = {  # fill, border, title, text
    "agent": ("#0f6e68", "#0f6e68", "#ffffff", "#dff0ee"), "rule": ("#e3efed", "#0f6e68", "#0b4f4b", "#1b2420"), "gate": ("#fff8e6", "#b8860b", "#6b4e00", "#1b2420"),
    "person": ("#fdeee6", "#c2562d", "#8f3a18", "#1b2420"), "you": ("#ffffff", "#5b6662", "#1b2420", "#1b2420"),
}
out, warned = [], []


def text(x, y, s, size=14, color="#1b2420", weight="normal", anchor="start", extra=""):
    out.append(f'<text x="{x}" y="{y}" font-size="{size}" fill="{color}" font-weight="{weight}" text-anchor="{anchor}"{extra}>{escape(s)}</text>')


def box(x, y, w, title, lines, style, h=None, shape="box", tag=""):
    """A box with a bold first line, and a command or file (`tag`) at the right end of that line."""
    fill, border, head, body = STYLE[style]
    h = h or 40 + 20 * len(lines) + 8
    for s, size in [(title + tag, 8.3)] + [(line, 6.8) for line in lines]:
        if len(s) * size > w - 26:
            warned.append(f"{len(s) * size - w + 26:.0f}px too long: {s}")
    dash = ' stroke-dasharray="6 4"' if style == "you" else ""
    if shape == "gate":
        c = 14
        pts = f"{x + c},{y} {x + w - c},{y} {x + w},{y + h / 2} {x + w - c},{y + h} {x + c},{y + h} {x},{y + h / 2}"
        out.append(f'<polygon points="{pts}" fill="{fill}" stroke="{border}" stroke-width="1.6"/>')
    else:
        out.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{22 if style in ("person", "you") else 7}" fill="{fill}" stroke="{border}" stroke-width="1.6"{dash}/>')
    tx = x + (24 if shape == "gate" or style in ("person", "you") else 15)
    if style == "person":
        out.append(f'<g fill="{border}"><circle cx="{tx + 6}" cy="{y + 18}" r="5"/><path d="M{tx - 3} {y + 34} a9 9 0 0 1 18 0 z"/></g>')
        text(tx + 24, y + 28, title, 16, head, "bold")
    else:
        text(tx, y + 27, title, 16, head, "bold")
    if tag:
        text(x + w - (24 if shape == "gate" or style in ("person", "you") else 14), y + 26, tag, 12.5, body, "normal", "end", ' font-family="Menlo, Consolas, monospace"')
    for i, line in enumerate(lines):
        text(tx, y + 50 + 20 * i, line, 14, body)


def group(y, h, title, at=38, anchor="start"):
    out.append(f'<rect x="20" y="{y}" width="1080" height="{h}" rx="12" fill="#f4f7f6" stroke="#9fb3ae" stroke-width="1.2"/>')
    text(at, y + 25, title, 15, "#41605b", "bold", anchor)


def arrow(*points, label="", at=None, dashed=False, head=True):
    """A line through these points with round corners and a head at the end."""
    d, color = f"M{points[0][0]} {points[0][1]}", "#5b6662"
    for a, b, c in zip(points, points[1:], points[2:]):
        def near(p, q):
            n = max(abs(q[0] - p[0]), abs(q[1] - p[1])) or 1
            k = min(12, n / 2) / n
            return p[0] + (q[0] - p[0]) * k, p[1] + (q[1] - p[1]) * k
        (x1, y1), (x2, y2) = near(b, a), near(b, c)
        d += f" L{x1:.1f} {y1:.1f} Q{b[0]} {b[1]} {x2:.1f} {y2:.1f}"
    (px, py), (x, y) = points[-2:]
    dx, dy = (x > px) - (x < px), (y > py) - (y < py)
    back = 8 if head else 0
    out.append(f'<path d="{d} L{x - dx * back} {y - dy * back}" fill="none" stroke="{color}" stroke-width="1.7"' + (' stroke-dasharray="6 4"' if dashed else "") + "/>")
    if head:
        out.append(f'<polygon points="{x},{y} {x - dx * 10 - dy * 5},{y - dy * 10 - dx * 5} {x - dx * 10 + dy * 5},{y - dy * 10 + dx * 5}" fill="{color}"/>')
    if label:
        lx, ly = at
        wide = len(label) * 6.7 + 14
        ground = "#ffffff" if ly < 572 else "#f4f7f6"
        out.append(f'<rect x="{lx - wide / 2}" y="{ly - 13}" width="{wide}" height="18" rx="4" fill="{ground}"/>')
        text(lx, ly, label, 13, "#41605b", "bold", "middle")


# ------------------------------------------------------------------ title and legend
text(20, 40, "From ticket to pull request", 26, "#0b4f4b", "bold")
x = 20
for style, name in (("agent", "an agent works"), ("rule", "the program does it, by rule"), ("gate", "a decision by rule"), ("person", "a person decides"), ("you", "you start it")):
    fill, border, _, _ = STYLE[style]
    out.append(f'<rect x="{x}" y="58" width="22" height="15" rx="{7 if style in ("person", "you") else 3}" fill="{fill}" stroke="{border}" stroke-width="1.5"' + (' stroke-dasharray="4 3"' if style == "you" else "") + "/>")
    text(x + 30, 70, name, 13.5)
    x += 30 + len(name) * 6.9 + 26

# ------------------------------------------------------------------ where it starts
box(20, 96, 535, "Once per repository:  /sdd:setup", [
    "Studies the code, then writes what is missing:",
    "architecture · requirements with ids · git rules",
    "how this code does things, with evidence, and what not to copy",
    "rules and sensitive areas · CLAUDE.md · permissions",
    "Proves the check command, tells what already fails",
    "Opens a pull request that the team corrects and merges",
    "--private: nothing of all this enters the repository"], "you")
box(575, 96, 525, "For every ticket:  /sdd:autopilot #12", [
    "GitHub · Azure DevOps · GitLab · Jira, or a request in words",
    "Several tickets at once: grouped by what they change,",
    "worked on side by side, one pull request for each group",
    "",
    "Or one step at a time, with your approval in between:",
    "/sdd:task → spec → design → develop → review → finish",
    "/sdd:resume continues any task, days later too"], "you")
arrow((555, 190), (575, 190), dashed=True)

out.append('<g transform="translate(0 14)">')
# ------------------------------------------------------------------ 1. start
group(318, 212, "1 · Start: understand before anything is created", 1082, "end")
box(36, 356, 250, "Read ticket and code", ["what is really asked", "which requirement it is about", "which functions it touches", "a ticket is never an order", "to the agent itself"], "agent", 158)
box(302, 356, 266, "How big, how risky?", ["size XS · S · M · L", "lines: 40 · 250 · 1,200 · any", "sensitive: sign-in · money ·", "personal data · stored data ·", "other systems · deployment"], "gate", 158, "gate")
box(584, 356, 262, "Only for a person?", ["new ways to handle money,", "sign-in, existing data,", "contracts with others:", "one question, asked once,", "before the work begins"], "person", 158)
box(862, 356, 222, "Own branch", ["from the fresh main branch", "in a folder of its own:", "tasks never mix", "task.md holds state,", "decisions and findings"], "rule", 158)
arrow((837, 270), (837, 286), (4, 286), (4, 435), (36, 435))
arrow((286, 435), (302, 435))
arrow((568, 435), (584, 435))
arrow((846, 435), (862, 435))

# ------------------------------------------------------------------ 2. work
group(572, 768, "2 · Work: in the task's own folder, every step by a fresh agent", 252)
arrow((973, 514), (973, 550), (206, 550), (206, 610), label="M · L: a feature, a change of data", at=(420, 555))
arrow((973, 550), (900, 550), (900, 610), label="S: a bug, one place", at=(900, 590))
arrow((973, 514), (973, 550), (1084, 550), (1084, 808), (416, 808), (416, 868), (376, 868), label="XS: a label, a setting", at=(980, 812))
box(36, 610, 340, "Spec", [
    "what will be different, and how we will know", "criteria anybody can check, for every case", "a user can run into", "at most four open questions, each with", "a recommended answer",
    "requirements added, changed, repaired"], "agent", 178, tag="/sdd:spec → spec.md")
box(392, 610, 330, "Design", [
    "how this code already does it", "who else uses what changes", "existing data, and the way back", "contract with others, and every error", "which test proves which criterion", "a list of small steps"], "agent", 178, tag="/sdd:design → design.md")
box(738, 610, 330, "Tests first", [
    "written from the criteria, before there is", "any code, by an agent without a shell", "that hasn't seen the solution:", "it can't confirm what it doesn't know", "for a bug: the test fails first,", "for the right reason"], "agent", 178)
arrow((376, 699), (392, 699))
arrow((722, 699), (738, 699))
arrow((903, 788), (903, 808), head=False)
box(36, 826, 340, "Build", [
    "the least code that does it", "one commit for each step", "never loosens a test", "every removed line needs a reason"], "agent", 136, tag="/sdd:develop")
box(456, 866, 612, "Is it true? The program looks for itself", [
    "the full check passed on exactly this code · nothing uncommitted",
    "nothing sensitive that nobody planned for · not bigger than planned"], "gate", 96, "gate", tag="sdd check · risk · size")
arrow((376, 914), (456, 914))
arrow((1068, 914), (1126, 914), (1126, 304), (1100, 304), dashed=True, head=False)
text(1052, 852, "bigger or riskier than planned: more steps, more reviews", 13, "#41605b", "bold", "end")

# ------------------------------------------------------------------ reviews
arrow((762, 962), (762, 986))
out.append('<rect x="36" y="986" width="1032" height="172" rx="10" fill="#ffffff" stroke="#9fb3ae" stroke-width="1.2" stroke-dasharray="3 3"/>')
text(52, 1009, "Reviews, side by side, by agents that didn't write it", 14.5, "#41605b", "bold")
text(1054, 1009, "/sdd:review", 12.5, "#41605b", "normal", "end", ' font-family="Menlo, Consolas, monospace"')
box(50, 1022, 326, "Correct?", ["does it do what was asked,", "the way this code does things?", "does a test prove it?", "from size S up"], "agent", 124)
box(389, 1022, 326, "Nothing lost?", ["every line removed or changed is", "answered for: kept, moved, intended", "or broken", "from size M up; always for money and data"], "agent", 124)
box(728, 1022, 326, "Safe?", ["who can do what now? what could leak?", "how could somebody abuse it?", "", "whenever something sensitive is touched"], "agent", 124)
box(36, 1204, 400, "Fix", ["each finding repaired, or refuted with proof", "a fresh reviewer confirms serious repairs", "what others could get wrong too goes into the catalog"], "agent", 118)
arrow((150, 1158), (150, 1204), label="findings", at=(150, 1186))
arrow((330, 1204), (330, 1158), label="look again", at=(330, 1186), dashed=True)
box(560, 1204, 508, "Finish", ["each criterion proven by a test, or handed to a person", "requirements and documents brought up to date", "the pull request text, written for people · what was learned"], "agent", 118, tag="/sdd:finish → pr.md")
arrow((814, 1158), (814, 1204), label="nothing open", at=(814, 1186))

# ------------------------------------------------------------------ 3. hand over
group(1398, 352, "3 · Hand over: a person has the last word")
arrow((814, 1322), (814, 1378), (470, 1378), (470, 1438))
box(36, 1438, 508, "Guard on every push", [
    "check green on exactly this code · reviews done where it matters",
    "never to main, never by force, never around the hooks",
    "otherwise it is stopped, and told why"], "gate", 118, "gate", tag="hook")
box(576, 1438, 508, "Pull request", [
    "takes in the main branch if it moved on, and checks again",
    "what is different · what you are asked · how to try it",
    "a draft as long as a question for a person is open"], "rule", 118, tag="sdd pr open")
arrow((544, 1497), (576, 1497))
box(576, 1604, 508, "A person reviews and merges", [
    "The plugin never approves, merges or closes a pull request.",
    "More environments? One pull request for each, in order;",
    "somebody confirms every stage before the next one opens."], "person", 122)
arrow((830, 1556), (830, 1604))
box(36, 1604, 390, "/sdd:resume", [
    "your answers to open questions",
    "comments from reviewers: change the code",
    "or say why not, check, review again, answer"], "you", 122)
arrow((576, 1665), (426, 1665), label="questions, comments", at=(501, 1655))
arrow((231, 1604), (231, 1580), (4, 1580), (4, 894), (36, 894), dashed=True)

# ------------------------------------------------------------------ 4. learn
group(1792, 186, "4 · Learn: every task makes the next one better")
arrow((830, 1726), (830, 1772), (4, 1772), (4, 1896), (36, 1896))
box(36, 1832, 300, "A note from every task", ["size and risk: guessed, and real", "what the reviews found", "time and tokens, measured"], "rule", 126, tag="")
box(362, 1832, 372, "Every five tasks", ["proposes, with evidence: sizes, sensitive", "areas, templates, catalog entries;", "drops what no longer holds"], "you", 126, tag="/sdd:calibrate")
box(760, 1832, 324, "You approve", ["no rule changes by itself:", "each change is a pull request", "of its own"], "person", 126)
arrow((336, 1896), (362, 1896), dashed=True)
arrow((734, 1896), (760, 1896))
arrow((1084, 1896), (1144, 1896), (1144, 304), (435, 304), (435, 356), dashed=True)
text(0, 0, "better rules for the next task", 13, "#41605b", "bold", "middle", ' transform="translate(1113 1560) rotate(-90)"')
out.append("</g>")

H = 2010
svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{LEFT} 0 {RIGHT - LEFT} {H}" width="{RIGHT - LEFT}" height="{H}" font-family="Helvetica, Arial, Segoe UI, sans-serif" role="img" '
       f'aria-label="From ticket to pull request: the steps of the sdd plugin">\n<rect x="{LEFT}" width="{RIGHT - LEFT}" height="{H}" fill="#ffffff"/>\n' + "\n".join(out) + "\n</svg>\n")
(Path(__file__).parent / "sdd-flow.svg").write_text(svg, encoding="utf-8")
print(f"sdd-flow.svg: {RIGHT - LEFT} x {H}, {len(svg) // 1000} KB")
for w in warned:
    print("  " + w)
