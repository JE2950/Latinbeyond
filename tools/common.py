"""Shared helpers for turning the books into the app's JSON content."""
import re, html, subprocess, unicodedata
from bs4 import BeautifulSoup, NavigableString, Tag

UP = "/mnt/user-data/uploads/Latin"
EPUB = "/home/claude/work/epub"

ALLOWED = {"p", "table", "tbody", "thead", "tr", "td", "th", "i", "em", "b", "strong",
           "u", "br", "sup", "sub", "ul", "ol", "li", "h4", "blockquote"}


def clean_html(node):
    """Return sanitised inner HTML for an epub element (keeps italics, tables, underlines)."""
    out = []

    def walk(n):
        if isinstance(n, NavigableString):
            out.append(html.escape(str(n), quote=False))
            return
        if not isinstance(n, Tag):
            return
        name = n.name
        cls = " ".join(n.get("class", []))
        if name in ("img", "script", "style", "col", "colgroup"):
            return
        if name == "span" and ("underline" in cls):
            out.append("<u>"); [walk(c) for c in n.children]; out.append("</u>"); return
        if name == "span" and ("italic" in cls):
            out.append("<i>"); [walk(c) for c in n.children]; out.append("</i>"); return
        if name == "span" and cls in ("fsc", "small-caps"):
            out.append('<span class="sc">'); [walk(c) for c in n.children]; out.append("</span>"); return
        if name in ALLOWED:
            attrs = ""
            if name in ("td", "th"):
                for a in ("colspan", "rowspan"):
                    if n.get(a):
                        attrs += f' {a}="{n.get(a)}"'
            out.append(f"<{name}{attrs}>")
            if name != "br":
                [walk(c) for c in n.children]
                out.append(f"</{name}>")
            return
        [walk(c) for c in n.children]

    walk(node)
    s = "".join(out)
    s = re.sub(r"\s+", " ", s)
    s = re.sub(r"<i>\s*</i>", " ", s)
    s = re.sub(r"\s+([,.;:!?)])", r"\1", s)
    return s.strip()


def inner_html(node):
    """Sanitised HTML of a node's children (without the node's own tag)."""
    h = clean_html(node)
    m = re.match(r"^<(p|h4|li|td|th)>(.*)</\1>$", h, re.S)
    return m.group(2).strip() if m else h


SMALL = {"a", "an", "and", "the", "of", "in", "on", "to", "with", "for", "or", "by", "from", "at", "as", "into"}


def smart_title(t):
    words = t.split(" ")
    out = []
    for i, w in enumerate(words):
        if w.isupper() and len(w) > 1 or (w.isupper() and w.isalpha()):
            lw = w.lower()
            if i > 0 and lw.strip("():,;") in SMALL:
                out.append(lw)
            else:
                out.append(re.sub(r"[a-z]", lambda m: m.group(0).upper(), lw, count=1))
        else:
            out.append(w)
    return " ".join(out)


def text_of(node):
    t = node.get_text(" ", strip=True)
    t = re.sub(r"\s+", " ", t)
    t = re.sub(r"\s+([,.;:!?’)])", r"\1", t)
    t = re.sub(r"([(‘])\s+", r"\1", t)
    return t.strip()


def pdftext(path, layout=True, first=None, last=None):
    args = ["pdftotext"]
    if layout:
        args.append("-layout")
    if first:
        args += ["-f", str(first)]
    if last:
        args += ["-l", str(last)]
    args += [path, "-"]
    return subprocess.run(args, capture_output=True, text=True).stdout


def norm_space(s):
    return re.sub(r"\s+", " ", s).strip()


def fix_ligatures(s):
    return (s.replace("ﬁ", "fi").replace("ﬂ", "fl").replace("ﬀ", "ff")
             .replace("ﬃ", "ffi").replace("ﬄ", "ffl").replace("­", ""))


# --------------------------------------------------------------------------
# Answer keys (all the Bloomsbury keys share a layout: "Exercise 1.2" then
# numbered lines, with continuation lines indented or unnumbered)
# --------------------------------------------------------------------------
ITEM_RE = re.compile(r"^\s{0,8}(\d{1,2})[.),]?\s{1,}(\S.*)$")


def split_key_blocks(text, head_re, keep_rest=False):
    """Split key text into {label: [lines]} using a heading regex with one group."""
    blocks, order, cur = {}, [], None
    for line in text.splitlines():
        line = fix_ligatures(line.rstrip())
        m = head_re.match(line)
        if m:
            cur = m.group(1).strip()
            if cur in blocks:  # duplicated heading: keep first, suffix the next
                cur = cur + "#dup"
            blocks[cur] = []
            order.append(cur)
            rest = line[m.end():].strip()
            if rest and keep_rest:
                blocks[cur].append(rest)
            continue
        if cur is not None:
            blocks[cur].append(line)
    return blocks, order


