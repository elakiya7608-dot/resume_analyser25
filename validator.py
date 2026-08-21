"""
validator.py — Resume Validator for ResumeIQ
Validates whether an uploaded document is a genuine resume/CV before analysis.

Design: instead of relying on keyword presence alone (easily triggered by any
document that merely *talks about* skills/experience/education), this
validator requires structural evidence that only real resumes tend to have:
  - contact info (mandatory)
  - actual section headings, on their own line, not just mentioned in prose
  - short, fragment-like lines rather than narrative paragraphs
It also fingerprints common non-resume document types so it can reject
confidently and explain why, no matter what kind of file was uploaded.
"""

import re
import io
import os
import tempfile
from typing import Tuple, List, Dict

from resume import extract_text_from_pdf, extract_text_from_docx
from ocr_helper import extract_text_from_scanned_pdf, extract_text_from_docx_images


# ---------------------------------------------------------------------------
# 1. Canonical resume SECTION HEADERS — matched only as STANDALONE lines
#    (i.e. a line containing *just* the header, like real resume formatting),
#    not as a word appearing mid-sentence. This is what makes the check hard
#    to fake by accident: an internship report, essay, or invoice will not
#    have a line that is *just* "EDUCATION" or "SKILLS".
# ---------------------------------------------------------------------------
SECTION_HEADER_PATTERNS = [
    r'^(career\s+)?objective$',
    r'^(professional\s+|career\s+)?summary$',
    r'^profile$',
    r'^(personal\s+)?(about\s+me)$',
    r'^(work\s+|professional\s+)?experience$',
    r'^employment\s+history$',
    r'^educ(ation|ational qualifications?)$',
    r'^academic\s+background$',
    r'^(technical\s+|key\s+|core\s+)?skills$',
    r'^core\s+competenc(y|ies)$',
    r'^projects?$',
    r'^(personal|academic)\s+projects$',
    r'^certifications?$',
    r'^achievements?$',
    r'^awards?(\s*(&|and)\s*honou?rs?)?$',
    r'^publications?$',
    r'^languages?$',
    r'^hobbies(\s*(&|and)\s*interests)?$',
    r'^references?$',
    r'^contact(\s+info(rmation)?)?$',
    r'^declaration$',
]
MIN_SECTION_HEADERS_REQUIRED = 2

# ---------------------------------------------------------------------------
# 2. Negative document-type fingerprints. Each category is a set of phrases
#    that are highly distinctive of that document type. A single hit is
#    coincidence; 2+ hits from the SAME category is a strong structural
#    signal — this is what keeps it from ever nuking a real resume (which
#    won't cluster hits in any one of these categories).
# ---------------------------------------------------------------------------
NEGATIVE_DOCUMENT_CATEGORIES: Dict[str, List[str]] = {
    "report_or_documentation": [
        r'\btable of contents\b', r'\bexecutive summary\b', r'\bintern name\b',
        r'\bmentor\b', r'\bdocument version\b', r'\brevision history\b',
        r'\bprepared (by|for)\b', r'\bsubmitted to\b', r'\btraining documentation\b',
        r'\binternship (training|report)\b', r'\bweek\s*\d+\b',
        r'\bday\s*\d+\s*[-–—]', r'\bphase\s*\d+\b', r'\bproject report\b',
    ],
    "invoice_or_receipt": [
        r'\binvoice\s*(no|number|#)\b', r'\bbill(ed)? to\b', r'\btotal amount due\b',
        r'\bgstin\b', r'\bsubtotal\b', r'\btax invoice\b', r'\bpayment terms\b',
        r'\bpurchase order\b',
    ],
    "legal_or_contract": [
        r'\bhereby agrees?\b', r'\bparty of the (first|second) part\b',
        r'\bwitnesseth\b', r'\bin witness whereof\b', r'\bgoverning law\b',
        r'\bthis agreement\b', r'\bterms and conditions\b', r'\bindemnif',
    ],
    "academic_paper": [
        r'\babstract\b', r'\bintroduction\b.{0,200}\bmethodology\b',
        r'\breferences\b.{0,50}\[\d+\]', r'\bdoi:\s*10\.', r'\bjournal of\b',
        r'\bpeer[- ]reviewed\b', r'\bconclusion\b.{0,300}\breferences\b',
    ],
    "meeting_minutes_or_agenda": [
        r'\bminutes of meeting\b', r'\bagenda item\b', r'\baction items?\b',
        r'\battendees\b', r'\bnext steps\b.{0,100}\battendees\b',
    ],
    "letter_or_correspondence": [
        r'\bdear (sir|madam|sir/madam|mr\.|ms\.|mrs\.)\b',
        r'\byours (sincerely|faithfully|truly)\b', r'\bto whom it may concern\b',
    ],
}
MIN_NEGATIVE_HITS_TO_REJECT = 2

