"""Run every parser and write books.json (plaintext, stays in the build folder)."""
import json, sys, importlib
sys.path.insert(0, "/home/claude/build")


def ref_chapter(cid, title, secs):
    return {"id": cid, "title": title, "sub": "Reference", "ref": True,
            "sections": [{"title": s["title"], "blocks": [{"type": "notes", "html": s["html"]}]} for s in secs],
            "vocab": []}


def vocab_chapter(cid, title, words):
    return {"id": cid, "title": title, "sub": "Full word list", "ref": True, "sections": [], "vocab": words}


def l2g():
    import parse_l2g as P
    out = []
    meta = {1: ("Latin to GCSE, Part 1", "L2G 1", "Chapters 1–6: nouns, verbs, the cases, tenses and first constructions"),
            2: ("Latin to GCSE, Part 2", "L2G 2", "Chapters 7–12: passive, participles, subjunctive constructions and revision sentences")}
    for p in (1, 2):
        bk = P.parse_part(p)
        t, s, blurb = meta[p]
        bk.update({"id": f"l2g{p}", "title": t, "short": s, "level": "GCSE", "blurb": blurb})
        bk["chapters"].append(ref_chapter(f"l2g{p}-ref", "Reference grammar", P.ref_grammar(p)))
        bk["chapters"].append(vocab_chapter(f"l2g{p}-voc", "Latin–English vocabulary", P.vocab_from_appendix(p)))
        out.append(bk)
    return out


def main():
    books = []
    books += l2g()
    for mod in ("parse_egl", "parse_stories", "parse_lbg", "parse_pc"):
        try:
            m = importlib.import_module(mod)
        except ModuleNotFoundError:
            continue
        books += m.books()
    json.dump(books, open("/home/claude/build/books.json", "w"), ensure_ascii=False)
    print("books:", [b["id"] for b in books])


if __name__ == "__main__":
    main()
