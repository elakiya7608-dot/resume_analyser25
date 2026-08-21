import warnings
warnings.filterwarnings("ignore")

import google.generativeai as genai
import os
import json
import re
from dotenv import load_dotenv

load_dotenv()

api_key = os.getenv("GOOGLE_API_KEY")
genai.configure(api_key=api_key)

# =====================================================
# JSON EXTRACTOR — strips accidental markdown fences
# even with temperature=0, defensive parsing is wise
# =====================================================
def _extract_json(raw: str) -> dict:
    cleaned = re.sub(r"```(?:json)?", "", raw).strip()
    try:
        return json.loads(cleaned)
    except json.JSONDecodeError:
        pass
    match = re.search(r"\{.*\}", cleaned, re.DOTALL)
    if match:
        try:
            return json.loads(match.group())
        except json.JSONDecodeError:
            pass
    return {
        "status": "error",
        "message": "The AI returned a response that could not be parsed. Please try again.",
        "raw_response": raw[:500],
    }


# =====================================================
# INVALID / EMPTY RESUME MESSAGE MODEL
# (unchanged — used only for the empty/unreadable file case,
#  handled BEFORE the master screening call ever runs)
# =====================================================
SCHEMA_INVALID = '''{
    "status": "invalid",
    "message": "<your message here>"
}'''

EMPTY_MESSAGE_SYSTEM_INSTRUCTION = """
You are a professional ATS Resume Analyzer.

STRICT OUTPUT RULES:
RULE 1: Your ENTIRE response must be ONE valid JSON object. Nothing else.
RULE 2: Do NOT write any text before or after the JSON.
RULE 3: Do NOT use markdown or ```json fences.
RULE 4: Do NOT add extra keys beyond what the schema specifies.
RULE 5: Do NOT leave placeholder text — replace it with real content.

Violating any rule makes your response useless. Return ONLY the JSON object.
"""

message_model = genai.GenerativeModel(
    model_name="gemini-3.5-flash-lite",
    system_instruction=EMPTY_MESSAGE_SYSTEM_INSTRUCTION,
    generation_config=genai.GenerationConfig(temperature=0.0, top_p=1, top_k=1),
)


def _prompt_empty() -> str:
    return f"""
A user uploaded a resume file but NO TEXT could be extracted from it.
The file is blank, corrupted, or completely unreadable.

You MUST return ONLY this JSON structure, with the message field filled in:
{SCHEMA_INVALID}

Fill "message" with: A warm 1-2 sentence explanation that the file appears empty
and asks the user to upload a valid PDF or DOCX resume with actual text content.

Return ONLY the JSON. No other text.
"""


def _prompt_not_a_resume(text: str) -> str:
    return f"""
A user uploaded a document for resume analysis, but it does NOT appear to be a resume or CV.

Beginning of the extracted text:
---
{text[:600]}
---

You MUST return ONLY this JSON structure, with the message field filled in:
{SCHEMA_INVALID}

Fill "message" with: A polite 1-2 sentence explanation that this document does not
look like a resume, briefly describe what it seems to be, and ask the user to
upload their actual resume or CV.

Return ONLY the JSON. No other text.
"""


def get_empty_or_invalid_message(resume_text: str) -> dict:
    """
    Small, cheap LLM call used ONLY for the two soft-reject cases coming out
    of validator.py (empty file / doesn't look like a resume). This never
    runs the full master screening — there's nothing to screen yet.
    """
    text = (resume_text or "").strip()
    prompt = _prompt_empty() if not text else _prompt_not_a_resume(text)
    try:
        response = message_model.generate_content(prompt)
        if not (response and hasattr(response, "text") and response.text):
            return {"status": "error", "message": "The AI did not return a response. Please try again."}
        return _extract_json(response.text)
    except Exception as e:
        return {"status": "error", "message": f"An error occurred while contacting the AI service: {str(e)}"}


