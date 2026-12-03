"""Latin to GCSE Parts 1 and 2 (epub + per-chapter answer-key PDFs)."""
import re, glob, os, json
from bs4 import BeautifulSoup, Tag
from common import *

PARTS = {
    1: ("Latin_to_GCSE_-_Part_1_2016", ["one", "two", "three", "four", "five", "six"], 1),
    2: ("Latin_to_GCSE_-_Part_2_2016", ["seven", "eight", "nine", "ten", "eleven", "twelve"], 7),
}
KEYDIR = f"{UP}/GCSE/Latin to GCSE/Answer Keys"
EXH = {"exh", "exh2", "exh3", "exh_image"}


def leaf_blocks(body):
    """Document-order list of block elements, not descending into tables."""
    out = []
    def walk(n):
        for c in n.children:
            if not isinstance(c, Tag):
                continue
            if c.name == "table" or c.name in ("p", "h2", "h3", "h4", "ul", "ol"):
                out.append(c)
            elif c.name == "div":
                walk(c)
    walk(body)
    return out


def classes(n):
    return set(n.get("class", []))


def load_keys(part, chap_no):
    pat = f"{KEYDIR}/Part {part} - Chapter {chap_no:02d} - Answer Key*.pdf"
    files = glob.glob(pat)
    if not files:
        return {}
    txt = pdftext(files[0])
    blocks, order = split_key_blocks(txt, re.compile(r"^\s*Exercise\s+([A-Z]{0,3}\.?\s?\d+(?:\.\s?\d+)?)\.?(?:\s{2,}\S.*)?\s*$"))
    out = {}
    for k, v in blocks.items():
        lab = k.replace(" ", "").rstrip(".")
        if re.fullmatch(r"\d+", lab):
            lab = f"{chap_no}.{lab}"
        out.setdefault(lab, v)
    return out


def mode_for(instr, items):
    s = instr.lower()
    if "derivative" in s:
        return "self"
    if "into latin" in s or "give the latin" in s or "give the following forms" in s \
            or "change" in s or "convert" in s or "put the following" in s or "give the infinitive" in s \
            or "using the rules" in s:
        return "la"
    if "identify" in s or "state the" in s:
        return "en" if "translate" in s else "short"
    if "into english" in s:
        return "en"
    return "self"


def parse_part(part):
    folder, names, first = PARTS[part]
    book = {"chapters": []}
    for idx, nm in enumerate(names):
        chap_no = first + idx
        f = f"{EPUB}/{folder}/OPS/chapter_{nm}.htm"
        soup = BeautifulSoup(open(f, encoding="utf8").read(), "lxml")
        keys = load_keys(part, chap_no)
        blocks = leaf_blocks(soup.body)
        chap = {"id": f"l2g{part}-{chap_no}", "title": f"Chapter {chap_no}", "sections": []}
        sec = None
        ex = None

        def new_section(title):
            nonlocal sec
            sec = {"title": title, "blocks": []}
            chap["sections"].append(sec)

        def close_ex():
            nonlocal ex
            ex = None

        for b in blocks:
            cl = classes(b)
            txt = text_of(b)
            if b.name == "h2":
                continue
            if b.name == "h3":
                close_ex()
                new_section(smart_title(txt))
                continue
            if sec is None:
                new_section("Introduction")
            if b.name == "p" and cl & EXH:
                m = re.search(r"Exercise\s+([A-Z]{0,3}\.?\d+(?:\.\d+)?)", txt)
                label = m.group(1) if m else txt
                ex = {"type": "ex", "id": f"l2g{part}-{label}", "label": f"Exercise {label}",
                      "instr": "", "sub": "", "items": [], "context": [], "key": label}
                sec["blocks"].append(ex)
                continue
            in_box = b.find_parent("div") is not None and any(
                c in " ".join(b.find_parent("div").get("class", [])) for c in ("box", "ex_shade"))
            if ex is not None:
                if b.name == "p" and "bx_head1" in cl:
                    ex["sub"] = txt; continue
                if b.name == "p" and "bx" in cl and not ex["items"]:
                    ex["instr"] = (ex["instr"] + " " + txt).strip(); continue
                if b.name == "p" and "bxnl" in cl:
                    m = re.match(r"^(\d+)\.?\s*(.*)$", txt)
                    if m:
                        qhtml = inner_html(b)
                        qhtml = re.sub(r"^\s*\d+\.\s*", "", qhtml)
                        ex["items"].append({"n": int(m.group(1)), "q": qhtml})
                    else:
                        if ex["items"]:
                            ex["items"][-1]["q"] += " " + inner_html(b)
                    continue
                if b.name == "p" and cl & {"halfspace", "linespace", "imager", "image", "linespace1_4"}:
                    continue
                if not ex["items"] and not in_box:
                    # passage-style exercise: intro text + passage table
                    h = clean_html(b)
                    if b.name == "table":
                        h = h.replace("<table>", '<table class="passage">', 1)
                    elif "bx_head1" in cl or "exh" in cl:
                        h = f"<h4>{inner_html(b)}</h4>"
                    if h:
                        ex["context"].append(h)
                    continue
                if in_box and b.name == "table":
                    ex["context"].append(clean_html(b)); continue
                close_ex()
            # notes content
            if b.name == "p" and "image" in cl and sec["title"].lower().startswith("summary"):
                img = b.find("img")
                if img:
                    h = embed_img(os.path.join(os.path.dirname(f), img["src"]))
                    sec["blocks"].append({"type": "box", "html": h})
                continue
            if b.name == "p" and cl & {"linespace", "halfspace", "image", "imager", "linespace1_4"}:
                continue
            if b.name == "p" and "caption" in cl:
                continue
            h = inner_html(b) if b.name == "p" else clean_html(b)
            if not h:
                continue
            if b.name == "p":
                kind = "p"
                if cl & {"bx1head", "gs_head"}:
                    h = f"<h4>{h}</h4>"
                elif cl & {"bl", "bx1_bl", "bxbl"}:
                    h = f'<p class="bullet">{h.lstrip("• ").strip()}</p>'
                elif cl & {"fext"}:
                    h = f'<p class="ex">{h}</p>'
                else:
                    h = f"<p>{h}</p>"
            in_check = b.find_parent("div") is not None and "box_shade_nobor" in " ".join(b.find_parent("div").get("class", []))
            last = sec["blocks"][-1] if sec["blocks"] else None
            kind = "box" if in_check else "notes"
            if last and last["type"] == kind:
                last["html"] += "\n" + h
            else:
                sec["blocks"].append({"type": kind, "html": h})
        # attach answers
        for s in chap["sections"]:
            for bl in s["blocks"]:
                if bl["type"] != "ex":
                    continue
                lines = keys.get(bl["key"]) or keys.get(bl["key"].replace(".", ". ")) or []
                items, free = key_items(lines)
                bl["mode"] = mode_for(bl["instr"], bl["items"])
                if bl["items"]:
                    for it in bl["items"]:
                        it["a"] = items.get(it["n"], "")
                    if not items and free:
                        bl["keytext"] = free
                else:
                    # passage exercise: whole key text is the model translation
                    bl["passage"] = "\n".join(bl.pop("context"))
                    bl["a"] = reflow_key(lines)
                    bl["mode"] = "passage-en" if "latin" not in bl["instr"].lower() else "passage-la"
                    continue
                if bl.get("context"):
                    bl["passage"] = "\n".join(bl["context"])
                bl.pop("context", None)
        chap["vocab"] = chapter_vocab(chap)
        book["chapters"].append(chap)
    return book


