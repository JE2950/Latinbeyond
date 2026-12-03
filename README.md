# Latin Beyond

A private revision app for working back through my Latin books: read the notes, answer the exercises, get them marked against the books' own answer keys, and review what I got wrong on a spaced schedule.

Live at **https://je2950.github.io/latinbeyond/**. Add it to the home screen on iPhone or iPad for a full-screen app.

## Privacy

The books are copyright and I bought them for my own use. Their text is **not** in this repo in readable form. Everything in `data/*.enc` is encrypted (AES-256-GCM, key derived from a passphrase with PBKDF2-SHA256), so the public repo exposes code only. Each device asks for the passphrase once.

## Progress across devices

Progress saves in the browser at once. To share it between phone, iPad and laptop, paste a GitHub token with **gist** scope only into Settings on each device. The app keeps progress in one private gist (`latinbeyond-progress.json`) and merges by timestamp, so answers made offline on one device are not lost.

## What it does

- **Topics**: each chapter's notes, tables and revision boxes, in book order, with that topic's exercises underneath.
- **Exercises**: type an answer and press Check. Latin answers are marked without regard to word order; English answers accept every slash alternative in the key; a one-letter slip counts as close, not wrong. You can always overrule the marking.
- **Ask Claude** (optional): with an Anthropic API key in Settings, translations can be marked by Claude against the book's model answer.
- **Review**: anything wrong or close comes back after 1, 3, 7, 16 days, answerable on the review page itself, and drops out once right.
- **Mixed practice**: twelve questions drawn from across a chapter or book, unanswered and weak ones first.
- **Drafts**: half-typed answers save as you type and follow you to your other devices.
- **Quick look**: search every topic in every book.
- **Vocab**: each chapter's word list as typed tests (both directions) or flip cards, on the same spaced schedule.

## Rebuilding the content

The build scripts and the plain-text extraction stay off GitHub. `build.py` reads the books, writes `data/*.enc`, and keeps the salt so devices stay unlocked between builds.
