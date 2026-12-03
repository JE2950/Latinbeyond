"""Latin Beyond GCSE (2nd ed) — PDF + per-chapter answer keys."""
import re, glob, json
from common import *
from pdfbook import *
from parse_l2g import mode_for

PDF = f"{UP}/A Level/Latin Beyond GCSE/Textbook/Latin Beyond GCSE (2nd ed, 2017).pdf"
KEYS = f"{UP}/A Level/Latin Beyond GCSE/Answer Keys"
OFF = 13  # printed page + OFF = pdf page
CHAPS = [  # (id, title, sub, first printed page, last printed page)
    ("lbg-1", "Chapter 1", "Cases, tenses, questions, relatives, the subjunctive in main clauses, purpose, result, indirect questions", 1, 35),
    ("lbg-2", "Chapter 2", "Indirect statement, participles, ablative absolute, impersonal verbs, time, cum, causal and concessive clauses", 36, 66),
    ("lbg-3", "Chapter 3", "Gerunds and gerundives, conditionals, wishes, quin and quominus, oratio obliqua", 67, 96),
    ("lbg-4", "Chapter 4", "AS-level practice: unseens, comprehension, English into Latin", 97, 128),
    ("lbg-5", "Chapter 5", "A-level practice: Livy, Ovid, scansion, comprehension, prose composition", 129, 193),
    ("lbg-6", "Chapter 6", "Readings: Nepos, Curtius, Livy, Cicero, Tacitus", 194, 226),
]
REFS = [("lbg-syn", "Summaries of syntax", 227, 240), ("lbg-ref", "Reference grammar", 241, 277), ("lbg-app", "Appendices", 278, 287)]


def load_key(ch):
    f = glob.glob(f"{KEYS}/Chapter {ch:02d} - Answer Key.pdf")
    if not f:
        return {}
    blocks, _ = split_key_blocks(pdftext(f[0]), re.compile(r"^\s*Exercise\s+(\d+\.\s?\d+)\s*$"))
    return {k.replace(" ", ""): v for k, v in blocks.items()}


def walk(lines, cid):
    """Lines -> sections with notes and raw exercises."""
    sections, sec, ex = [], None, None
    pend_head = []

    def new_sec(title):
        nonlocal sec
        sec = {"title": smart_title(title), "blocks": [], "_notes": []}
        sections.append(sec)

    def flush_notes():
        if sec and sec["_notes"]:
            if any(l.strip() for l in sec["_notes"]):
                sec["blocks"].append({"type": "notes", "_lines": sec["_notes"]})
            sec["_notes"] = []

    i = 0
    while i < len(lines):
        l = lines[i]
        m = re.match(r"^\s*Exercise\s+(\d+\.\d+)\s*$", l)
        if m:
            flush_notes()
            if sec is None:
                new_sec("Introduction")
            ex = {"type": "ex", "label": "Exercise " + m.group(1), "key": m.group(1), "_lines": []}
            sec["blocks"].append(ex)
            i += 1; continue
        if is_caps_heading(l) and not re.match(r"^\s*[A-Z]{1,4}\s*$", l.strip()):
            title = l.strip()
            j = i + 1
            while j < len(lines) and is_caps_heading(lines[j]) and indent(lines[j]) > 2:
                title += " " + lines[j].strip(); j += 1
            if ex is not None or sec is None or sec["title"].upper() != smart_title(title).upper():
                flush_notes(); ex = None
                new_sec(title)
            i = j; continue
        if ex is not None:
            ex["_lines"].append(l)
        else:
            if sec is None:
                new_sec("Introduction")
            sec["_notes"].append(l)
        i += 1
    flush_notes()
    return sections


def finish(sections, cid, keys, passage_chapter=False):
    for s in sections:
        s.pop("_notes", None)
        new_blocks = []
        for b in s["blocks"]:
            if b["type"] == "notes":
                h = notes_html(b.pop("_lines"))
                if h.strip():
                    new_blocks.append({"type": "notes", "html": h})
                continue
            lines = b.pop("_lines")
            instr, items, body, stray = parse_exercise_body(lines, ITEM_DOT, prefer_passage=passage_chapter and not re.search(r"Translate into (Latin|English):\s*$", "\n".join(lines[:4]), re.M))
            b["id"] = f"lbg-{b['key']}" if re.match(r"^\d+\.\d+$", b["key"]) else f"lbg-R{b['key']}"
            b["instr"] = instr
            klines = keys.get(b["key"], [])
            kitems, free = key_items(klines)
            if items:
                b["items"] = items
                b["mode"] = mode_for(instr, items)
                for it in items:
                    it["a"] = kitems.get(it["n"], "")
                if not kitems and free:
                    b["keytext"] = free
                new_blocks.append(b)
                if stray:
                    new_blocks.append({"type": "notes", "html": notes_html(stray)})
            else:
                b["passage"] = passage_html(body or [])
                b["items"] = []
                b["mode"] = "passage-la" if "into Latin" in instr or "into Latin" in "\n".join(lines[:3]) else "passage-en"
                b["a"] = reflow_key(klines)
                if re.search(r"answer the questions", instr, re.I):
                    b["note"] = "The key gives a full translation: use it to check your answers to the questions."
                new_blocks.append(b)
        s["blocks"] = new_blocks
    return [s for s in sections if s["blocks"]]