def is_running_header(line):
    s = line.strip()
    return bool(re.match(r"^(Latin to GCSE Part \d|Latin Beyond GCSE.*|Latin Stories.*|Latin Prose Composition|Key revised.*|Answer Key.*|\d{1,3})$", s))


def key_items(lines):
    """Turn a key block's lines into {n: answer} plus a free-text fallback."""
    items, order, cur = {}, [], None
    free = []
    for raw in lines:
        if is_running_header(raw):
            continue
        if not raw.strip():
            cur = cur  # keep; blank lines don't end an item
            continue
        m = ITEM_RE.match(raw)
        if m and cur is not None and int(m.group(1)) == cur and cur < 40:
            m = None if False else m
            cur += 1; items[cur] = m.group(2); order.append(cur); continue
        if m and (cur is None or int(m.group(1)) == int(cur) + 1 or int(m.group(1)) == 1) and int(m.group(1)) <= 40:
            cur = int(m.group(1))
            items[cur] = m.group(2)
            order.append(cur)
        elif cur is not None:
            items[cur] += "\n" + raw.strip() if re.search(r"\s{3,}", raw.strip()) else " " + raw.strip()
        else:
            free.append(raw.strip())
    for k in items:
        items[k] = tidy_answer(items[k])
    return items, " ".join(free).strip()


def tidy_answer(s):
    # layout columns ("vocas        You (sg) are calling") become " — " separated
    parts = [p.strip() for p in re.split(r"\s{3,}", s.strip()) if p.strip()]
    s = "  —  ".join(parts) if len(parts) > 1 else (parts[0] if parts else "")
    s = s.replace("\n", " ")
    s = re.sub(r"[ \t]+", " ", s)
    s = re.sub(r"\(\s*(sg|pl)\s*\)", r"(\1)", s)
    return s.strip()


# --------------------------------------------------------------------------
# Plain-text (PDF) notes → HTML, with table detection
# --------------------------------------------------------------------------
def _gap_columns(lines):
    width = max(len(l) for l in lines)
    padded = [l.ljust(width) for l in lines]
    blank = [all(p[i] == " " for p in padded) for i in range(width)]
    return padded, blank


def chunk_to_table(lines):
    lines = [l.rstrip() for l in lines if l.strip()]
    if len(lines) < 2:
        return None
    indent = min(len(l) - len(l.lstrip()) for l in lines)
    lines = [l[indent:] for l in lines]
    padded, blank = _gap_columns(lines)
    # column boundaries = runs of >=2 blank columns
    cuts, i, w = [], 0, len(blank)
    while i < w:
        if blank[i]:
            j = i
            while j < w and blank[j]:
                j += 1
            if j - i >= 2 and i > 0 and j < w:
                cuts.append((i, j))
            i = j
        else:
            i += 1
    if not cuts or len(cuts) > 7:
        return None
    bounds, start = [], 0
    for a, b in cuts:
        bounds.append((start, a)); start = b
    bounds.append((start, w))
    rows = []
    for p in padded:
        cells = [html.escape(p[a:b].strip()) for a, b in bounds]
        rows.append(cells)
    out = ['<table class="grid">']
    for r in rows:
        out.append("<tr>" + "".join(f"<td>{c}</td>" for c in r) + "</tr>")
    out.append("</table>")
    return "".join(out)


def looks_tabular(lines):
    body = [l for l in lines if l.strip()]
    if len(body) < 2:
        return False
    gappy = sum(1 for l in body if re.search(r"\S\s{3,}\S", l.strip()))
    return gappy >= max(2, len(body) * 0.5)


def text_to_html(text):
    """Reflow plain text paragraphs; render tabular chunks as tables."""
    chunks, cur = [], []
    for line in text.splitlines():
        if line.strip():
            cur.append(line.rstrip())
        else:
            if cur:
                chunks.append(cur); cur = []
    if cur:
        chunks.append(cur)
    out = []
    for ch in chunks:
        if looks_tabular(ch):
            t = chunk_to_table(ch)
            if t:
                out.append(t); continue
            out.append("<pre>" + html.escape("\n".join(ch)) + "</pre>"); continue
        # bullets
        para = " ".join(l.strip() for l in ch)
        para = re.sub(r"(\w)- (\w)", r"\1\2", para) if False else para
        para = fix_ligatures(para)
        if para.startswith("●"):
            out.append('<p class="note">' + html.escape(para.lstrip("● ").strip()) + "</p>")
        else:
            out.append("<p>" + html.escape(para) + "</p>")
    return "\n".join(out)


def slug(s):
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")[:50]
