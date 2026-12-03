"""Essential GCSE Latin (2014) — notes and 650 practice sentences; the book prints no answers."""
import re, json, html
from common import *
from pdfbook import *

PDF = f"{UP}/GCSE/Essential GCSE Latin/Textbook/Essential GCSE Latin (2014).pdf"
OFF = 19
GROUPS = [  # (id, title, first printed page, last printed page)
    ("egl-1", "Cases", 1, 11),
    ("egl-2", "Nouns", 12, 23),
    ("egl-3", "Adjectives and adverbs", 24, 39),
    ("egl-4", "Pronouns", 40, 60),
    ("egl-5", "Prepositions, prefixes and conjunctions", 61, 67),
    ("egl-6", "Verbs: tenses and forms", 68, 90),
    ("egl-7", "The passive and deponents", 91, 101),
    ("egl-8", "Commands, questions, numbers and time", 102, 110),
    ("egl-9", "Time, causal, concessive and conditional clauses", 111, 117),
    ("egl-10", "Participles and the ablative absolute", 118, 131),
    ("egl-11", "Indirect statement and the subjunctive", 132, 158),
    ("egl-12", "Translating complex sentences; words to watch", 159, 168),
]


ITEM_ANY = re.compile(r"^\s{0,8}(\d{1,2})\s+(\S.*)$")


def walk(lines, cid):
    sections, sec, ex = [], None, None

    def new_sec(t):
        nonlocal sec
        sec = {"title": smart_title(t), "blocks": [], "_notes": []}; sections.append(sec)

    def flush():
        if sec and sec["_notes"] and any(l.strip() for l in sec["_notes"]):
            sec["blocks"].append({"type": "notes", "_lines": sec["_notes"]})
        if sec:
            sec["_notes"] = []

    i = 0
    while i < len(lines):
        l = lines[i]
        m = re.match(r"^\s*Exercise\s+(\d+)\s+(.*)$", l)
        if m:
            flush()
            if sec is None:
                new_sec("Introduction")
            ex = {"type": "ex", "label": f"Exercise {m.group(1)}", "sub": re.sub(r"\s+", " ", m.group(2)).strip(),
                  "key": m.group(1), "_lines": []}
            sec["blocks"].append(ex); i += 1; continue
        if is_caps_heading(l) and indent(l) >= 0 and not re.match(r"^\s*(sg|pl|nom|acc|gen|dat|abl|voc)\b", l.strip()):
            title = l.strip(); j = i + 1
            while j < len(lines) and is_caps_heading(lines[j]) and indent(lines[j]) > 2:
                title += " " + lines[j].strip(); j += 1
            # sub-headings inside a topic (FIRST PERSON, THIRD DECLENSION...) stay as notes headings
            if sec is not None and ex is None and len(title) < 30 and indent(l) < 6:
                sec["_notes"].append(""); sec["_notes"].append("@@H " + title); sec["_notes"].append("")
                i = j; continue
            flush(); ex = None; new_sec(title); i = j; continue
        if ex is not None:
            # practice sentences: numbered lines; prose back at the margin ends the exercise
            n_items = sum(1 for x in ex["_lines"] if ITEM_ANY.match(x))
            if n_items and l.strip() and indent(l) <= 1 and not ITEM_ANY.match(l):
                ex = None
                continue  # re-read this line as notes
            ex["_lines"].append(l)
            i += 1
            continue
        else:
            if sec is None:
                new_sec("Introduction")
            sec["_notes"].append(l)
        i += 1
    flush()
    return sections


def finish(sections, cid):
    for s in sections:
        s.pop("_notes", None)
        out = []
        for b in s["blocks"]:
            if b["type"] == "notes":
                lines = b.pop("_lines")
                chunks, cur = [], []
                for l in lines:
                    if l.startswith("@@H "):
                        if cur:
                            chunks.append(("t", cur)); cur = []
                        chunks.append(("h", l[4:]))
                    else:
                        cur.append(l)
                if cur:
                    chunks.append(("t", cur))
                h = "".join(f"<h4>{html.escape(smart_title(c))}</h4>" if k == "h" else notes_html(c) for k, c in chunks)
                if h.strip():
                    out.append({"type": "notes", "html": h})
                continue
            lines = b.pop("_lines")
            instr, items, body, stray = parse_exercise_body(lines, ITEM_ANY)
            b["id"] = f"egl-{b['key']}"
            b["instr"] = instr or "Translate into English:"
            b["mode"] = "open"
            b["items"] = [dict(it, a="") for it in items] if items else []
            if not items:
                b["passage"] = passage_html(body or [])
            out.append(b)
            if stray:
                out.append({"type": "notes", "html": notes_html(stray)})
        s["blocks"] = out
    return [s for s in sections if s["blocks"]]