# ---------------------------------------------------------------------------
# 3. Resume keyword list — retained as a supporting (not primary) signal.
# ---------------------------------------------------------------------------
RESUME_KEYWORDS = [
    "email", "phone", "mobile", "linkedin", "github", "portfolio",
    "resume", "curriculum vitae", "career objective", "summary", "profile",
    "work experience", "professional experience", "experience", "internship",
    "job title", "designation", "educational qualification", "qualification",
    "bachelor's", "master's", "phd", "doctorate", "diploma", "gpa", "cgpa",
    "technical skills", "soft skills", "core competencies", "key skills",
    "certifications", "certified", "projects", "academic projects",
    "awards", "honours", "honors", "publications", "volunteering",
    "references", "fluent", "bilingual", "hobbies",
]
MIN_RESUME_KEYWORD_HITS = 3

EDUCATION_KEYWORDS = [
    "bachelor's", "bachelor of", "master's", "master of", "mba",
    "b.tech", "m.tech", "btech", "mtech", "b.sc", "m.sc", "bca", "mca",
    "b.e", "m.e", "phd", "doctorate", "diploma", "graduated", "graduation",
    "gpa", "cgpa", "degree", "university", "college",
]
SKILLS_KEYWORDS = [
    "technical skills", "soft skills", "core competencies", "key skills",
    "areas of expertise", "proficiencies", "programming languages",
    "skills", "tools", "technologies", "frameworks",
]

MIN_TEXT_LENGTH = 100
MAX_TEXT_LENGTH = 50_000
MIN_SCORE = 4

REASON_EMPTY              = "empty"
REASON_TOO_LONG           = "too_long"
REASON_NOT_RESUME         = "not_resume"
REASON_NO_CONTACT_INFO    = "no_contact_info"
REASON_LOOKS_LIKE_OTHER   = "looks_like_other_document_type"
REASON_TOO_PROSE_HEAVY    = "too_prose_heavy"


# ---------------------------------------------------------------------------
# Text extraction (unchanged)
# ---------------------------------------------------------------------------
def _extract_text(file_bytes: bytes, filename: str) -> str:
    text = ""
    ext = filename.lower().rsplit(".", 1)[-1]
    temp_path = None
    try:
        with tempfile.NamedTemporaryFile(delete=False, suffix="." + ext) as tmp:
            tmp.write(file_bytes)
            temp_path = tmp.name

        if ext == "pdf":
            try:
                text = extract_text_from_pdf(io.BytesIO(file_bytes))
            except Exception:
                text = ""
            # OCR fallback triggers not just on FULLY empty text, but also on
            # text that's suspiciously short (< MIN_TEXT_LENGTH). Design-heavy
            # PDF templates (Canva-style resumes with columns, photos, boxes)
            # often make pdfplumber extract a small garbled fragment instead
            # of nothing at all — which would silently skip OCR and get the
            # resume wrongly rejected as "empty". Keep whichever result is
            # longer instead of blindly overwriting.
            if len(text.strip()) < MIN_TEXT_LENGTH:
                try:
                    ocr_text = extract_text_from_scanned_pdf(temp_path)
                except Exception:
                    ocr_text = ""
                if len(ocr_text.strip()) > len(text.strip()):
                    text = ocr_text
        elif ext in ("docx", "doc"):
            try:
                text = extract_text_from_docx(io.BytesIO(file_bytes))
            except Exception:
                text = ""
            if len(text.strip()) < MIN_TEXT_LENGTH:
                try:
                    ocr_text = extract_text_from_docx_images(temp_path)
                except Exception:
                    ocr_text = ""
                if len(ocr_text.strip()) > len(text.strip()):
                    text = ocr_text
    finally:
        if temp_path and os.path.exists(temp_path):
            try:
                os.remove(temp_path)
            except Exception:
                pass
    return text


