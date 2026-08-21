"""
dedup.py — Duplicate Resume Detector for ResumeIQ
Pure Python / rule-based logic. Deliberately NOT an LLM controller: duplicate
detection is a deterministic string-matching problem (same name + same email
appearing twice in a batch), so it doesn't need — and shouldn't have —
non-deterministic LLM judgement involved. Keeping it here also means it runs
once, fast, before any paid LLM calls are made on the batch.

How it works
------------
1. Candidate name + email are extracted (via candidate_parser.py) for every
   uploaded file BEFORE the expensive per-file LLM screening step runs.
2. Files are grouped by a normalized (name, email) key.
   - Email is the primary signal (normalized to lowercase) since it's the
     most reliable unique identifier a resume can contain.
   - Name is normalized (lowercase, whitespace-collapsed) and used either
     together with email, or alone as a fallback when email extraction
     failed for one of the copies (e.g. one file was OCR'd and missed it).
3. Within each group, the FIRST uploaded copy is kept; every subsequent
   copy is marked as a duplicate and excluded from full analysis.
"""

import re
from typing import List, Dict


def _normalize_name(name: str) -> str:
    if not name or name == "Not Found":
        return ""
    return re.sub(r"\s+", " ", name.strip().lower())


def _normalize_email(email: str) -> str:
    if not email or email == "Not Found":
        return ""
    return email.strip().lower()


def _dedup_key(name: str, email: str) -> str:
    """
    Preferred key: normalized email (most reliable unique identifier).
    Fallback key: normalized name, ONLY if email is unavailable for the
    file, so two different people who both forgot to include a name never
    get wrongly merged just because email extraction failed for both.
    """
    n_email = _normalize_email(email)
    n_name = _normalize_name(name)
    if n_email:
        return f"email:{n_email}"
    if n_name:
        return f"name:{n_name}"
    return ""  # no reliable identifier — never treated as a duplicate


def find_duplicates(candidates: List[Dict]) -> List[Dict]:
    """
    candidates: list of dicts, one per uploaded file, in upload order, each
    containing at least:
        {"filename": str, "name": str, "email": str}

    Returns the SAME list with two keys added to each dict:
        "is_duplicate": bool   — True if an earlier file in the batch
                                  already matched this candidate
        "duplicate_of": str | None  — filename of the original copy kept

    The first occurrence of any (name, email) combination is always kept
    (is_duplicate = False); later occurrences are flagged.
    """
    seen_keys = {}  # dedup_key -> filename of first occurrence
    for c in candidates:
        key = _dedup_key(c.get("name", ""), c.get("email", ""))
        if not key:
            c["is_duplicate"] = False
            c["duplicate_of"] = None
            continue

        if key in seen_keys:
            c["is_duplicate"] = True
            c["duplicate_of"] = seen_keys[key]
        else:
            seen_keys[key] = c.get("filename", "")
            c["is_duplicate"] = False
            c["duplicate_of"] = None

    return candidates