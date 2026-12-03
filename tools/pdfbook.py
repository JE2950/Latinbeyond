"""Generic parser for the PDF textbooks (Latin Beyond GCSE, Essential GCSE Latin, Latin Stories).

Pages come from pdftotext -layout. Running heads are removed, caps headings start topics,
"Exercise ..." lines start exercises, and numbered lines become questions.
"""
import re, html
from common import *

LSPACE = re.compile(r"([Ll]) ?(ar|ary|ative|atives|ation|ations|AR|ARY|ATIVE|ATIVES|ATION|ATIONS)\b")


def fix_text(s):
    s = fix_ligatures(s)
    s = re.sub(r"[\x01-\x08\x0b\x0c\x0e-\x1f]", "•", s)
    s = re.sub(r"(?<=[A-Za-z])L (AR|ARY|ATIVE|ATIVES|ATION|ATIONS|ATELY)\b", r"L\1", s)
    s = re.sub(r"(?<=[a-z])l (ar|ary|ative|atives|ation|ations)\b", r"l\1", s)
    s = s.replace("GCSE ,", "GCSE,")
    return s


HEAD_NUM_RE = re.compile(r"^\s*(\d{1,3}|[ivxl]{1,6})\s{3,}\S.*$|^.*\S\s{3,}(\d{1,3}|[ivxl]{1,6})\s*$|^\s*(\d{1,3}|[ivxl]{1,6})\s*$")


def pages(path, first, last):
    """Return list of (printed_page_no_index, [lines]) with running heads removed."""
    raw = pdftext(path, True, first, last)
    out = []
    for i, pg in enumerate(raw.split("\f")):
        lines = [fix_text(l.rstrip()) for l in pg.split("\n")]
        # strip running head: first non-empty line if it carries a page number
        for j, l in enumerate(lines):
            if l.strip():
                if HEAD_NUM_RE.match(l) and len(l.strip()) < 110:
                    lines[j] = ""
                break
        for j in range(len(lines) - 1, -1, -1):
            if lines[j].strip():
                if re.match(r"^\s*(\d{1,3}|[ivxl]{1,6})\s*$", lines[j]):
                    lines[j] = ""
                break
        out.append(lines)
    return out


def is_caps_heading(line):
    s = line.strip()
    if len(s) < 4 or len(s) > 70:
        return False
    if s.startswith("Exercise"):
        return False
    letters = re.sub(r"[^A-Za-z]", "", s)
    if len(letters) < 4:
        return False
    up = sum(1 for c in letters if c.isupper())
    return up / len(letters) > 0.9 and not re.search(r"\s{4,}\S", s.strip())


def indent(l):
    return len(l) - len(l.lstrip())


def join_hyphens(text):
    return re.sub(r"(\w{2,})-\n\s*([a-z]{2,})", r"\1\2\n", text)


EN_WORDS = set("the and of to is was a an i he she it they we you that by with for his her their this these from have has had be been were are not will would which who whom when what as at on in into".split())


def is_english(s):
    ws = re.findall(r"[a-z']+", s.lower())
    if not ws:
        return False
    hits = sum(1 for w in ws if w in EN_WORDS)
    return hits >= 1 and hits / len(ws) >= 0.12 or bool(re.search(r"\b(the|and|of|is|was)\b", s.lower()))


def notes_html(lines):
    """Prose lines -> paragraphs; indented example lines kept one per line (Latin in italics);
    bullets as bullets; tabular runs -> tables."""
    lines = [l for l in lines if not re.match(r"^\s*(Figure \d+\.\d+|\(Photo |Commons/)", l)]
    text = join_hyphens("\n".join(lines))
    chunks, cur = [], []
    for l in text.split("\n"):
        if not l.strip():
            if cur:
                chunks.append(cur); cur = []
            continue
        if l.strip().startswith(("•", "●")) and cur:
            chunks.append(cur); cur = []
        cur.append(l.rstrip())
    if cur:
        chunks.append(cur)
    out = []
    for ch in chunks:
        first = ch[0].strip()
        if first.startswith(("•", "●")):
            body = " ".join(l.strip() for l in ch).lstrip("•● ").strip()
            out.append(f'<p class="bullet">{html.escape(body)}</p>'); continue
        if looks_tabular(ch):
            t = chunk_to_table(ch)
            out.append(t if t else "<pre>" + html.escape("\n".join(ch)) + "</pre>"); continue
        base = min(indent(l) for l in ch)
        para = []
        def flush():
            if para:
                out.append("<p>" + html.escape(re.sub(r"\s+", " ", " ".join(para))) + "</p>"); para.clear()
        for l in ch:
            if indent(l) >= base + 2 or (base >= 2 and len(ch) <= 3):
                flush()
                t = l.strip()
                if is_english(t):
                    out.append(f'<p class="ex en">{html.escape(t)}</p>')
                else:
                    out.append(f'<p class="ex la"><i>{html.escape(t)}</i></p>')
            else:
                para.append(l.strip())
        flush()
    return "\n".join(out)


