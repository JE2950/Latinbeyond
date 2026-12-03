"""Assemble every book into encrypted data files for the static site.

Usage: LB_PASS=... python3 build.py   (the passphrase is never written to disk)
"""
import json, os, gzip, base64, hashlib, sys, re, time
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC
from cryptography.hazmat.primitives import hashes

SITE = "/home/claude/latinbeyond"
OUT = f"{SITE}/data"
ITER = 250000


def derive(pw, salt):
    return PBKDF2HMAC(algorithm=hashes.SHA256(), length=32, salt=salt, iterations=ITER).derive(pw.encode())


def seal(key, obj):
    raw = gzip.compress(json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode(), 9)
    iv = os.urandom(12)
    ct = AESGCM(key).encrypt(iv, raw, None)
    return base64.b64encode(iv + ct).decode()


def stats(book):
    ex = items = 0
    for c in book["chapters"]:
        for s in c["sections"]:
            for b in s["blocks"]:
                if b["type"] == "ex":
                    ex += 1
                    items += len(b["items"]) if b.get("items") else 1
    vocab = sum(len(c.get("vocab", [])) for c in book["chapters"])
    return {"exercises": ex, "questions": items, "vocab": vocab}


def assign_ids(book):
    for c in book["chapters"]:
        for i, s in enumerate(c["sections"]):
            s["id"] = f'{c["id"]}~{i}'
        for j, v in enumerate(c.get("vocab", [])):
            v["id"] = f'{c["id"]}~v{j}'


def main():
    pw = os.environ.get("LB_PASS")
    if not pw:
        sys.exit("set LB_PASS")
    books = json.load(open("/home/claude/build/books.json"))
    meta_path = f"{OUT}/meta.json"
    os.makedirs(OUT, exist_ok=True)
    salt = os.urandom(16)
    if os.path.exists(meta_path):  # keep the salt so devices stay unlocked
        salt = base64.b64decode(json.load(open(meta_path))["salt"])
    key = derive(pw, salt)
    index = []
    for b in books:
        assign_ids(b)
        st = stats(b)
        fname = f'{b["id"]}.enc'
        open(f"{OUT}/{fname}", "w").write(seal(key, b))
        index.append({"id": b["id"], "title": b["title"], "short": b.get("short", b["title"]),
                      "level": b.get("level", ""), "blurb": b.get("blurb", ""), "file": fname,
                      "chapters": [{"id": c["id"], "title": c["title"], "sub": c.get("sub", ""),
                                    "n": sum(len(x["items"]) if x.get("items") else 1 for s in c["sections"] for x in s["blocks"] if x["type"] == "ex"),
                                    "v": len(c.get("vocab", []))} for c in b["chapters"]],
                      **st})
    ver = time.strftime("%Y%m%d%H%M%S")
    open(f"{OUT}/index.enc", "w").write(seal(key, {"books": index, "version": ver}))
    check = seal(key, {"ok": True})
    json.dump({"salt": base64.b64encode(salt).decode(), "iter": ITER, "check": check, "version": ver},
              open(meta_path, "w"))
    for i in index:
        print(f'{i["id"]:8} {i["exercises"]:4} ex {i["questions"]:5} q {i["vocab"]:4} vocab  {os.path.getsize(OUT + "/" + i["file"])//1024} KB')


if __name__ == "__main__":
    main()