# =====================================================================
# STEP A — DYNAMIC SKILL LIST GENERATOR
# ---------------------------------------------------------------------
# Runs ONCE per job role, BEFORE any resumes are analyzed. HR reviews and
# confirms/edits the generated list; the confirmed list then becomes the
# fixed evaluation criteria fed into the master screening prompt for every
# resume in the batch (so every candidate is judged against the SAME
# skill list, not a fresh one generated per-resume).
# =====================================================================
SKILL_LIST_SYSTEM_INSTRUCTION = """
You are a technical hiring expert. Given a job role and an experience range,
list the top must-have technical skills for that role. Be specific and
practical (name actual languages, frameworks, tools, or methodologies — not
vague soft-skill phrases).

Return ONLY a JSON object of the exact shape:
{"skills": ["skill 1", "skill 2", ...]}

Return exactly 10 skills, ordered by importance (most important first).
No text before or after the JSON. No markdown fences.
"""

skill_list_model = genai.GenerativeModel(
    model_name="gemini-3.5-flash-lite",
    system_instruction=SKILL_LIST_SYSTEM_INSTRUCTION,
    generation_config=genai.GenerationConfig(temperature=0.2, top_p=1, top_k=1),
)


def generate_skill_list(job_role: str, min_exp, max_exp) -> dict:
    """
    Calls the LLM with:
      "For the role of {job_role} with {min}-{max} years experience, list
       the top 10 must-have technical skills required"

    Returns {"status": "ok", "skills": [...]} or {"status": "error", "message": ...}
    The caller (app.py) is responsible for showing this list to HR for
    confirmation BEFORE it is used as evaluation criteria.
    """
    role = (job_role or "").strip()
    if not role:
        return {"status": "error", "message": "Please enter a job role first."}

    prompt = (
        f"For the role of {role} with {min_exp}-{max_exp} years experience, "
        f"list the top 10 must-have technical skills required."
    )

    try:
        response = skill_list_model.generate_content(prompt)
        if not (response and hasattr(response, "text") and response.text):
            return {"status": "error", "message": "The AI did not return a response. Please try again."}

        result = _extract_json(response.text)
        skills = result.get("skills", [])
        if not isinstance(skills, list) or not skills:
            return {"status": "error", "message": "The AI could not generate a skill list for this role. Please try again or adjust the role title."}

        return {"status": "ok", "skills": [str(s).strip() for s in skills if str(s).strip()]}

    except Exception as e:
        return {"status": "error", "message": f"An error occurred while contacting the AI service: {str(e)}"}


# =====================================================================
# STEP B — MASTER SCREENING ENGINE (single LLM call, ALL controllers)
# ---------------------------------------------------------------------
# Every screening controller requested by the mentor's spec is executed
# INSIDE this one prompt: education/experience extraction, experience
# range filter, experience consistency, role relevance, employment gaps,
# job hopping, contextual skill match, skill-vs-experience realism,
# AI-generated-resume detection, buzzword overload, skill padding,
# score-with-deductions, prioritized red flags, and final verdict.
#
# Deliberately NOT handled by the LLM (left to plain Python instead,
# because they are deterministic / structural, not judgement calls):
#   - File Format Controller        -> st.file_uploader(type=...)
#   - Empty Resume Controller       -> validator.py
#   - Contact Info Validator        -> validator.py / candidate_parser.py
#   - Duplicate Resume Controller   -> dedup.py  (name + email matching)
#   - Auto Shortlist Controller     -> app.py (score >= 70 AND no Critical flags)
#   - Ranking & Leaderboard         -> app.py
# =====================================================================

