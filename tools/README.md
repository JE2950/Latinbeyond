# Content build (no book text here)

These scripts turn the books (kept privately, outside this repo) into the encrypted `data/*.enc` files.

1. Unzip the three epubs and put the PDFs and keys where `common.py` expects them (`UP`, `EPUB`).
2. `python3 assemble.py` writes a plaintext `books.json` beside the scripts. Never commit it.
3. `LB_PASS='…' python3 build.py` encrypts everything into `../data/`, keeping the existing salt so devices stay unlocked.
