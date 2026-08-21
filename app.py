import streamlit as st
from resume import extract_text_from_pdf, extract_text_from_docx
from ocr_helper import (
    extract_text_from_scanned_pdf,
    extract_text_from_docx_images
)
from candidate_parser import (
    extract_name,
    extract_email,
    extract_phone,
    extract_experience
)
from api_helper import (
    get_empty_or_invalid_message,
    generate_skill_list,
    get_master_screening_report,
)
from validator import validate_resume
from dedup import find_duplicates
import pandas as pd
import io
import os
import tempfile
from dotenv import load_dotenv

# =====================================================
# LOAD ENVIRONMENT VARIABLES
# =====================================================
load_dotenv(dotenv_path=".env")

GOOGLE_API_KEY = os.getenv("GOOGLE_API_KEY")

if not GOOGLE_API_KEY:
    st.error("❌ GOOGLE_API_KEY not found in .env file")
    st.stop()

# =====================================================
# PAGE CONFIG
# =====================================================
st.set_page_config(
    page_title="ResumeIQ – AI Resume Analyzer",
    page_icon="🤖",
    layout="wide"
)

# =====================================================
# GLOBAL STYLES
# =====================================================
st.markdown("""
    <style>
        html, body, [class*="css"] { font-family: 'Segoe UI', sans-serif; }

        .main-header {
            background: linear-gradient(135deg, #1a1a2e 0%, #16213e 50%, #0f3460 100%);
            padding: 2rem 2.5rem; border-radius: 16px; margin-bottom: 1.5rem; color: white;
        }
        .main-header h1 { font-size: 2.4rem; font-weight: 800; margin: 0; letter-spacing: -0.5px; color: #ffffff !important; }
        .main-header p { color: #94a3b8; margin: 0.4rem 0 0 0; font-size: 1rem; }

        .info-card {
            background: #f8fafc; border: 1px solid #e2e8f0; border-radius: 12px;
            padding: 1.2rem 1.5rem; margin-bottom: 1rem;
        }
        .info-card .label {
            font-size: 0.75rem; font-weight: 700; text-transform: uppercase;
            letter-spacing: 0.08em; color: #64748b; margin-bottom: 0.2rem;
        }
        .info-card .value { font-size: 1rem; font-weight: 600; color: #1e293b; }

        .badge-green {
            display: inline-block; background: #dcfce7; color: #166534; border: 1px solid #bbf7d0;
            padding: 5px 12px; border-radius: 999px; font-size: 0.82rem; font-weight: 600; margin: 3px 4px 3px 0;
        }
        .badge-red {
            display: inline-block; background: #fee2e2; color: #991b1b; border: 1px solid #fecaca;
            padding: 5px 12px; border-radius: 999px; font-size: 0.82rem; font-weight: 600; margin: 3px 4px 3px 0;
        }
        .badge-blue {
            display: inline-block; background: #dbeafe; color: #1e40af; border: 1px solid #bfdbfe;
            padding: 5px 12px; border-radius: 999px; font-size: 0.82rem; font-weight: 600; margin: 3px 4px 3px 0;
        }

        .validation-error {
            background: #fff1f2; border: 2px solid #fda4af; border-radius: 12px;
            padding: 1.2rem 1.5rem; margin: 1rem 0; color: #881337;
        }
        .validation-error .v-title { font-size: 1rem; font-weight: 700; margin-bottom: 0.4rem; }
        .validation-error .v-msg { font-size: 0.92rem; line-height: 1.6; }

        .dup-notice {
            background: #fef9c3; border: 2px solid #fde047; border-radius: 12px;
            padding: 1rem 1.5rem; margin: 1rem 0; color: #713f12; font-weight: 600;
        }

        .section-title {
            font-size: 1rem; font-weight: 700; color: #1e293b; margin-bottom: 0.75rem;
            padding-bottom: 0.4rem; border-bottom: 2px solid #e2e8f0;
        }

        .shortlisted-badge {
            background: linear-gradient(90deg, #22c55e, #16a34a); color: white; padding: 4px 14px;
            border-radius: 999px; font-size: 0.8rem; font-weight: 700; display: inline-block; margin-left: 0.5rem;
        }

        .styled-divider { border: none; border-top: 1px solid #e2e8f0; margin: 1.5rem 0; }

        [data-testid="stSidebar"] { background: #0f172a; }
        [data-testid="stSidebar"] * { color: #e2e8f0 !important; }
        [data-testid="stSidebar"] h1, [data-testid="stSidebar"] h2, [data-testid="stSidebar"] h3 { color: #f8fafc !important; }

        .badge-sidebar-kw {
            display: inline-block; background: #1e3a5f; color: #7dd3fc !important; border: 1px solid #38bdf8;
            padding: 4px 11px; border-radius: 999px; font-size: 0.78rem; font-weight: 600; margin: 3px 4px 3px 0;
        }

        .stTabs [data-baseweb="tab-list"] { gap: 6px; background: #f1f5f9; padding: 4px; border-radius: 10px; }
        .stTabs [data-baseweb="tab"] { border-radius: 8px; padding: 8px 20px; font-weight: 600; font-size: 0.9rem; color: #64748b; }
        .stTabs [aria-selected="true"] { background: white; color: #0f3460 !important; box-shadow: 0 1px 4px rgba(0,0,0,0.12); }

        .feedback-box {
            background: #f0f9ff; border-left: 4px solid #0ea5e9; border-radius: 0 10px 10px 0;
            padding: 1rem 1.25rem; color: #0c4a6e; font-size: 0.95rem; line-height: 1.6; margin-bottom: 1rem;
        }
        .suitability-box {
            background: #f0fdf4; border-left: 4px solid #22c55e; border-radius: 0 10px 10px 0;
            padding: 1rem 1.25rem; color: #14532d; font-size: 0.95rem; line-height: 1.6; margin-bottom: 1rem;
        }
        .suggestion-item {
            background: #fefce8; border-left: 4px solid #eab308; border-radius: 0 8px 8px 0;
            padding: 0.6rem 1rem; margin-bottom: 0.5rem; color: #713f12; font-size: 0.9rem;
        }

        .flag-critical {
            background: #fee2e2; border-left: 4px solid #dc2626; border-radius: 0 8px 8px 0;
            padding: 0.6rem 1rem; margin-bottom: 0.5rem; color: #7f1d1d; font-size: 0.9rem; font-weight: 600;
        }
        .flag-warning {
            background: #fef3c7; border-left: 4px solid #d97706; border-radius: 0 8px 8px 0;
            padding: 0.6rem 1rem; margin-bottom: 0.5rem; color: #78350f; font-size: 0.9rem;
        }
        .flag-info {
            background: #e0f2fe; border-left: 4px solid #0284c7; border-radius: 0 8px 8px 0;
            padding: 0.6rem 1rem; margin-bottom: 0.5rem; color: #0c4a6e; font-size: 0.9rem;
        }

        .score-high  { color: #16a34a; font-weight: 800; font-size: 2.5rem; }
        .score-mid   { color: #d97706; font-weight: 800; font-size: 2.5rem; }
        .score-low   { color: #dc2626; font-weight: 800; font-size: 2.5rem; }

        .upload-section {
            background: #f8fafc; border: 2px dashed #cbd5e1; border-radius: 14px;
            padding: 1.5rem; margin-bottom: 1.5rem;
        }

        .metric-card {
            background: white; border: 1px solid #e2e8f0; border-radius: 12px;
            padding: 1rem 1.25rem; text-align: center;
        }
        .metric-card .metric-num { font-size: 2rem; font-weight: 800; color: #0f3460; }
        .metric-card .metric-lbl {
            font-size: 0.78rem; font-weight: 600; text-transform: uppercase;
            letter-spacing: 0.06em; color: #94a3b8; margin-top: 0.2rem;
        }
    </style>
""", unsafe_allow_html=True)


