"""Latin Stories: A GCSE Reader (2nd ed) — 100 passages, keys per section."""
import re, glob, json, html
from common import *
from pdfbook import pages, passage_html, notes_html, indent, fix_text

PDF = f"{UP}/GCSE/Latin Stories/Textbook/Latin Stories - A GCSE Reader (2nd ed, 2017).pdf"
KEYS = f"{UP}/GCSE/Latin Stories/Answer Keys"
OFF = 9
SECTIONS = [  # (n, title, blurb, first printed page, last printed page, first passage)
    (1, "Section One", "Thirty passages, from very simple stories up to GCSE level", 1, 32, 1),
    (2, "Section Two", "Thirty GCSE-level passages, mainly on historical themes", 33, 64, 31),
    (3, "Section Three", "Myths with comprehension, grammar questions and English–Latin sentences (GCSE Section A style)", 65, 146, 61),
    (4, "Section Four", "Ancient history: comprehension then unseen translation (GCSE Section B style)", 147, 188, 81),
]


def load_keys(n):
    f = glob.glob(f"{KEYS}/Section {n:02d} - Answer Key.pdf")[0]
    txt = pdftext(f)
    blocks, _ = split_key_blocks(txt, re.compile(r"^\s*Passage\s+(\d+)\s*$"))
    out = {}
    for k, lines in blocks.items():
        trans, q10, q11, cur = [], [], [], "t"
        for l in lines:
            s = l.strip()
            if re.match(r"^Question 10\b", s):
                cur = "q10"; continue
            if re.match(r"^Question 11\b", s):
                cur = "q11"; continue
            {"t": trans, "q10": q10, "q11": q11}[cur].append(l)
        out[int(k)] = {"t": reflow(trans), "q10": letter_items(q10), "q11": letter_items(q11)}
    return out


def reflow(lines):
    paras, cur = [], []
    for l in lines:
        if is_running_header(l):
            continue
        if not l.strip():
            if cur:
                paras.append(cur); cur = []
            continue
        cur.append(l.rstrip())
    if cur:
        paras.append(cur)
    out = []
    for p in paras:
        # dialogue / drama layout ("Romulus:   Hello") keeps its lines
        if sum(1 for x in p if re.match(r"^\S[^:]{1,20}:\s{2,}", x)) >= 2:
            out.append("\n".join(re.sub(r"\s{2,}", "  ", x.strip()) for x in p))
        else:
            out.append(re.sub(r"\s+", " ", " ".join(x.strip() for x in p)))
    return "\n\n".join(out)


LETTER = re.compile(r"^\s*\(([a-z])\)\s+(\S.*)$")


def letter_items(lines):
    items, cur = [], None
    for l in lines:
        if is_running_header(l) or not l.strip():
            continue
        m = LETTER.match(l)
        if m:
            cur = {"n": ord(m.group(1)) - 96, "q": "", "a": tidy_answer(m.group(2))}
            items.append(cur)
        elif cur:
            cur["a"] += " " + l.strip()
    return items


def split_passages(pg, first_no, last_no):
    """Each passage starts at the top of a page with its number at the margin."""
    out, cur, expect = {}, None, first_no
    lines, tops = [], set()
    for p in pg:
        top = next((i for i, l in enumerate(p) if l.strip()), None)
        if top is not None:
            tops.add(len(lines) + top)
        lines += p
    for idx, l in enumerate(lines):
        m = re.match(r"^(\d{1,3})\s{1,4}(\S.*)$", l)
        if m and int(m.group(1)) == expect and expect <= last_no and indent(l) == 0 and idx in tops:
            cur = expect; out[cur] = [" " * len(m.group(0)[:len(m.group(1))]) + l[len(m.group(1)):]]
            out[cur][0] = "@@INTRO " + m.group(2).strip()
            expect += 1
            continue
        if cur is not None:
            out[cur].append(l)
    return out


QNUM = re.compile(r"^(\d{1,2})\s{1,4}(\S.*)$")