def passages():
    pg = pages(PDF, 169 + OFF, 183 + OFF)
    lines = join_pages(pg)
    secs, cur = [], None
    for l in lines:
        m = re.match(r"^\s{0,3}(\d{1,2})\s+([A-Z].*)$", l)
        if m and indent(l) <= 3 and int(m.group(1)) == len(secs) + 1 and not re.search(r"[a-z]{3,}\s[a-z]+\s(est|sunt|erat)\b", m.group(2)):
            cur = {"n": int(m.group(1)), "title": m.group(2).strip(), "lines": []}
            secs.append(cur); continue
        if cur:
            if len(cur["lines"]) == 0 and not cur["title"].endswith(".") and l.strip():
                cur["title"] += " " + l.strip(); continue
            cur["lines"].append(l)
    out = []
    for p in secs:
        out.append({"title": f'{p["n"]}. {p["title"]}', "blocks": [{
            "type": "ex", "id": f"egl-P{p['n']}", "label": f"Passage {p['n']}", "instr": "Translate into English:",
            "items": [], "mode": "open", "passage": passage_html(p["lines"]), "a": ""}]})
    return out


def vocab():
    pg = pages(PDF, 184 + OFF, 198 + OFF)
    words = []
    for l in (l for p in pg for l in p):
        parts = [p for p in re.split(r"\s{2,}", l.strip()) if p]
        if len(parts) >= 3 and re.match(r"^[a-z]", parts[0]) and re.match(r"^(adj|noun|verb|adv|prep|conj|pron|num|interj|indecl|irreg)", parts[-2] if len(parts) >= 3 else ""):
            la = parts[0] + (", " + parts[1] if len(parts) >= 4 and parts[1] != "indecl" else "")
            words.append({"la": la, "en": parts[-1], "pos": parts[-2]})
        elif len(parts) == 1 and words and indent(l) > 45:
            words[-1]["en"] += " " + parts[0]
    return words


def glossary():
    pg = pages(PDF, 12 + 0, 16 + 0)  # roman-numbered front matter: pdf pages 12-16
    lines = join_pages(pg)
    start = next((i for i, l in enumerate(lines) if "GLOSSARY OF GRAMMAR" in l), 0)
    body = lines[start + 2:]
    return [{"title": "Glossary of grammar terms", "html": notes_html(body)}]


def books():
    chs = []
    for cid, title, a, b in GROUPS:
        pg = pages(PDF, a + OFF, b + OFF)
        lines = join_pages(pg)
        secs = finish(walk(lines, cid), cid)
        chs.append({"id": cid, "title": title, "sections": secs, "vocab": []})
    chs.append({"id": "egl-p", "title": "Practice translation passages", "sub": "Fifteen GCSE passages", "sections": passages(), "vocab": []})
    from assemble import ref_chapter, vocab_chapter
    chs.append(ref_chapter("egl-gloss", "Glossary of grammar terms", glossary()))
    chs.append(vocab_chapter("egl-voc", "GCSE vocabulary (475 words)", vocab()))
    return [{"id": "egl", "title": "Essential GCSE Latin", "short": "Essential", "level": "GCSE",
             "blurb": "Every GCSE grammar point in bite-sized notes, with 650 practice sentences (no printed answers: self-mark or ask Claude)",
             "chapters": chs}]


if __name__ == "__main__":
    bk = books()[0]
    for c in bk["chapters"]:
        exs = [b for s in c["sections"] for b in s["blocks"] if b["type"] == "ex"]
        print(c["id"], c["title"][:30], len(c["sections"]), "topics", len(exs), "ex", sum(len(b["items"]) for b in exs), "items", "vocab", len(c["vocab"]),
              [ (b["label"], len(b["items"])) for b in exs if len(b["items"]) not in (10,)][:6])
    json.dump(bk, open("/home/claude/build/out_egl.json", "w"), ensure_ascii=False, indent=1)