SCHEMA_MASTER = '''{
    "education": {"degree": "<highest qualification>", "institution": "<institution name>", "passout_year": "<year or Not Found>"},
    "experience_summary": {
        "total_years_claimed": 0,
        "total_years_calculated": 0,
        "jobs": [
            {"company": "<name>", "title": "<title>", "start_date": "<e.g. Jan 2021 or 2021>", "end_date": "<e.g. Mar 2023, Present, or 2023>"}
        ]
    },
    "experience_gaps": [
        {"gap_months": 0, "between": "<date1> and <date2>", "detail": "<one sentence>"}
    ],
    "job_hopping": {
        "companies_last_2_years": 0,
        "avg_tenure_months": 0,
        "is_job_hopping": false,
        "assessment": "<one sentence>"
    },
    "experience_range_check": {"within_range": true, "message": "<one sentence>"},
    "controllers": {
        "education_relevance": {"status": "Pass", "detail": "<one sentence>"},
        "minimum_qualification": {"status": "Pass", "detail": "<one sentence>"},
        "passout_year_vs_experience": {"status": "Pass", "detail": "<one sentence>"},
        "institution_legitimacy": {"status": "Pass", "detail": "<one sentence>"},
        "experience_consistency": {"status": "Pass", "detail": "<one sentence>"},
        "role_relevance": {"status": "Pass", "detail": "<one sentence>"},
        "skill_vs_experience_level": {"status": "Pass", "detail": "<one sentence>"},
        "skill_vs_job_history": {"status": "Pass", "detail": "<one sentence>"},
        "certification_relevance": {"status": "Pass", "detail": "<one sentence>"},
        "internal_consistency": {"status": "Pass", "detail": "<one sentence>"}
    },
    "matched_skills": [],
    "missing_skills": [],
    "skill_assessment": "<one sentence — are required skills genuinely present with supporting context, or just buzzwords>",
    "ai_generated_check": {"verdict": "Real", "confidence": 0, "reasons": []},
    "buzzword_check": {"count": 0, "flagged": false, "buzzwords_found": []},
    "skill_padding_check": {"detected": false, "severity": "Low", "reason": "<one sentence>"},
    "score_breakdown": {
        "base_score": 0,
        "deductions": {
            "experience_mismatch": 0,
            "ai_generated": 0,
            "skill_padding": 0,
            "job_hopping": 0,
            "irrelevant_education": 0
        },
        "total_deduction": 0,
        "final_score": 0
    },
    "red_flags": {"critical": [], "warning": [], "info": []},
    "professional_feedback": "<2-3 sentences>",
    "candidate_suitability": "<1-2 sentences>",
    "suggestions": [],
    "final_verdict": "Recommended for Interview"
}'''