def parse_passage(n, sec, lines, key):
    intro = []
    # intro: first line(s) at the passage number's indent until a blank line
    first = lines[0].replace("@@INTRO ", "")
    intro.append(first)
    i = 1
    while i < len(lines) and lines[i].strip():
        intro.append(lines[i].strip()); i += 1
    rest = lines[i:]
    # passage + glosses run until the question block (S3/S4) or end
    body, qs = [], []
    seen_vocab = False
    for j, l in enumerate(rest):
        if sec >= 3 and seen_vocab and QNUM.match(l) and indent(l) == 0 and int(QNUM.match(l).group(1)) == 1:
            qs = rest[j:]; break
        if re.match(r"^\s*Vocabulary\s*$", l):
            seen_vocab = True
        body.append(l)
    # vocab and names
    vocab, mode = [], None
    for l in body:
        s = l.strip()
        if s in ("Names", "Vocabulary"):
            mode = s; continue
        if mode == "Vocabulary":
            parts = [p for p in re.split(r"\s{3,}", s) if p]
            if parts and re.match(r"^\d{1,2}$", parts[0]):
                parts = parts[1:]
            if len(parts) == 2:
                vocab.append({"la": parts[0].replace("( f )", "(f)"), "en": parts[1]})
            elif len(parts) == 1 and vocab and indent(l) > 30:
                vocab[-1]["en"] += " " + parts[0]
    title = re.sub(r"\s+", " ", " ".join(intro)).strip()
    k = key.get(n, {})
    blocks = []
    pas = passage_html(body)
    pas = pas.replace("( f )", "(f)")
    intro_html = f"<p><i>{html.escape(title)}</i></p>"
    if sec <= 2:
        blocks.append({"type": "ex", "id": f"ls-{n}", "label": f"Passage {n}", "instr": "Translate into English:",
                       "items": [], "mode": "passage-en", "passage": intro_html + pas, "a": k.get("t", "")})
    else:
        # split questions: 1..9 comprehension/derivations, 10 grammar, 11 English->Latin
        qtext = qs
        q10 = q11 = None
        for j, l in enumerate(qtext):
            if re.match(r"^10\s", l):
                q10 = j
            if re.match(r"^11\s", l):
                q11 = j
        comp = qtext[: q10 if q10 is not None else len(qtext)]
        comp = [l for l in comp if not re.search(r"Answer either Question 10", l)]
        comp_html = '<div class="qs">' + qlines_html(comp) + "</div>" if comp else ""
        note = ("The key gives a full translation of the passage: use it to check your answers to questions 1–8. "
                "Derivation questions have no printed answers.") if sec == 3 else \
               ("The key gives a full translation: use it to check the comprehension answers and your translation of the rest.")
        blocks.append({"type": "ex", "id": f"ls-{n}", "label": f"Passage {n}",
                       "instr": "Read the passage, answer the questions, then translate." if sec == 3 else "Answer the questions on the first part, then translate the rest.",
                       "items": [], "mode": "passage-en", "passage": intro_html + pas + comp_html, "a": k.get("t", ""), "note": note})
        if q10 is not None and k.get("q10"):
            seg = qtext[q10:(q11 if q11 is not None else len(qtext))]
            ctx, its = split_letter_questions(seg)
            items = [{"n": it["n"], "lab": "(" + it["lab"] + ")", "q": it["q"], "a": next((x["a"] for x in k["q10"] if x["n"] == it["n"]), "")} for it in its]
            blocks.append({"type": "ex", "id": f"ls-{n}q10", "label": f"Passage {n}: Question 10", "sub": "Grammar",
                           "instr": "Answer the following questions based on part of the story you have already read.",
                           "items": items, "mode": "short", "passage": passage_html(ctx)})
        if q11 is not None and k.get("q11"):
            seg = qtext[q11:]
            ctx, its = split_letter_questions(seg)
            items = [{"n": it["n"], "lab": "(" + it["lab"] + ")", "q": it["q"], "a": next((x["a"] for x in k["q11"] if x["n"] == it["n"]), "")} for it in its]
            blocks.append({"type": "ex", "id": f"ls-{n}q11", "label": f"Passage {n}: Question 11", "sub": "English into Latin",
                           "instr": "Translate the following English sentences into Latin:", "items": items, "mode": "la"})
    return {"title": f"{n}. {title}", "blocks": blocks}, vocab


def split_letter_questions(seg):
    ctx, items, cur = [], [], None
    seg = seg[1:]
    while seg and seg[0].strip() and not LETTER.match(seg[0]):  # rest of the "10 Answer the following..." instruction
        seg = seg[1:]
    for l in seg:
        if re.search(r"Do not answer Question 11|\[Total \d+\]", l):
            continue
        m = LETTER.match(l)
        if m:
            cur = {"n": ord(m.group(1)) - 96, "lab": m.group(1), "q": re.sub(r"\[\d+\]", "", m.group(2)).strip()}
            items.append(cur); continue
        if cur and l.strip():
            cur["q"] += " " + re.sub(r"\[\d+\]", "", l).strip(); continue
        if not items:
            ctx.append(l)
    for it in items:
        it["q"] = html.escape(re.sub(r"\s+", " ", it["q"]).strip())
    return ctx, items


def qlines_html(lines):
    out = []
    for l in lines:
        s = l.rstrip()
        if not s.strip():
            continue
        s = re.sub(r"\s{3,}\[(\d+)\]\s*$", r"  [\1]", s)
        s = re.sub(r"\s{3,}\[Total \d+\]\s*$", "", s)
        if not s.strip():
            continue
        m = QNUM.match(s)
        if m and indent(s) == 0:
            out.append(f'<p class="qn"><b>{m.group(1)}</b> {html.escape(m.group(2))}</p>')
        else:
            out.append(f'<p class="qc">{html.escape(s.strip())}</p>')
    return "".join(out)


def books():
    chapters = []
    for n, title, blurb, a, b, first in SECTIONS:
        pg = pages(PDF, a + OFF, b + OFF)
        pg = [[l for l in p if not re.match(r"^\s*Section (One|Two|Three|Four)\s*$", l)] for p in pg]
        key = load_keys(n)
        last = first + (29 if n <= 2 else 19)
        ps = split_passages(pg, first, last)
        secs, vocab = [], []
        for pn in sorted(ps):
            s, v = parse_passage(pn, n, ps[pn], key)
            secs.append(s); vocab += v
        chapters.append({"id": f"ls-s{n}", "title": title, "sub": blurb, "sections": secs, "vocab": vocab})
    return [{"id": "ls", "title": "Latin Stories", "short": "Stories", "level": "GCSE",
             "blurb": "100 passages with full translations; comprehension, grammar and English–Latin in Sections Three and Four",
             "chapters": chapters}]


if __name__ == "__main__":
    bk = books()[0]
    for c in bk["chapters"]:
        exs = [b for s in c["sections"] for b in s["blocks"]]
        print(c["id"], len(c["sections"]), "passages", len(exs), "ex", "no-key", [b["label"] for b in exs if not b.get("a") and not b["items"]][:5],
              "items-missing", sum(1 for b in exs for it in b["items"] if not it["a"]), "vocab", len(c["vocab"]))
    json.dump(bk, open("/home/claude/build/out_ls.json", "w"), ensure_ascii=False, indent=1)
