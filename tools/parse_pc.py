"""Latin Prose Composition: GCSE to A Level and Beyond (epub + answer-key PDF)."""
import re, glob, os, json
from bs4 import BeautifulSoup, Tag
from common import *

DIR = f"{EPUB}/Latin_Prose_Composition_-_GCSE_to_A_Level_and_Beyond_2019/OPS"
KEY = f"{UP}/A Level/Latin Prose Composition/Answer Key/Latin Prose Composition - Answer Key.pdf"
PARTS = {1: "Part One: GCSE", 3: "Part Two: AS Level", 13: "Part Three: A Level and beyond"}


def load_key():
    txt = pdftext(KEY)
    blocks, order = split_key_blocks(txt, re.compile(r"^\s*Ex\.?\s+(\d+\s?[A-Z])\s*$"))
    out = {}
    for k, v in blocks.items():
        k = k.replace(" ", "")
        if k.endswith("#dup"):  # the key prints "Ex 15A" twice; the second is 15B
            k = k[:-5] + chr(ord(k[-5]) + 1)
        out.setdefault(k, v)
    return out


def leaf_blocks(body):
    out = []
    def walk(n):
        for c in n.children:
            if not isinstance(c, Tag):
                continue
            if c.name in ("table", "p", "h2", "h3", "h4", "ul", "ol", "blockquote"):
                out.append(c)
            elif c.name in ("div", "section"):
                walk(c)
    walk(body)
    return out


def chapter_files():
    fs = [f for f in glob.glob(f"{DIR}/*.xhtml") if re.match(r"\d+_", os.path.basename(f))]
    return sorted(fs, key=lambda f: int(os.path.basename(f).split("_")[0]))


def with_notes(node, fnotes):
    """inner html, plus any footnotes this node refers to, appended in small print."""
    h = inner_html(node)
    refs = [a["href"][1:] for a in node.find_all("a", href=True) if a["href"].startswith("#en")]
    h = re.sub(r"<sup>(\d+)</sup>", r'<sup class="fnref">\1</sup>', h)
    extra = "".join(f'<span class="fnote">{fnotes[r]}</span>' for r in refs if r in fnotes)
    return h + extra


def parse():
    key = load_key()
    chapters = []
    for f in chapter_files():
        num = int(os.path.basename(f).split("_")[0])
        soup = BeautifulSoup(open(f, encoding="utf8").read(), "lxml")
        title = text_of(soup.find("h2", class_="ct")) if soup.find("h2", class_="ct") else os.path.basename(f)
        fnotes = {}
        for p in soup.find_all("p", class_=["fn", "fn-ext"]):
            if p.get("id"):
                t = inner_html(p)
                t = re.sub(r"^<span>\s*<a>\s*<sup>\d+</sup>\s*</a>\s*</span>", "", t)
                t = re.sub(r"^\s*(<sup>\d+</sup>)", r"\1 ", t)
                fnotes[p["id"]] = t
        chap = {"id": f"pc-{num}", "title": f"{num}. {title}", "sections": [], "vocab": []}
        sec, ex = None, None
        for b in leaf_blocks(soup.body):
            cl = set(b.get("class", []))
            txt = text_of(b)
            if b.name == "h2" or (b.name == "p" and cl & {"fn", "fn-ext"}):
                continue
            if b.name == "h3":
                ex = None
                sec = {"title": smart_title(txt), "blocks": []}
                chap["sections"].append(sec); continue
            if sec is None:
                sec = {"title": title, "blocks": []}; chap["sections"].append(sec)
            if b.name == "h4" and txt.startswith("Exercise"):
                label = txt.replace("Exercise", "").strip()
                ex = {"type": "ex", "id": f"pc-{label}", "label": txt, "instr": "Translate into Latin:", "sub": "",
                      "items": [], "ctx": [], "key": label}
                sec["blocks"].append(ex); continue
            if b.name == "h4":
                h = f"<h4>{inner_html(b)}</h4>"
            if cl & {"linespace", "linespace1_4", "halflinespace", "1/4linespace", "image"}:
                continue
            if ex is not None:
                if b.name == "p" and "nl" in cl:
                    m = re.match(r"^(\d+)\s*\.?\s*(.*)$", txt)
                    if m:
                        q = re.sub(r"^\s*(<b>\s*\d+\s*</b>|\d+)\s*\.?\s*", "", with_notes(b, fnotes))
                        ex["items"].append({"n": int(m.group(1)), "q": q}); continue
                if ex["items"] and b.name == "p" and cl & {"SFONT_t", "SFONT_t_ext", "fext", "tt_tx"} and re.search(r":\s", txt):
                    ex["ctx"].append(f'<p class="gloss">{with_notes(b, fnotes)}</p>'); continue
                if not ex["items"]:
                    if b.name == "p" and "SFONT_rr" in cl:
                        ex["ctx"].append(f'<p class="src">{inner_html(b)}</p>'); continue
                    if b.name == "p" and cl & {"SFONT_t", "SFONT_t_ext", "fext", "tt_tx", "ind", "ind1", "rl"}:
                        ex["ctx"].append(f'<p class="gloss">{with_notes(b, fnotes)}</p>'); continue
                    if b.name == "p" and cl & {"ftxt", "txt", "stxt", "exs"}:
                        ex["ctx"].append(f"<p>{with_notes(b, fnotes)}</p>"); continue
                    if b.name == "table":
                        ex["ctx"].append(clean_html(b)); continue
                ex = None
            # notes
            if b.name == "table":
                h = clean_html(b)
            elif b.name == "h4":
                h = f"<h4>{inner_html(b)}</h4>"
            else:
                inner = with_notes(b, fnotes)
                if not inner:
                    continue
                h = f'<p class="ex">{inner}</p>' if cl & {"fext", "SFONT_t", "SFONT_t_ext", "tt_tx", "ind", "ind1"} else f"<p>{inner}</p>"
            last = sec["blocks"][-1] if sec["blocks"] else None
            if last and last["type"] == "notes":
                last["html"] += "\n" + h
            else:
                sec["blocks"].append({"type": "notes", "html": h})
        # answers
        for s in chap["sections"]:
            for bl in s["blocks"]:
                if bl["type"] != "ex":
                    continue
                lines = key.get(bl["key"], [])
                items, free = key_items(lines)
                if bl["items"]:
                    bl["mode"] = "la"
                    for it in bl["items"]:
                        it["a"] = items.get(it["n"], "")
                    if bl["ctx"]:
                        bl["passage"] = "\n".join(bl["ctx"])
                else:
                    bl["mode"] = "passage-la"
                    bl["passage"] = "\n".join(bl["ctx"])
                    bl["a"] = reflow(lines)
                bl.pop("ctx", None)
        chapters.append(chap)
    return chapters