def passage_html(lines):
    """A Latin passage with margin line numbers: keep the lines, put numbers in a gutter;
    gloss tables and other prose still go through notes_html."""
    chunks, cur = [], []
    for l in lines:
        if l.strip():
            cur.append(l)
        elif cur:
            chunks.append(cur); cur = []
    if cur:
        chunks.append(cur)
    out = []
    for ch in chunks:
        numbered = sum(1 for l in ch if re.match(r"^\s{0,10}\d{1,3}\s{1,4}\S", l) and not re.search(r"\S\s{6,}\S", l.strip()))
        strip_no = [re.sub(r"^(\s{0,10})\d{1,3}(\s{1,4})(?=\S)", lambda m: " " * len(m.group(0)), l) for l in ch]
        latinish = len(ch) >= 2 and min(indent(l) for l in strip_no) >= 2 and not looks_tabular(ch)
        if latinish and (numbered or len(ch) >= 3):
            base = min(indent(re.sub(r"^(\s*)\d{1,3}(\s+)", lambda m: m.group(1) + " " * len(m.group(0)[len(m.group(1)):]), l)) for l in ch)
            rows = []
            for l in ch:
                m = re.match(r"^\s*(\d{1,3})\s{1,6}(\S.*)$", l)
                if m and indent(l) < base + 1 and re.search(r"[a-z]", m.group(2)):
                    rows.append((m.group(1), m.group(2).strip()))
                else:
                    rows.append(("", l.strip()))
            out.append('<div class="lat">' + "".join(f'<div class="ln"><span class="no">{n}</span><span>{html.escape(t)}</span></div>' for n, t in rows) + "</div>")
        else:
            out.append(notes_html(ch))
    return "\n".join(out)


ITEM_DOT = re.compile(r"^\s{0,12}(\d{1,2})\.\s+(\S.*)$")
ITEM_SP = re.compile(r"^\s{0,12}(\d{1,2})\s{2,}(\S.*)$")


def parse_exercise_body(lines, item_re, prefer_passage=False):
    """Split an exercise's lines into instruction, items, or passage."""
    body = [l for l in lines]
    while body and not body[0].strip():
        body.pop(0)
    instr = ""
    if body and indent(body[0]) < 12 and re.match(r"^\s*(Translate|Read|Give|Identify|Put|Change|Convert|Explain|Scan|Write|Answer|For each|In each|Make|Turn|Rewrite)", body[0]):
        instr = body.pop(0).strip()
        while body and body[0].strip() and indent(body[0]) < 12 and not item_re.match(body[0]) and instr.endswith((",", "and", "the", "of")):
            instr += " " + body.pop(0).strip()
    items, cur = [], None
    stray = []
    if not prefer_passage:
        for l in body:
            m = item_re.match(l)
            if m and (not items and int(m.group(1)) == 1 or items and int(m.group(1)) == items[-1]["n"] + 1):
                items.append({"n": int(m.group(1)), "q": m.group(2).strip(), "_ind": indent(l)})
                continue
            if items and l.strip() and indent(l) >= items[-1]["_ind"]:
                items[-1]["q"] += " " + l.strip(); continue
            if items and not l.strip():
                continue
            if l.strip() and not re.match(r"^\s*\[\d+ marks?\]\s*$", l):
                stray.append(l)
    if items and len(items) >= 2 and len(stray) <= 2:
        for it in items:
            it.pop("_ind", None)
            it["q"] = html.escape(re.sub(r"\s+", " ", re.sub(r"\[\d+( marks)?\]", " ", it["q"])).strip())
        return instr, items, None, stray
    return instr, [], body, []


def join_pages(pg):
    """Concatenate pages; a paragraph that runs over a page break stays one paragraph."""
    out = []
    for p in pg:
        p = list(p)
        while p and not p[0].strip():
            p.pop(0)
        while p and not p[-1].strip():
            p.pop()
        if not p:
            continue
        if out:
            prev = out[-1].rstrip()
            nxt = p[0].strip()
            runs_on = prev and not re.search(r"[.:;!?)\]’”]$", prev) and re.match(r"^[a-z(]", nxt) and indent(p[0]) <= 2 and indent(out[-1]) <= 2
            if not runs_on:
                out += ["", ""]
        out += p
    return out