# ---------------------------------------------------------------------------
# Structural checks
# ---------------------------------------------------------------------------
def _find_section_headers(raw_text: str) -> List[str]:
    """Section headers must appear as their OWN line (real resume formatting),
    not merely as a word inside a paragraph."""
    found = []
    for line in raw_text.split("\n"):
        clean = line.strip().strip(":").lower()
        if not clean or len(clean) > 40:
            continue
        for pattern in SECTION_HEADER_PATTERNS:
            if re.match(pattern, clean):
                found.append(clean)
                break
    return list(dict.fromkeys(found))  # de-dup, keep order


def _negative_category_hits(text_lower: str) -> Dict[str, List[str]]:
    results = {}
    for category, patterns in NEGATIVE_DOCUMENT_CATEGORIES.items():
        hits = [p for p in patterns if re.search(p, text_lower, flags=re.DOTALL)]
        if hits:
            results[category] = hits
    return results


def _prose_density(raw_text: str) -> float:
    """Fraction of non-empty lines that read like full prose sentences
    (long, multi-clause) rather than short resume-style fragments/bullets.
    Resumes: short lines ('Python, SQL, AWS', 'B.Tech in CS, 2022').
    Reports/essays/letters: long flowing sentences."""
    lines = [l.strip() for l in raw_text.split("\n") if l.strip()]
    if not lines:
        return 0.0
    long_lines = sum(1 for l in lines if len(l.split()) > 22)
    return long_lines / len(lines)


def _has_email(text_lower: str) -> bool:
    return bool(re.search(r'[a-z0-9._%+\-]+@[a-z0-9.\-]+\.[a-z]{2,}', text_lower))


def _has_phone(text_lower: str) -> bool:
    return bool(re.search(r'(\+?\d[\d\s\-().]{7,}\d)', text_lower))


def _count_resume_keyword_hits(text_lower: str) -> Tuple[int, list]:
    hits = [kw for kw in RESUME_KEYWORDS if re.search(r'\b' + re.escape(kw) + r'\b', text_lower)]
    return len(hits), hits