MASTER_SCREENING_SYSTEM_INSTRUCTION = """
You are an AI Resume Screening Engine inside an ATS product called ResumeIQ.

You are given a candidate's full resume text, a target job role, an
HR-confirmed list of required skills, and (optionally) an HR-required
experience range. Execute EVERY step below, in order, reasoning about
genuine relevance the way an experienced human recruiter would — do not
just spot keywords.

STEP 1 - Education Extraction
Extract the candidate's highest qualification (degree), institution name,
and passout/graduation year. If any field cannot be found, use "Not Found".

STEP 2 - Experience Extraction
Extract every job in the work history with company name, title, start
date, and end date (use "Present" for current roles). Also record the
total years of experience as CLAIMED by the candidate (if stated
explicitly) and as CALCULATED by summing the durations of every listed job.

STEP 3 - Employment Gap Detection
Sort jobs chronologically and compute the gap between the end of one role
and the start of the next. For any gap greater than 6 months, add an entry
to "experience_gaps" with the gap length in months and the two dates
involved.

STEP 4 - Job Hopping Detection
Count distinct companies worked at within the last 2 years of the
candidate's history and compute the average tenure per company in months.
If more than 3 companies in 2 years, set "is_job_hopping" to true.

STEP 5 - Experience Range Filter
If an HR-required experience range is supplied, check whether the
candidate's calculated total experience falls inside it. If not, set
"within_range" to false and write a message in the exact form:
"Candidate has {X} years experience. Required: {min}-{max} years".

STEP 6 - Experience Consistency
Compare calculated total experience (Step 2) against claimed total
experience. If they differ by more than 6 months, flag it in the
"experience_consistency" controller with status "Flagged" and a detail
exactly like: "Total experience does not match claimed years".

STEP 7 - Education & Role Relevance
Judge whether the highest qualification and the previous job titles /
companies are relevant to the target job role. Flag if the majority of
experience is from unrelated fields, or if the qualification is not
relevant to the role.

STEP 8 - Other Structural Controllers
Also judge, one controller each: minimum_qualification (meets the role's
implied minimum education), passout_year_vs_experience (flag
mathematically impossible combinations), institution_legitimacy (flag
unfamiliar/suspicious institution names for manual verification, do not
reject outright), skill_vs_experience_level (is claimed skill seniority
believable for the years of experience), skill_vs_job_history (would the
listed skills realistically have been used in the candidate's prior
roles), certification_relevance (relevant certs vs role, do not penalize
heavily for irrelevant ones), internal_consistency (any contradicting
dates/titles/claims within the resume itself).
RULE: mark a controller "Not Applicable" instead of "Flagged" when it
genuinely doesn't apply (e.g. a fresher has no job history to check for
role relevance or job hopping).

STEP 9 - Contextual Skill Match
Using the HR-confirmed required skill list provided below, determine which
skills are genuinely present in the resume with supporting context (real
projects/experience), not just listed as buzzwords. Populate
"matched_skills" and "missing_skills" using the exact skill names from the
required list.

STEP 10 - AI-Generated Resume Detection
Judge whether the resume reads as AI-generated: overly polished generic
language, absence of specific project details, uniform sentence structure,
lack of personal voice, buzzword overload without supporting evidence.
Return a verdict of exactly "Real", "Possibly AI Generated", or "Highly
Likely AI Generated", a confidence 0-100, and short reasons.

STEP 11 - Buzzword Overload
Count generic buzzwords used without supporting evidence (e.g. "dynamic",
"innovative", "synergistic", "results-driven", "strategic", "visionary",
"go-getter", "detail-oriented"). If more than 8 such buzzwords appear with
no supporting evidence, set "flagged" to true.

STEP 12 - Skill Padding Detection
Given the candidate's calculated years of experience and the number/variety
of skills listed, judge whether this is realistic, or whether skills are
listed without any supporting project or work context (padding). Return
"detected" (true/false), "severity" (Low/Medium/High), and a one-sentence
reason.

STEP 13 - Score With Deductions
Compute "base_score": an integer 0-100 from Step 9's contextual skill match
quality, role fit, and overall resume strength — as if authenticity issues
did not exist. THEN apply these EXACT deductions where applicable, and no
others:
  - experience_mismatch (Step 5 or Step 6 flagged): -15
  - ai_generated (Step 10 verdict is "Possibly AI Generated" or "Highly
    Likely AI Generated"): -20
  - skill_padding (Step 12 detected = true): -10
  - job_hopping (Step 4 is_job_hopping = true): -5
  - irrelevant_education (Step 7 education_relevance flagged): -15
Sum the applicable deductions into "total_deduction". "final_score" =
base_score - total_deduction, clamped between 0 and 100.

STEP 14 - Prioritized Red Flag Summary
Compile every issue raised by any step above into "red_flags", split into
three priority buckets:
  - "critical": experience_range_check failed, experience_consistency
    flagged with a large mismatch, "Highly Likely AI Generated", or any
    other severe authenticity/eligibility issue.
  - "warning": job hopping, skill padding (Medium/High severity),
    employment gaps, buzzword overload, "Possibly AI Generated".
  - "info": minor notes worth a human glance (e.g. unfamiliar institution
    name, a single short gap, low-severity skill padding).
Each entry is one short, specific sentence. Use an empty list for a bucket
with nothing to report.

STEP 15 - Final Verdict
Based on everything above, give exactly one verdict: "Recommended for
Interview", "Review Needed", or "Not Suitable". Any critical red flag
should generally rule out "Recommended for Interview".

RULES:
RULE 1: Base every judgment ONLY on the resume text, job role, required
skill list, and experience range provided. Never invent facts not present.
RULE 2: Your ENTIRE response must be ONE valid JSON object matching the
supplied schema exactly. Nothing else.
RULE 3: Do NOT write any text before or after the JSON. Do NOT use
markdown, ```json fences, or extra keys beyond the schema.
RULE 4: All score fields must be integers. "final_score" must be 0-100.
RULE 5: Every controller in "controllers" must appear in the output, even
when the result is "Pass".

Violating any rule makes your response useless. Return ONLY the JSON object.
"""

master_screening_model = genai.GenerativeModel(
    model_name="gemini-3.5-flash-lite",
    system_instruction=MASTER_SCREENING_SYSTEM_INSTRUCTION,
    generation_config=genai.GenerationConfig(temperature=0.0, top_p=1, top_k=1),
)