def embed_img(path):
    from PIL import Image
    import io, base64
    im = Image.open(path).convert("RGB")
    if im.width > 1000:
        im = im.resize((1000, int(im.height * 1000 / im.width)))
    buf = io.BytesIO(); im.save(buf, "JPEG", quality=72)
    return '<img class="summary" alt="Chapter summary" src="data:image/jpeg;base64,' + base64.b64encode(buf.getvalue()).decode() + '">'


def chapter_vocab(chap):
    """Pull 2-column word tables out of each 'Chapter N Vocabulary' section."""
    out = []
    for s in chap["sections"]:
        if "vocabulary" not in s["title"].lower():
            continue
        for bl in s["blocks"]:
            if bl["type"] != "notes":
                continue
            soup = BeautifulSoup(bl["html"], "lxml")
            for tr in soup.find_all("tr"):
                tds = [td for td in tr.find_all("td") if td.get_text(strip=True)]
                if len(tds) == 2:
                    out.append({"la": text_of(tds[0]), "en": text_of(tds[1])})
    return out


def reflow_key(lines):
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


def vocab_from_appendix(part):
    folder = PARTS[part][0]
    f = f"{EPUB}/{folder}/OPS/latin_to_english_vocabulary.htm"
    soup = BeautifulSoup(open(f, encoding="utf8").read(), "lxml")
    out = []
    for tr in soup.find_all("tr"):
        tds = tr.find_all("td")
        if len(tds) >= 2:
            la, en = text_of(tds[0]), text_of(tds[-1])
            if la and en and len(la) < 60:
                out.append({"la": la, "en": en})
    return out


def ref_grammar(part):
    folder = PARTS[part][0]
    out = []
    for name in ("reference_grammar", "glossary_of_grammar_terms"):
        f = f"{EPUB}/{folder}/OPS/{name}.htm"
        soup = BeautifulSoup(open(f, encoding="utf8").read(), "lxml")
        sec = None
        for b in leaf_blocks(soup.body):
            t = text_of(b)
            if b.name in ("h2", "h3", "h4") or (b.name == "p" and classes(b) & {"ahd", "bhd", "chd"}):
                sec = {"title": smart_title(t), "html": ""}
                out.append(sec); continue
            if sec is None:
                sec = {"title": name.replace("_", " ").title(), "html": ""}; out.append(sec)
            h = clean_html(b)
            if not h or classes(b) & {"linespace", "halfspace"}:
                continue
            sec["html"] += h + "\n"
    return [s for s in out if s["html"].strip()]


if __name__ == "__main__":
    for p in (1, 2):
        bk = parse_part(p)
        n_ex = sum(1 for c in bk["chapters"] for s in c["sections"] for b in s["blocks"] if b["type"] == "ex")
        n_it = sum(len(b.get("items", [])) for c in bk["chapters"] for s in c["sections"] for b in s["blocks"] if b["type"] == "ex")
        miss = [(b["label"], it["n"]) for c in bk["chapters"] for s in c["sections"] for b in s["blocks"] if b["type"] == "ex" for it in b.get("items", []) if not it.get("a")]
        noans = [b["label"] for c in bk["chapters"] for s in c["sections"] for b in s["blocks"] if b["type"] == "ex" and not b.get("items") and not b.get("a")]
        print(f"Part {p}: {n_ex} exercises, {n_it} items, {len(miss)} items without answer, passages without key: {noans}")
        print("  missing:", miss[:40])
        json.dump(bk, open(f"/home/claude/build/out_l2g{p}.json", "w"), ensure_ascii=False, indent=1)
        print("  vocab", len(vocab_from_appendix(p)), "ref sections", len(ref_grammar(p)))