# =====================================================
# CUSTOM EXCEPTIONS
# =====================================================
class EmptyResumeError(Exception):
    pass


# =====================================================
# HELPER FUNCTIONS
# =====================================================
def render_badges(items, badge_class):
    html = "".join(f'<span class="{badge_class}">{item}</span>' for item in items)
    st.markdown(html, unsafe_allow_html=True)


def score_color_class(score):
    if score >= 80:
        return "score-high"
    elif score >= 50:
        return "score-mid"
    return "score-low"


def score_label(score):
    if score >= 80:
        return "🌟 Excellent Match"
    elif score >= 60:
        return "👍 Good Match"
    elif score >= 40:
        return "⚠️ Fair Match"
    return "❌ Low Match"


SHORTLIST_SCORE_THRESHOLD = 70


TEXT_LAYER_MIN_CHARS = 100  # below this, treat the text layer as unreliable and try OCR too


def extract_resume_text(file_bytes: bytes, filename: str) -> str:
    """
    Shared extraction pipeline (text layer, falls back to OCR).

    OCR runs whenever the primary text-layer extraction comes back either
    fully empty OR suspiciously short — design-heavy PDF templates (columns,
    photos, decorative boxes) often make pdfplumber return a small garbled
    fragment instead of nothing, which would otherwise skip OCR entirely and
    get a real resume misread as unreadable. Whichever result is longer wins.
    """
    ext = filename.lower().rsplit(".", 1)[-1]
    text = ""
    temp_path = None
    try:
        with tempfile.NamedTemporaryFile(delete=False, suffix="." + ext) as tmp:
            tmp.write(file_bytes)
            temp_path = tmp.name

        if ext == "pdf":
            text = extract_text_from_pdf(io.BytesIO(file_bytes))
            if len(text.strip()) < TEXT_LAYER_MIN_CHARS:
                ocr_text = extract_text_from_scanned_pdf(temp_path)
                if len(ocr_text.strip()) > len(text.strip()):
                    text = ocr_text
        elif ext == "docx":
            text = extract_text_from_docx(io.BytesIO(file_bytes))
            if len(text.strip()) < TEXT_LAYER_MIN_CHARS:
                ocr_text = extract_text_from_docx_images(temp_path)
                if len(ocr_text.strip()) > len(text.strip()):
                    text = ocr_text
    finally:
        if temp_path and os.path.exists(temp_path):
            try:
                os.remove(temp_path)
            except Exception:
                pass
    return text


def build_excel_export(df: pd.DataFrame) -> bytes:
    buffer = io.BytesIO()
    with pd.ExcelWriter(buffer, engine="openpyxl") as writer:
        df.to_excel(writer, index=False, sheet_name="Shortlist")
    return buffer.getvalue()