def _prompt_master_screening(resume_text: str, job_role: str, required_skills: list, min_exp, max_exp) -> str:
    skills_str = ", ".join(required_skills) if required_skills else "(none supplied)"
    exp_line = ""
    if (min_exp not in (None, "", "0")) or (max_exp not in (None, "", "0")):
        exp_line = f"HR-Required Experience Range: {min_exp}-{max_exp} years\n"

    return f"""
Evaluate this candidate for the role below by executing every step described
in your system instructions.

Target Job Role: {job_role}
HR-Confirmed Required Skills: {skills_str}
{exp_line}
--- CANDIDATE RESUME TEXT START ---
{resume_text}
--- CANDIDATE RESUME TEXT END ---

You MUST return ONLY this JSON structure with every field filled in for real:
{SCHEMA_MASTER}

Return ONLY the JSON. No other text.
"""


def get_master_screening_report(resume_text: str, job_role: str, required_skills: list,
                                 min_exp=None, max_exp=None) -> dict:
    """
    Runs the full master-controller prompt for a single resume against the
    HR-confirmed job role, required skill list, and (optional) experience
    range. Returns a structured report covering every screening controller.
    """
    text = (resume_text or "").strip()
    role = (job_role or "").strip()

    if not text:
        return {"status": "invalid", "message": "No resume text was found to evaluate."}
    if not role:
        return {"status": "invalid", "message": "No job role was provided. Please generate and confirm a skill list before analyzing."}

    prompt = _prompt_master_screening(text, role, required_skills or [], min_exp, max_exp)

    try:
        response = master_screening_model.generate_content(prompt)

        if not (response and hasattr(response, "text") and response.text):
            return {"status": "error", "message": "The AI did not return a response. Please try again."}

        raw = response.text
        result = _extract_json(raw)

        # ── Post-parse validation / safe defaults ──────────────────────
        score_breakdown = result.setdefault("score_breakdown", {})
        try:
            score_breakdown["final_score"] = max(0, min(100, int(score_breakdown.get("final_score", 0))))
        except (ValueError, TypeError):
            score_breakdown["final_score"] = 0

        result.setdefault("education", {})
        result.setdefault("experience_summary", {})
        result.setdefault("experience_gaps", [])
        result.setdefault("job_hopping", {})
        result.setdefault("experience_range_check", {"within_range": True, "message": ""})
        result.setdefault("controllers", {})
        result.setdefault("matched_skills", [])
        result.setdefault("missing_skills", [])
        result.setdefault("ai_generated_check", {"verdict": "Real", "confidence": 0, "reasons": []})
        result.setdefault("buzzword_check", {"count": 0, "flagged": False, "buzzwords_found": []})
        result.setdefault("skill_padding_check", {"detected": False, "severity": "Low", "reason": ""})
        result.setdefault("red_flags", {"critical": [], "warning": [], "info": []})
        result.setdefault("professional_feedback", "No feedback available.")
        result.setdefault("candidate_suitability", "No suitability analysis available.")
        result.setdefault("suggestions", [])

        red_flags = result["red_flags"]
        if not isinstance(red_flags, dict):
            red_flags = {"critical": [], "warning": [], "info": []}
        for bucket in ("critical", "warning", "info"):
            red_flags.setdefault(bucket, [])
        result["red_flags"] = red_flags

        allowed_verdicts = {"Recommended for Interview", "Review Needed", "Not Suitable"}
        if result.get("final_verdict") not in allowed_verdicts:
            s = score_breakdown["final_score"]
            has_critical = bool(red_flags["critical"])
            if has_critical:
                result["final_verdict"] = "Not Suitable" if s < 50 else "Review Needed"
            else:
                result["final_verdict"] = (
                    "Recommended for Interview" if s >= 70
                    else "Review Needed" if s >= 50
                    else "Not Suitable"
                )

        # Backward-compatible aliases so existing UI code paths keep working
        result["overall_score"] = score_breakdown["final_score"]
        result["resume_score"] = score_breakdown["final_score"]
        result["has_critical_flags"] = bool(red_flags["critical"])

        return result

    except Exception as e:
        return {"status": "error", "message": f"An error occurred while contacting the AI service: {str(e)}"}