def _compute_score(text_lower: str) -> Tuple[int, dict]:
    score = 0
    breakdown = {"email": False, "phone": False, "education": False, "skills": False}
    if _has_email(text_lower):
        score += 2; breakdown["email"] = True
    if _has_phone(text_lower):
        score += 2; breakdown["phone"] = True
    if any(re.search(r'\b' + re.escape(kw) + r'\b', text_lower) for kw in EDUCATION_KEYWORDS):
        score += 2; breakdown["education"] = True
    if any(re.search(r'\b' + re.escape(kw) + r'\b', text_lower) for kw in SKILLS_KEYWORDS):
        score += 2; breakdown["skills"] = True
    return score, breakdown


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------
def validate_resume(file_bytes: bytes, filename: str) -> Tuple[bool, str, dict]:
    raw_text   = _extract_text(file_bytes, filename)
    text_lower = raw_text.lower().strip()

    details = {
        "filename": filename,
        "text_length": len(text_lower),
        "resume_keywords_found": [],
        "section_headers_found": [],
        "negative_categories_found": {},
        "prose_density": 0.0,
        "score": 0,
        "score_breakdown": {},
        "has_contact_info": False,
        "reason": None,
    }

    # 1. Empty / unreadable
    if len(text_lower) < MIN_TEXT_LENGTH:
        details["reason"] = REASON_EMPTY
        return False, "The uploaded document appears to be empty or could not be read.", details

    # 2. Too long
    if len(text_lower) > MAX_TEXT_LENGTH:
        details["reason"] = REASON_TOO_LONG
        return False, ("❌ The uploaded document is too long to be a resume. "
                        "Resumes are typically 1–3 pages. Please upload the correct file."), details

    # 3. Non-resume document-type fingerprint — checked early so it can
    #    reject confidently with a specific reason, whatever the file type.
    neg_hits = _negative_category_hits(text_lower)
    details["negative_categories_found"] = neg_hits
    worst_category = max(neg_hits, key=lambda c: len(neg_hits[c]), default=None)
    if worst_category and len(neg_hits[worst_category]) >= MIN_NEGATIVE_HITS_TO_REJECT:
        details["reason"] = REASON_LOOKS_LIKE_OTHER
        label = worst_category.replace("_", " ")
        return False, (
            f"❌ This looks like a {label} document, not a resume "
            f"(matched {len(neg_hits[worst_category])} distinctive markers of that document type)."
        ), details

    # 4. Contact info — mandatory gate. Almost every genuine resume has one.
    has_email, has_phone = _has_email(text_lower), _has_phone(text_lower)
    details["has_contact_info"] = has_email or has_phone
    if not details["has_contact_info"]:
        details["reason"] = REASON_NO_CONTACT_INFO
        return False, (
            "❌ No email address or phone number was found anywhere in the document. "
            "Genuine resumes almost always include contact details."
        ), details

    # 5. Structural section headers — must appear as standalone lines.
    headers = _find_section_headers(raw_text)
    details["section_headers_found"] = headers

    # 6. Resume keyword hits — supporting signal only.
    resume_hits, resume_found = _count_resume_keyword_hits(text_lower)
    details["resume_keywords_found"] = resume_found

    # 7. Prose density — resumes are fragment/bullet-heavy, not paragraph-heavy.
    prose_ratio = _prose_density(raw_text)
    details["prose_density"] = round(prose_ratio, 2)

    # 8. Score (email/phone/education/skills)
    score, score_breakdown = _compute_score(text_lower)
    details["score"] = score
    details["score_breakdown"] = score_breakdown

    # --- Final decision: needs structural evidence, not just keyword luck ---
    structurally_resume_like = len(headers) >= MIN_SECTION_HEADERS_REQUIRED
    keyword_evidence_ok = resume_hits >= MIN_RESUME_KEYWORD_HITS and score >= MIN_SCORE
    not_too_prose_heavy = prose_ratio <= 0.35   # >35% long flowing lines = reads like prose, not a resume

    if not not_too_prose_heavy:
        details["reason"] = REASON_TOO_PROSE_HEAVY
        return False, (
            "❌ The document reads like flowing prose (paragraphs/narrative sentences) "
            "rather than the short, section-based format of a resume."
        ), details

    if not structurally_resume_like:
        details["reason"] = REASON_NOT_RESUME
        return False, (
            f"❌ The document does not have recognizable resume section headings "
            f"(found {len(headers)}; need at least {MIN_SECTION_HEADERS_REQUIRED}, "
            f"e.g. Education, Experience, Skills, Projects as standalone headings)."
        ), details

    if not keyword_evidence_ok:
        details["reason"] = REASON_NOT_RESUME
        missing = [f for f, found in score_breakdown.items() if not found]
        return False, (
            f"❌ The document does not appear to be a resume "
            f"(keyword hits: {resume_hits}, score: {score}/8, missing: {', '.join(missing)})."
        ), details

    # 9. Passed all gates
    return True, (
        f"✅ Document validated as a resume "
        f"(headers: {len(headers)}, keywords: {resume_hits}, score: {score}/8)."
    ), details