def reflow_key(lines):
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
        if looks_tabular(p) or any(re.match(r"^\s*\d+[.)]?\s", x) for x in p[1:]):
            out.append("\n".join(x.strip() for x in p))
        else:
            out.append(re.sub(r"\s+", " ", " ".join(x.strip() for x in p)))
    return "\n\n".join(out)


def reading_keys():
    f = glob.glob(f"{KEYS}/Chapter 06 - Answer Key.pdf")[0]
    blocks, _ = split_key_blocks(pdftext(f), re.compile(r"^\s*Reading\s+(\d+(?:\s*\([iv]+\))?)\s*$"))
    return {k.replace(" ", ""): v for k, v in blocks.items()}


def readings(secs):
    def make(lines, lab):
        intro, rest, seen = [], [], False
        for l in lines:
            if not seen and indent(l) < 2 and l.strip():
                intro.append(l)
            else:
                if l.strip():
                    seen = True
                rest.append(l)
        blocks = [{"type": "notes", "_lines": intro}] if intro else []
        blocks.append({"type": "ex", "label": "Reading " + lab.replace("(", " ("), "key": lab,
                       "_lines": ["Translate into English:"] + rest})
        return blocks
    out = []
    for s in secs:
        m = re.match(r"^(\d):", s["title"])
        lines = [l for b in s["blocks"] if b["type"] == "notes" for l in b["_lines"]]
        if not m:
            out.append(s); continue
        n = m.group(1)
        if n == "3":
            cut = next((i for i, l in enumerate(lines) if re.match(r"^\s*\(ii\)\s+\w", l)), None)
            if cut:
                s["blocks"] = make(lines[:cut], "3(i)")
                out.append(s)
                out.append({"title": "3 (ii): " + lines[cut].strip().replace("(ii) ", ""), "blocks": make(lines[cut + 1:], "3(ii)")})
                continue
        s["blocks"] = make(lines, n)
        out.append(s)
    return out


def parse():
    chapters = []
    for cid, title, sub, a, b in CHAPS:
        pg = pages(PDF, a + OFF, b + OFF)
        lines = join_pages(pg)
        # drop the chapter title page lines ("Chapter Four:" etc.)
        lines = [l for l in lines if not re.match(r"^\s*(Chapter (One|Two|Three|Four|Five|Six)\b.*|AS-level practice|A-level practice|passages and|passages|sentences|Readings)\s*$", l)]
        n = int(cid.split("-")[1])
        secs = walk(lines, cid)
        if n == 6:
            secs = readings(secs)
        secs = finish(secs, cid, load_key(n) if n != 6 else reading_keys(), passage_chapter=n >= 4)
        chapters.append({"id": cid, "title": title, "sub": sub, "sections": secs, "vocab": []})
    return chapters


def refs():
    out = []
    for cid, title, a, b in REFS:
        pg = pages(PDF, a + OFF, b + OFF)
        lines = join_pages(pg)
        secs = walk(lines, cid)
        secs = finish(secs, cid, {})
        out.append({"id": cid, "title": title, "sub": "Reference", "ref": True, "sections": secs, "vocab": []})
    return out


def verse_words():
    """'300 common words for verse unseens' list in Chapter 5 -> vocab."""
    pg = pages(PDF, 145 + OFF, 152 + OFF)
    words = []
    started = False
    for l in (l for p in pg for l in p):
        if "300 COMMON WORDS" in l.upper():
            started = True; continue
        if not started:
            continue
        if re.match(r"^\s*Exercise", l) or "UNSEEN VERSE" in l.upper():
            break
        parts = [p for p in re.split(r"\s{3,}", l.strip()) if p]
        if len(parts) >= 3 and len(parts[0]) < 30 and re.match(r"^[a-z]", parts[0]) and re.match(r"^(adj|noun|verb|adv|prep|conj|pron|num|interj|indecl)", parts[-2]):
            la = parts[0] + (", " + parts[1] if len(parts) == 4 else "")
            words.append({"la": la, "en": parts[-1], "pos": parts[-2]})
        elif len(parts) == 1 and words and indent(l) > 40:
            words[-1]["en"] += " " + parts[0]
    return words


def books():
    chs = parse()
    vw = verse_words()
    for c in chs:
        if c["id"] == "lbg-5":
            c["vocab"] = vw
    chs += refs()
    return [{"id": "lbg", "title": "Latin Beyond GCSE", "short": "Beyond GCSE", "level": "AS / A Level",
             "blurb": "Syntax beyond GCSE with exercises, then AS and A-level unseens, comprehension, verse and prose composition",
             "chapters": chs}]


if __name__ == "__main__":
    bk = books()[0]
    for c in bk["chapters"]:
        exs = [b for s in c["sections"] for b in s["blocks"] if b["type"] == "ex"]
        its = sum(len(b["items"]) for b in exs)
        miss = [(b["label"], it["n"]) for b in exs for it in b["items"] if not it["a"]]
        pm = [b["label"] for b in exs if not b["items"] and not b.get("a")]
        print(c["id"], len(c["sections"]), "sections", len(exs), "ex", its, "items", "missing", len(miss), miss[:6], "passage-no-key", pm[:8], "vocab", len(c["vocab"]))
    json.dump(bk, open("/home/claude/build/out_lbg.json", "w"), ensure_ascii=False, indent=1)