def reflow(lines):
    paras, cur = [], []
    for l in lines:
        if is_running_header(l):
            continue
        if not l.strip():
            if cur:
                paras.append(" ".join(cur)); cur = []
            continue
        cur.append(l.strip())
    if cur:
        paras.append(" ".join(cur))
    return "\n\n".join(re.sub(r"\s+", " ", p) for p in paras)


def vocab():
    soup = BeautifulSoup(open(f"{DIR}/vocabulary.xhtml", encoding="utf8").read(), "lxml")
    out = []
    for tr in soup.find_all("tr"):
        tds = tr.find_all("td")
        if len(tds) >= 2:
            en, la = text_of(tds[0]), text_of(tds[1])
            if en and la:
                out.append({"en": en, "la": la})
    return out


def ref_grammar():
    soup = BeautifulSoup(open(f"{DIR}/reference_grammar.xhtml", encoding="utf8").read(), "lxml")
    out, sec = [], None
    for b in leaf_blocks(soup.body):
        t = text_of(b)
        cl = set(b.get("class", []))
        if b.name in ("h2", "h3", "h4"):
            if b.name == "h2" and not out and "Reference" in t:
                continue
            sec = {"title": smart_title(t), "html": ""}; out.append(sec); continue
        if sec is None:
            sec = {"title": "Reference grammar", "html": ""}; out.append(sec)
        if cl & {"linespace", "linespace1_4", "halflinespace"}:
            continue
        h = clean_html(b)
        if h:
            sec["html"] += h + "\n"
    return [s for s in out if s["html"].strip()]


def books():
    chs = parse()
    for c in chs:
        n = int(c["id"].split("-")[1])
        c["sub"] = "GCSE" if n <= 2 else "AS" if n <= 12 else "A Level+"
    from assemble import ref_chapter, vocab_chapter
    chs.append(ref_chapter("pc-ref", "Reference grammar", ref_grammar()))
    v = vocab()
    if v:
        chs.append(vocab_chapter("pc-voc", "English–Latin vocabulary", [{"la": w["la"], "en": w["en"]} for w in v]))
    return [{"id": "pc", "title": "Latin Prose Composition", "short": "Prose Comp", "level": "GCSE to A Level",
             "blurb": "English into Latin, from GCSE sentences to continuous prose and A-level passages", "chapters": chs}]


if __name__ == "__main__":
    bk = books()[0]
    exs = [b for c in bk["chapters"] for s in c["sections"] for b in s["blocks"] if b["type"] == "ex"]
    print(len(bk["chapters"]), "chapters", len(exs), "exercises", sum(len(b["items"]) for b in exs), "items")
    miss = [(b["label"], it["n"]) for b in exs for it in b["items"] if not it["a"]]
    print("missing", len(miss), miss[:30])
    print("passages without key", [b["label"] for b in exs if not b["items"] and not b.get("a")])
    print("vocab", len(bk["chapters"][-1]["vocab"]))
    json.dump(bk, open("/home/claude/build/out_pc.json", "w"), ensure_ascii=False, indent=1)