def build_pdf_export(df: pd.DataFrame, job_role: str) -> bytes:
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import landscape, A4
    from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Paragraph, Spacer
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.lib.units import cm

    buffer = io.BytesIO()
    doc = SimpleDocTemplate(buffer, pagesize=landscape(A4), topMargin=1.5 * cm, bottomMargin=1.5 * cm)
    styles = getSampleStyleSheet()
    elements = [
        Paragraph(f"ResumeIQ — Shortlisted Candidates ({job_role})", styles["Title"]),
        Spacer(1, 12),
    ]

    data = [list(df.columns)] + df.astype(str).values.tolist()
    table = Table(data, repeatRows=1)
    table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0f3460")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONTSIZE", (0, 0), (-1, -1), 8),
        ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#cbd5e1")),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f8fafc")]),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
    ]))
    elements.append(table)
    doc.build(elements)
    return buffer.getvalue()


# =====================================================
# SESSION STATE INIT
# =====================================================
st.session_state.setdefault("generated_skills", None)
st.session_state.setdefault("confirmed_skills", None)
st.session_state.setdefault("confirmed_job_role", None)
st.session_state.setdefault("confirmed_min_exp", None)
st.session_state.setdefault("confirmed_max_exp", None)


# =====================================================
# SIDEBAR
# =====================================================
with st.sidebar:
    st.markdown("## 🤖 ResumeIQ")
    st.markdown("**AI-Powered Resume Analysis**")
    st.markdown("---")

    with st.expander("ℹ️ About ResumeIQ", expanded=True):
        st.markdown("""
        **ResumeIQ** generates the required-skill list for your role,
        you confirm it, then every resume is screened against it by one
        master AI controller — covering education, experience, red flags,
        authenticity, and a final verdict.

        - 📄 PDF & DOCX support, with OCR for scanned files
        - 🎯 HR-confirmed, role-specific skill criteria
        - 🧠 One master AI screening pass per resume (20 controllers)
        - 🧬 Python-only duplicate detection (name + email)
        - 📊 Deduction-based scoring & prioritized red flags
        - 🏆 Auto shortlist (score ≥ 70, no critical flags)
        """)

    st.markdown("---")
    with st.expander("📊 Scoring Guide", expanded=False):
        st.markdown("""
        | Score | Rating |
        |-------|--------|
        | 80–100% | 🌟 Excellent |
        | 60–79%  | 👍 Good |
        | 40–59%  | ⚠️ Fair |
        | 0–39%   | ❌ Low |

        Candidates are **auto-shortlisted** when score ≥ **70%**
        AND they have **no critical red flags**.
        """)

    st.markdown("---")
    st.caption("Built with Streamlit + Google Gemini")


# =====================================================
# MAIN HEADER
# =====================================================
st.markdown("""
    <div class="main-header">
        <h1>🤖 ResumeIQ</h1>
        <p>Confirm the role's required skills, then upload resumes for instant AI-powered screening</p>
    </div>
""", unsafe_allow_html=True)


# =====================================================
# STEP 1 — JOB ROLE + EXPERIENCE RANGE → GENERATE SKILLS
# =====================================================
st.markdown('<div class="upload-section">', unsafe_allow_html=True)
st.markdown('<p class="section-title">🎯 Step 1 — Job Requirements</p>', unsafe_allow_html=True)

jr1, jr2, jr3 = st.columns([2, 1, 1])
with jr1:
    job_role_input = st.text_input("Job Role", placeholder="e.g. Backend Developer (Python)")
with jr2:
    min_exp_input = st.number_input("Min Years Experience", min_value=0, max_value=40, value=0, step=1)
with jr3:
    max_exp_input = st.number_input("Max Years Experience", min_value=0, max_value=40, value=3, step=1)

generate_clicked = st.button("✨ Generate Required Skills", type="primary")
st.markdown('</div>', unsafe_allow_html=True)

if generate_clicked:
    if not job_role_input.strip():
        st.warning("⚠️ Please enter a job role first.")
    elif max_exp_input < min_exp_input:
        st.warning("⚠️ Max years experience must be ≥ min years experience.")
    else:
        with st.spinner("🤖 Asking AI for the top 10 must-have skills..."):
            skill_result = generate_skill_list(job_role_input, min_exp_input, max_exp_input)
        if skill_result.get("status") != "ok":
            st.error(f"❌ {skill_result.get('message', 'Could not generate skills.')}")
        else:
            st.session_state["generated_skills"] = skill_result["skills"]
            st.session_state["confirmed_skills"] = None  # require re-confirmation
            st.session_state["confirmed_job_role"] = job_role_input
            st.session_state["confirmed_min_exp"] = min_exp_input
            st.session_state["confirmed_max_exp"] = max_exp_input


# =====================================================
# STEP 2 — HR CONFIRMS / EDITS THE GENERATED SKILL LIST
# =====================================================
if st.session_state["generated_skills"] and st.session_state["confirmed_skills"] is None:
    st.markdown('<div class="upload-section">', unsafe_allow_html=True)
    st.markdown(
        f'<p class="section-title">✅ Step 2 — Confirm Skills for '
        f'"{st.session_state["confirmed_job_role"]}" '
        f'({st.session_state["confirmed_min_exp"]}–{st.session_state["confirmed_max_exp"]} yrs)</p>',
        unsafe_allow_html=True
    )
    st.caption("Review and edit the AI-generated skill list below — one skill per line. This becomes the fixed evaluation criteria for every resume in this batch.")

    edited_text = st.text_area(
        "Required Skills (one per line)",
        value="\n".join(st.session_state["generated_skills"]),
        height=220,
        label_visibility="collapsed",
    )

    confirm_col, regen_col = st.columns([1, 1])
    with confirm_col:
        if st.button("✅ Confirm Skills & Continue", type="primary"):
            final_skills = [s.strip() for s in edited_text.split("\n") if s.strip()]
            if not final_skills:
                st.warning("⚠️ Please keep at least one skill in the list.")
            else:
                st.session_state["confirmed_skills"] = final_skills
                st.rerun()
    with regen_col:
        if st.button("🔄 Discard & Regenerate"):
            st.session_state["generated_skills"] = None
            st.rerun()
    st.markdown('</div>', unsafe_allow_html=True)


# =====================================================
# STEP 3 — UPLOAD & ANALYZE (only once skills are confirmed)
# =====================================================
if st.session_state["confirmed_skills"]:

    st.markdown('<div class="upload-section">', unsafe_allow_html=True)
    st.markdown(
        f'<p class="section-title">📂 Step 3 — Upload Resumes for '
        f'"{st.session_state["confirmed_job_role"]}"</p>',
        unsafe_allow_html=True
    )
    with st.expander("📋 Confirmed required skills", expanded=False):
        render_badges(st.session_state["confirmed_skills"], "badge-blue")

    uploaded_files = st.file_uploader(
        "Upload Resume(s) — PDF or DOCX",
        type=["pdf", "docx"],
        accept_multiple_files=True,
        help="You can upload multiple resumes for batch comparison"
    )

    col_a, col_b = st.columns([1, 3])
    with col_a:
        submit = st.button("🚀 Analyze Resume(s)", use_container_width=True, type="primary")
    with col_b:
        if uploaded_files:
            st.markdown(
                f'<div style="padding:0.5rem 0; color:#475569; font-size:0.9rem;">'
                f'📎 {len(uploaded_files)} file(s) selected</div>',
                unsafe_allow_html=True
            )
    st.markdown('</div>', unsafe_allow_html=True)

    job_role = st.session_state["confirmed_job_role"]
    required_skills = st.session_state["confirmed_skills"]
    min_exp = st.session_state["confirmed_min_exp"]
    max_exp = st.session_state["confirmed_max_exp"]

    # =====================================================
    # MAIN LOGIC
    # =====================================================
    if submit:

        if not uploaded_files:
            st.warning("⚠️ Please upload at least one resume before clicking Analyze.")
            st.stop()

        # -----------------------------------------------------------
        # PASS 1 — validate + extract text/candidate-info for every
        # file up front. This lets duplicate detection run in plain
        # Python BEFORE any (paid) master-screening LLM call happens.
        # -----------------------------------------------------------
        prepared = []  # one dict per uploaded file
        for uploaded_file in uploaded_files:
            # NOTE: use getvalue(), not read() — Streamlit reuses the same
            # UploadedFile object across script reruns (e.g. clicking
            # "Analyze" again without re-selecting the file). read() moves
            # the internal cursor to EOF, so a second .read() on the same
            # object silently returns b"" and the file looks "empty".
            # getvalue() always returns the full buffer regardless of
            # cursor position, so it's safe to call on every rerun.
            file_bytes = uploaded_file.getvalue()
            is_valid_resume, validation_msg, validation_details = validate_resume(file_bytes, uploaded_file.name)
            entry = {
                "filename": uploaded_file.name,
                "file_bytes": file_bytes,
                "is_valid": is_valid_resume,
                "validation_msg": validation_msg,
                "validation_details": validation_details,
                "resume_text": "",
                "name": "Not Found",
                "email": "Not Found",
                "phone": "Not Found",
                "experience": "Not Found",
            }

            if is_valid_resume:
                resume_text = extract_resume_text(file_bytes, uploaded_file.name)
                entry["resume_text"] = resume_text
                entry["name"] = extract_name(resume_text)
                entry["email"] = extract_email(resume_text)
                entry["phone"] = extract_phone(resume_text)
                entry["experience"] = extract_experience(resume_text)

            prepared.append(entry)

        # -----------------------------------------------------------
        # PASS 2 — PYTHON-ONLY DUPLICATE DETECTION (name + email)
        # -----------------------------------------------------------
        valid_entries = [e for e in prepared if e["is_valid"]]
        find_duplicates(valid_entries)  # annotates is_duplicate / duplicate_of in place

        results = []
        shortlisted_candidates = []
        any_valid_resume_processed = False

        for entry in prepared:
            uploaded_name = entry["filename"]

            # ---------------- INVALID FILES ----------------
            if not entry["is_valid"]:
                reason = entry["validation_details"].get("reason")
                SOFT_REJECT_REASONS = {"empty", "not_resume"}

                st.markdown("<hr class='styled-divider'>", unsafe_allow_html=True)

                if reason not in SOFT_REJECT_REASONS:
                    st.markdown(
                        f"""<div class="validation-error">
                            <div class="v-title">📄 {uploaded_name} — Rejected</div>
                            <div class="v-msg">{entry['validation_msg']}<br><br>
                            <strong>Please upload a valid resume or CV (PDF / DOCX).</strong></div>
                        </div>""",
                        unsafe_allow_html=True
                    )
                    results.append({"Resume Name": uploaded_name, "Candidate Name": "Not Found",
                                     "Score": 0, "Status": "Rejected"})
                    continue

                any_valid_resume_processed = True
                try:
                    msg = get_empty_or_invalid_message(entry["resume_text"])
                except Exception:
                    msg = {"message": "The uploaded file appears to be empty or does not look like a resume."}
                st.markdown(f'<h2 style="color:#1e293b;">📄 {uploaded_name}</h2>', unsafe_allow_html=True)
                st.markdown(f'<div class="feedback-box">🤖 {msg.get("message", "")}</div>', unsafe_allow_html=True)
                results.append({"Resume Name": uploaded_name, "Candidate Name": "Not Found",
                                 "Score": 0, "Status": "Not Shortlisted"})
                continue

            # ---------------- DUPLICATE FILES ----------------
            if entry.get("is_duplicate"):
                any_valid_resume_processed = True
                st.markdown("<hr class='styled-divider'>", unsafe_allow_html=True)
                display_name = entry["name"] if entry["name"] != "Not Found" else uploaded_name
                st.markdown(
                    f'<div class="dup-notice">🧬 Duplicate resume detected for {display_name}. '
                    f'One copy removed (matched against {entry["duplicate_of"]}).</div>',
                    unsafe_allow_html=True
                )
                results.append({"Resume Name": uploaded_name, "Candidate Name": entry["name"],
                                 "Score": 0, "Status": "Duplicate — Removed"})
                continue

            # ---------------- VALID, UNIQUE RESUME ----------------
            any_valid_resume_processed = True
            resume_text = entry["resume_text"]

            with st.spinner(f"🔍 Running master screening for {uploaded_name}..."):
                try:
                    report = get_master_screening_report(resume_text, job_role, required_skills, min_exp, max_exp)
                except Exception:
                    report = {"status": "error", "message": "⚠️ AI screening service is currently unavailable."}

            report_status = report.get("status") if isinstance(report, dict) else None
            is_invalid = report_status in ("invalid", "error")

            score = 0 if is_invalid else report.get("overall_score", 0)
            matched = [] if is_invalid else report.get("matched_skills", [])
            missing = [] if is_invalid else report.get("missing_skills", [])
            has_critical = False if is_invalid else report.get("has_critical_flags", False)
            is_shortlisted = (not is_invalid) and score >= SHORTLIST_SCORE_THRESHOLD and not has_critical

            # ---------------- HEADER + METRICS ----------------
            st.markdown("<hr class='styled-divider'>", unsafe_allow_html=True)
            shortlist_badge = '<span class="shortlisted-badge">🏆 Shortlisted</span>' if is_shortlisted else ""
            st.markdown(f'<h2 style="color:#1e293b;">📄 {uploaded_name} {shortlist_badge}</h2>', unsafe_allow_html=True)

            m1, m2, m3, m4 = st.columns(4)
            with m1:
                cls = score_color_class(score)
                st.markdown(f'<div class="metric-card"><div class="{cls}">{score}%</div><div class="metric-lbl">Match Score</div></div>', unsafe_allow_html=True)
            with m2:
                st.markdown(f'<div class="metric-card"><div class="metric-num" style="color:#16a34a">{len(matched)}</div><div class="metric-lbl">Matched Skills</div></div>', unsafe_allow_html=True)
            with m3:
                st.markdown(f'<div class="metric-card"><div class="metric-num" style="color:#dc2626">{len(missing)}</div><div class="metric-lbl">Missing Skills</div></div>', unsafe_allow_html=True)
            with m4:
                lbl = score_label(score)
                st.markdown(f'<div class="metric-card"><div style="font-size:1.4rem; margin-top:0.2rem">{lbl.split()[0]}</div><div class="metric-lbl">{" ".join(lbl.split()[1:])}</div></div>', unsafe_allow_html=True)

            st.markdown("<br>", unsafe_allow_html=True)
            progress_color = "#16a34a" if score >= 80 else "#d97706" if score >= 50 else "#dc2626"
            st.markdown(f"""<div style="background:#e2e8f0; border-radius:999px; height:10px; margin-bottom:1.5rem;">
                <div style="background:{progress_color}; width:{score}%; height:10px; border-radius:999px;"></div>
            </div>""", unsafe_allow_html=True)

            tab1, tab2, tab3, tab4 = st.tabs(["📊 Skills", "👤 Candidate Profile", "🧩 Screening Report", "🚩 Red Flags"])

            # ---- TAB 1: Skills ----
            with tab1:
                if is_invalid:
                    st.markdown(f'<div class="feedback-box">🤖 {report.get("message", "Unable to process this file.")}</div>', unsafe_allow_html=True)
                else:
                    col_matched, col_missing = st.columns(2)
                    with col_matched:
                        st.markdown(f'<p style="font-weight:700; color:#166534;">✅ Matched Skills ({len(matched)})</p>', unsafe_allow_html=True)
                        if matched:
                            render_badges(matched, "badge-green")
                        else:
                            st.info("No matched skills found.")
                    with col_missing:
                        st.markdown(f'<p style="font-weight:700; color:#991b1b;">❌ Missing Skills ({len(missing)})</p>', unsafe_allow_html=True)
                        if missing:
                            render_badges(missing, "badge-red")
                        else:
                            st.success("🎉 No missing skills!")
                    st.markdown("<br>", unsafe_allow_html=True)
                    st.caption(report.get("skill_assessment", ""))
                    with st.expander("📃 View Extracted Resume Text", expanded=False):
                        st.text_area("Raw Text", value=resume_text or "No text extracted.", height=250, disabled=True, label_visibility="collapsed")

            # ---- TAB 2: Candidate Profile ----
            with tab2:
                ci1, ci2 = st.columns(2)
                with ci1:
                    st.markdown(f"""<div class="info-card"><div class="label">👤 Full Name</div><div class="value">{entry['name']}</div></div>
                        <div class="info-card"><div class="label">📧 Email</div><div class="value">{entry['email']}</div></div>""", unsafe_allow_html=True)
                with ci2:
                    st.markdown(f"""<div class="info-card"><div class="label">📱 Phone</div><div class="value">{entry['phone']}</div></div>
                        <div class="info-card"><div class="label">💼 Experience (parsed)</div><div class="value">{entry['experience']}</div></div>""", unsafe_allow_html=True)

                if not is_invalid:
                    edu = report.get("education", {})
                    exp_summary = report.get("experience_summary", {})
                    st.markdown('<p class="section-title">🎓 Education (AI-extracted)</p>', unsafe_allow_html=True)
                    e1, e2, e3 = st.columns(3)
                    with e1:
                        st.markdown(f'<div class="info-card"><div class="label">Degree</div><div class="value">{edu.get("degree", "Not Found")}</div></div>', unsafe_allow_html=True)
                    with e2:
                        st.markdown(f'<div class="info-card"><div class="label">Institution</div><div class="value">{edu.get("institution", "Not Found")}</div></div>', unsafe_allow_html=True)
                    with e3:
                        st.markdown(f'<div class="info-card"><div class="label">Passout Year</div><div class="value">{edu.get("passout_year", "Not Found")}</div></div>', unsafe_allow_html=True)

                    st.markdown('<p class="section-title">💼 Work History (AI-extracted)</p>', unsafe_allow_html=True)
                    st.caption(f"Claimed: {exp_summary.get('total_years_claimed', '—')} yrs · Calculated: {exp_summary.get('total_years_calculated', '—')} yrs")
                    jobs = exp_summary.get("jobs", [])
                    if jobs:
                        st.dataframe(pd.DataFrame(jobs), use_container_width=True, hide_index=True)
                    else:
                        st.info("No structured job history extracted.")

                    gaps = report.get("experience_gaps", [])
                    if gaps:
                        st.markdown('<p class="section-title">⏳ Employment Gaps</p>', unsafe_allow_html=True)
                        for g in gaps:
                            st.markdown(f'<div class="flag-warning">Gap of {g.get("gap_months", "?")} months between {g.get("between", "—")} — {g.get("detail", "")}</div>', unsafe_allow_html=True)

                    hop = report.get("job_hopping", {})
                    if hop:
                        st.markdown('<p class="section-title">🔁 Job Stability</p>', unsafe_allow_html=True)
                        st.markdown(
                            f'<div class="feedback-box">{"⚠️ High job hopping risk" if hop.get("is_job_hopping") else "✅ Stable job history"} — '
                            f'{hop.get("companies_last_2_years", 0)} companies in last 2 years. '
                            f'Average tenure: {hop.get("avg_tenure_months", 0)} months. {hop.get("assessment", "")}</div>',
                            unsafe_allow_html=True
                        )

            # ---- TAB 3: Screening Report ----
            with tab3:
                if is_invalid:
                    st.info("No screening report available for this file.")
                else:
                    sb = report.get("score_breakdown", {})
                    st.markdown('<p class="section-title">Score Breakdown</p>', unsafe_allow_html=True)
                    sc1, sc2 = st.columns(2)
                    with sc1:
                        st.markdown(f'<div class="metric-card"><div class="metric-num">{sb.get("base_score", "—")}</div><div class="metric-lbl">Base Score</div></div>', unsafe_allow_html=True)
                    with sc2:
                        verdict = report.get("final_verdict", "—")
                        verdict_color = {"Recommended for Interview": "#16a34a", "Review Needed": "#d97706", "Not Suitable": "#dc2626"}.get(verdict, "#64748b")
                        st.markdown(f'<div class="metric-card"><div style="color:{verdict_color}; font-size:1rem; font-weight:800; margin-top:0.55rem">{verdict}</div><div class="metric-lbl">Final Verdict</div></div>', unsafe_allow_html=True)

                    deductions = sb.get("deductions", {})
                    ded_rows = [{"Deduction Reason": k.replace("_", " ").title(), "Points": f"-{v}"} for k, v in deductions.items() if v]
                    if ded_rows:
                        st.dataframe(pd.DataFrame(ded_rows), use_container_width=True, hide_index=True)
                    else:
                        st.success("✅ No deductions applied.")
                    st.markdown(f'<p style="text-align:right; font-weight:700;">Final Score: {sb.get("final_score", score)}%</p>', unsafe_allow_html=True)

                    st.markdown("<br>", unsafe_allow_html=True)
                    with st.expander("📌 Professional Feedback", expanded=True):
                        st.markdown(f'<div class="feedback-box">{report.get("professional_feedback", "")}</div>', unsafe_allow_html=True)
                    with st.expander("🎯 Candidate Suitability", expanded=True):
                        st.markdown(f'<div class="suitability-box">{report.get("candidate_suitability", "")}</div>', unsafe_allow_html=True)
                    with st.expander("💡 Improvement Suggestions", expanded=False):
                        suggestions = report.get("suggestions", [])
                        for s in suggestions:
                            st.markdown(f'<div class="suggestion-item">▸ {s}</div>', unsafe_allow_html=True)
                        if not suggestions:
                            st.info("No suggestions available.")

                    ai_check = report.get("ai_generated_check", {})
                    buzz = report.get("buzzword_check", {})
                    pad = report.get("skill_padding_check", {})
                    with st.expander("🕵️ Authenticity Checks", expanded=False):
                        st.markdown(f"**AI-Generated Verdict:** {ai_check.get('verdict', '—')} (confidence {ai_check.get('confidence', 0)}%)")
                        if ai_check.get("reasons"):
                            for r in ai_check["reasons"]:
                                st.markdown(f"- {r}")
                        st.markdown(f"**Buzzword Overload:** {'⚠️ Flagged' if buzz.get('flagged') else '✅ OK'} ({buzz.get('count', 0)} buzzwords)")
                        st.markdown(f"**Skill Padding:** {'⚠️ ' + pad.get('severity', '') if pad.get('detected') else '✅ Not detected'} — {pad.get('reason', '')}")

                    controllers = report.get("controllers", {})
                    with st.expander("🧩 Controller Breakdown", expanded=False):
                        status_style = {
                            "Pass": ("#166534", "#dcfce7"), "Not Applicable": ("#475569", "#e2e8f0"),
                            "Flagged": ("#92400e", "#fef3c7"), "Rejected": ("#991b1b", "#fee2e2"),
                        }
                        for ctrl_name, ctrl_result in controllers.items():
                            c_status = ctrl_result.get("status", "—") if isinstance(ctrl_result, dict) else "—"
                            c_detail = ctrl_result.get("detail", "") if isinstance(ctrl_result, dict) else str(ctrl_result)
                            text_c, bg_c = status_style.get(c_status, ("#334155", "#f1f5f9"))
                            label = ctrl_name.replace("_", " ").title()
                            st.markdown(
                                f'<div style="display:flex; justify-content:space-between; padding:0.5rem 0.9rem; border-bottom:1px solid #e2e8f0;">'
                                f'<span style="font-weight:600; color:#1e293b; font-size:0.9rem;">{label}</span>'
                                f'<span style="background:{bg_c}; color:{text_c}; padding:2px 10px; border-radius:999px; font-size:0.78rem; font-weight:700;">{c_status}</span></div>'
                                f'<div style="color:#64748b; font-size:0.82rem; padding:0.1rem 0.9rem 0.6rem;">{c_detail}</div>',
                                unsafe_allow_html=True
                            )

            # ---- TAB 4: Red Flags ----
            with tab4:
                if is_invalid:
                    st.info("No red flag data available for this file.")
                else:
                    rf = report.get("red_flags", {"critical": [], "warning": [], "info": []})
                    if not any(rf.values()):
                        st.success("✅ No red flags raised by the screening controllers.")
                    else:
                        if rf.get("critical"):
                            st.markdown("**🚨 Critical**")
                            for f in rf["critical"]:
                                st.markdown(f'<div class="flag-critical">🚨 {f}</div>', unsafe_allow_html=True)
                        if rf.get("warning"):
                            st.markdown("**⚠️ Warning**")
                            for f in rf["warning"]:
                                st.markdown(f'<div class="flag-warning">⚠️ {f}</div>', unsafe_allow_html=True)
                        if rf.get("info"):
                            st.markdown("**ℹ️ Info**")
                            for f in rf["info"]:
                                st.markdown(f'<div class="flag-info">ℹ️ {f}</div>', unsafe_allow_html=True)

                    er_check = report.get("experience_range_check", {})
                    if er_check and not er_check.get("within_range", True):
                        st.markdown(f'<div class="flag-critical">🚨 {er_check.get("message", "Experience outside required range.")}</div>', unsafe_allow_html=True)

            # ---- TRACKING ----
            if is_shortlisted:
                shortlisted_candidates.append({
                    "Resume Name": uploaded_name, "Candidate Name": entry["name"],
                    "Score": score, "Email": entry["email"],
                    "Final Verdict": report.get("final_verdict", "—"),
                })

            results.append({
                "Resume Name": uploaded_name, "Candidate Name": entry["name"],
                "Score": score if not is_invalid else 0,
                "Matched Skills": len(matched), "Missing Skills": len(missing),
                "Critical Flags": len(report.get("red_flags", {}).get("critical", [])) if not is_invalid else 0,
                "Verdict": report.get("final_verdict", "—") if not is_invalid else "—",
                "Status": "Shortlisted" if is_shortlisted else "Not Shortlisted",
            })

        # =====================================================
        # FINAL SUMMARY
        # =====================================================
        if not any_valid_resume_processed:
            st.markdown("<hr class='styled-divider'>", unsafe_allow_html=True)
            st.error("⚠️ None of the uploaded files could be recognized as a resume.")
            st.stop()

        if not results:
            st.stop()

        st.markdown("<hr class='styled-divider'>", unsafe_allow_html=True)
        st.success("✅ Resume analysis completed successfully!")

        df = pd.DataFrame(results)
        df = df.sort_values(by="Score", ascending=False).reset_index(drop=True)
        df.insert(0, "Rank", range(1, len(df) + 1))

        if len(results) > 1:
            st.markdown("<br>", unsafe_allow_html=True)
            st.markdown("""<div style="background:linear-gradient(135deg,#0f172a,#1e3a5f); border-radius:16px; padding:1.5rem 2rem; margin-bottom:1.5rem;">
                <h2 style="color:#facc15; margin:0 0 1rem 0; font-size:1.5rem;">🏆 Candidate Leaderboard</h2>""", unsafe_allow_html=True)

            rank_medals = {1: "🥇", 2: "🥈", 3: "🥉"}
            for _, row in df.iterrows():
                rank = int(row["Rank"])
                name = row["Candidate Name"] if row["Candidate Name"] not in ("Not Found", None) else row["Resume Name"]
                score_v = row["Score"]
                medal = rank_medals.get(rank, f"#{rank}")
                fill = min(int(score_v), 100)

                if row["Status"] == "Shortlisted":
                    bar_color, text_color = "#22c55e", "#4ade80"
                    status_pill = '<span style="background:#166534;color:#bbf7d0;padding:2px 10px;border-radius:999px;font-size:0.75rem;font-weight:700;">✅ Shortlisted</span>'
                elif score_v >= 50:
                    bar_color, text_color = "#f59e0b", "#fcd34d"
                    status_pill = '<span style="background:#78350f;color:#fde68a;padding:2px 10px;border-radius:999px;font-size:0.75rem;font-weight:700;">👍 Reviewed</span>'
                else:
                    bar_color, text_color = "#ef4444", "#fca5a5"
                    status_pill = '<span style="background:#7f1d1d;color:#fecaca;padding:2px 10px;border-radius:999px;font-size:0.75rem;font-weight:700;">⚠️ Low</span>'

                st.markdown(f"""<div style="background:rgba(255,255,255,0.05); border-radius:12px; padding:1rem 1.25rem; margin-bottom:0.75rem; border:1px solid rgba(255,255,255,0.08);">
                    <div style="display:flex; align-items:center; justify-content:space-between; margin-bottom:0.5rem;">
                        <div style="display:flex; align-items:center; gap:0.75rem;">
                            <span style="font-size:1.6rem;">{medal}</span>
                            <div><div style="color:#000000; font-weight:700; font-size:1rem;">Rank {rank} — {name}</div>
                            <div style="color:#94a3b8; font-size:0.78rem; margin-top:1px;">{row['Resume Name']}</div></div>
                        </div>
                        <div style="display:flex; align-items:center; gap:0.75rem;">{status_pill}
                            <span style="color:{text_color}; font-size:1.4rem; font-weight:900;">{score_v}%</span></div>
                    </div>
                    <div style="background:rgba(255,255,255,0.1); border-radius:999px; height:8px;">
                        <div style="background:{bar_color}; width:{fill}%; height:8px; border-radius:999px;"></div>
                    </div>
                </div>""", unsafe_allow_html=True)

            st.markdown("</div>", unsafe_allow_html=True)

            st.markdown("<br>", unsafe_allow_html=True)
            st.markdown('<p style="font-size:1.1rem; font-weight:700; color:#1e293b;">📊 Score Comparison Chart</p>', unsafe_allow_html=True)

            import plotly.graph_objects as go
            labels = [row["Candidate Name"] if row["Candidate Name"] not in ("Not Found", None) else row["Resume Name"] for _, row in df.iterrows()]
            scores = df["Score"].tolist()
            ranks = df["Rank"].tolist()
            bar_colors = ["#22c55e" if s >= SHORTLIST_SCORE_THRESHOLD else "#f59e0b" if s >= 50 else "#ef4444" for s in scores]

            fig = go.Figure(go.Bar(
                x=labels, y=scores, marker_color=bar_colors,
                text=[f"Rank #{r}<br>{s}%" for r, s in zip(ranks, scores)],
                textposition="outside", textfont=dict(size=13, color="#1e293b"),
                hovertemplate="<b>%{x}</b><br>Score: %{y}%<extra></extra>",
            ))
            fig.update_layout(
                plot_bgcolor="white", paper_bgcolor="white",
                yaxis=dict(range=[0, 115], title="Score (%)", gridcolor="#f1f5f9", ticksuffix="%"),
                xaxis=dict(title="Candidate"), margin=dict(t=40, b=40, l=40, r=40),
                font=dict(family="Segoe UI", size=13), showlegend=False, bargap=0.35,
            )
            fig.add_hline(y=SHORTLIST_SCORE_THRESHOLD, line_dash="dash", line_color="#6366f1", line_width=2,
                          annotation_text=f"  Shortlist Threshold ({SHORTLIST_SCORE_THRESHOLD}%)",
                          annotation_position="top left", annotation_font_color="#6366f1", annotation_font_size=12)

            st.plotly_chart(fig, use_container_width=True, key="candidate_score_comparison")

            st.markdown("<br>", unsafe_allow_html=True)
            st.markdown('<p style="font-size:1.1rem; font-weight:700; color:#1e293b;">📋 Full Comparison Table</p>', unsafe_allow_html=True)
            st.dataframe(df, use_container_width=True, hide_index=True)

        # =====================================================
        # SHORTLISTED CANDIDATES + EXPORT
        # =====================================================
        st.markdown("<br>", unsafe_allow_html=True)
        st.subheader("🏅 Shortlisted Candidates")

        if shortlisted_candidates:
            shortlisted_df = pd.DataFrame(shortlisted_candidates)
            shortlisted_df = shortlisted_df.sort_values(by="Score", ascending=False).reset_index(drop=True)
            shortlisted_df.insert(0, "Rank", range(1, len(shortlisted_df) + 1))
            st.dataframe(shortlisted_df, use_container_width=True, hide_index=True)

            exp_col1, exp_col2 = st.columns(2)
            with exp_col1:
                st.download_button(
                    "⬇️ Download Shortlist (Excel)",
                    data=build_excel_export(shortlisted_df),
                    file_name="resumeiq_shortlist.xlsx",
                    mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    use_container_width=True,
                )
            with exp_col2:
                try:
                    pdf_bytes = build_pdf_export(shortlisted_df, job_role)
                    st.download_button(
                        "⬇️ Download Shortlist (PDF)",
                        data=pdf_bytes,
                        file_name="resumeiq_shortlist.pdf",
                        mime="application/pdf",
                        use_container_width=True,
                    )
                except Exception:
                    st.caption("PDF export unavailable (reportlab not installed).")
        else:
            st.warning(f"❌ No candidates met the shortlisting threshold (score ≥ {SHORTLIST_SCORE_THRESHOLD}% with no critical flags)")

else:
    st.info("👆 Generate and confirm the required skill list above to unlock resume upload & analysis.")