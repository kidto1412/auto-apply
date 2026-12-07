from __future__ import annotations

import re
import requests
from dataclasses import dataclass
from config import (
    APPLICANT,
    OPENAI_API_KEY,
    OPENAI_MODEL,
    GEMINI_API_KEY,
    GEMINI_MODEL,
    NVIDIA_API_KEY,
    NVIDIA_MODEL,
    NVIDIA_BASE_URL,
)


@dataclass(frozen=True)
class CoverLetterResult:
    subject: str
    body: str
    language: str  # "id" | "en"
    generator: str  # "openai" | "gemini" | "template"
    matched_skills: list[str]


_CV_TRACK_DATA = {
    "frontend": {
        "title": "Frontend Developer",
        "summary": (
            "Frontend Developer with 3+ years of experience building scalable, high-security "
            "web applications for enterprise banking, fintech, and cloud provisioning platforms."
        ),
        "skills": [
            "React 18", "Vue 3", "TypeScript", "JavaScript", "Next.js", "Quasar",
            "Vite", "Tailwind CSS", "shadcn/ui", "Pinia", "Zustand", "Vuex",
            "TanStack Query", "Zod", "React Hook Form", "Vuelidate",
            "ApexCharts", "ECharts", "pdfmake", "jsPDF", "SCSS", "PWA",
            "XSS/HTML Sanitization", "Docker", "Nginx", "GitLab CI/CD",
        ],
        "highlights_en": [
            "Architected Docgen Visual Template Studio (React 18, Vite, TypeScript, shadcn/ui) for banking clients including Bank SBI Indonesia with strict XSS/HTML sanitization and dynamic PDF policies.",
            "Built Fincloud Platform Web Console (Vue 3, Quasar, TypeScript, Tailwind CSS) and Smart Branch System Admin for BPD Kalsel with modular Pinia stores, route guards, and Docker/Nginx CI/CD.",
            "Engineered FundPlanner Corporate Treasury UI, Loan Origination System (BPR KS), and multi-tenant Web Collection System (CARD MRI Group).",
        ],
        "highlights_id": [
            "Merancang Docgen Visual Template Studio (React 18, Vite, TypeScript, shadcn/ui) untuk klien perbankan termasuk Bank SBI Indonesia dengan sanitasi XSS/HTML ketat dan kebijakan PDF dinamis.",
            "Membangun Fincloud Platform Web Console (Vue 3, Quasar, TypeScript, Tailwind CSS) serta Smart Branch System Admin untuk BPD Kalsel dengan arsitektur modular Pinia, route guards, dan deployment Docker/Nginx.",
            "Mengembangkan FundPlanner Corporate Treasury UI, Loan Origination System (BPR KS), dan platform multi-tenant Web Collection System (CARD MRI Group).",
        ],
    },
    "backend": {
        "title": "Backend Developer",
        "summary": (
            "Backend & Full-Stack Software Engineer with 3+ years of experience building scalable "
            "RESTful microservices, dual-control Maker-Checker authorization engines, and enterprise "
            "banking/fintech systems."
        ),
        "skills": [
            "RESTful API", "Microservices", "Java Spring", "Node.js", "PostgreSQL",
            "MySQL", "Redis", "Relational Database Design", "Schema Normalization",
            "Query Optimization", "Audit Logging", "Maker-Checker", "RBAC",
            "Docker", "Nginx", "GitLab CI/CD", "Jenkins", "Linux VPS", "PM2",
            "TypeScript", "React 18", "Vue 3",
        ],
        "highlights_en": [
            "Developed the Docgen Template Service microservice for banking clients (including Bank SBI Indonesia), implementing RESTful APIs for template CRUD, dynamic parsing, JSON schema binding, and versioned lifecycle management.",
            "Engineered a standalone Centralized Approval Service (Maker-Checker Engine) enforcing strict anti-self-approval rules, visual payload diffs, multi-stage routing, and immutable audit trails.",
            "Designed normalized relational database schemas, backend scheduling/availability logic, and containerized Docker + Nginx + GitLab CI/CD deployments.",
        ],
        "highlights_id": [
            "Mengembangkan microservice Docgen Template Service untuk klien perbankan (termasuk Bank SBI Indonesia) dengan RESTful API untuk CRUD template, parsing dinamis, binding skema JSON, dan manajemen versi.",
            "Merancang Centralized Approval Service (Maker-Checker Engine) dengan aturan anti-self-approval ketat, visual payload diff, routing persetujuan bertahap, serta audit trail.",
            "Merancang skema database relasional ternormalisasi, optimasi query, dan pipeline deployment berbasis Docker, Nginx, serta GitLab CI/CD.",
        ],
    },
    "fullstack": {
        "title": "Full-Stack Developer",
        "summary": (
            "Full-Stack Developer with 3+ years of experience architecting and delivering end-to-end "
            "web applications and microservices for enterprise banking, fintech, and cloud provisioning platforms."
        ),
        "skills": [
            "React 18", "Vue 3", "TypeScript", "JavaScript", "Next.js", "Quasar",
            "Tailwind CSS", "shadcn/ui", "Pinia", "TanStack Query", "Zod",
            "RESTful Microservices", "Java Spring", "Node.js", "PostgreSQL",
            "MySQL", "Redis", "Maker-Checker", "RBAC", "Multi-Tenancy",
            "Docker", "Nginx", "GitLab CI/CD", "Jenkins", "Linux VPS",
        ],
        "highlights_en": [
            "Delivered the end-to-end Docgen Enterprise Platform (React 18, TypeScript, RESTful Microservices) for Bank SBI Indonesia—covering both the drag-and-drop Visual Template Studio and backend template-service + Maker-Checker approval-service.",
            "Built enterprise fintech platforms including Fincloud Web Console, Smart Branch System Admin (BPD Kalsel), FundPlanner Corporate Treasury, Loan Origination System (BPR KS), and multi-tenant Web Collection (CARD MRI Group).",
            "Owned full lifecycle delivery from relational DB modeling and API integration to multi-stage Docker/Nginx and GitLab CI/CD deployments.",
        ],
        "highlights_id": [
            "Mengembangkan Docgen Enterprise Platform secara end-to-end (React 18, TypeScript, RESTful Microservices) untuk Bank SBI Indonesia—mencakup Visual Template Studio di sisi frontend serta template-service dan Maker-Checker approval-service di sisi backend.",
            "Membangun berbagai platform fintech enterprise seperti Fincloud Web Console, Smart Branch System Admin (BPD Kalsel), FundPlanner Corporate Treasury, Loan Origination System (BPR KS), dan Web Collection multi-tenant (CARD MRI Group).",
            "Menangani siklus pengembangan penuh mulai dari perancangan database relasional, integrasi API, hingga deployment Docker/Nginx dan GitLab CI/CD.",
        ],
    },
}

_INDONESIAN_MARKERS = [
    "lowongan", "kualifikasi", "persyaratan", "tanggung jawab", "pengalaman",
    "menguasai", "kirimkan", "lamaran", "dicari", "dibutuhkan", "perusahaan",
    "kandidat", "posisi", "gaji", "penempatan", "bekerja", "kemampuan",
]


def detect_language(text: str) -> str:
    lower = (text or "").lower()
    hits = sum(1 for w in _INDONESIAN_MARKERS if re.search(rf"\b{re.escape(w)}\b", lower))
    return "id" if hits >= 2 else "en"


def extract_matching_skills(job_text: str, role: str) -> list[str]:
    skills = _CV_TRACK_DATA[role]["skills"]
    lower = (job_text or "").lower()
    matched = [s for s in skills if s.lower() in lower]
    return matched[:8] if matched else skills[:5]


def _clean_company_name(company: str) -> str:
    c = (company or "").strip()
    if c.lower() in ("", "unknown company", "linkedin post author", "hiring team", "tim rekrutmen"):
        return ""
    return c


def _sanitize_plain_text(text: str) -> str:
    """Remove Markdown artifacts (**bold**, *italic*, headings, backticks) so emails look human-written."""
    cleaned = (text or "").strip()
    cleaned = re.sub(r"\*\*(.+?)\*\*", r"\1", cleaned)
    cleaned = re.sub(r"__(.+?)__", r"\1", cleaned)
    cleaned = re.sub(r"(?<!\*)\*([^\s*][^*]*?)\*(?!\*)", r"\1", cleaned)
    cleaned = re.sub(r"`([^`]+)`", r"\1", cleaned)
    cleaned = re.sub(r"^#{1,6}\s+", "", cleaned, flags=re.MULTILINE)
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned)
    return cleaned.strip()


def generate_cover_letter(
    role: str,
    job_title: str,
    company: str,
    job_description: str,
    force_language: str | None = None,
) -> CoverLetterResult:
    """
    Generate a tailored cover letter matching the job description and the selected CV track.
    Uses NVIDIA, Gemini, or OpenAI if API keys are configured; otherwise uses the built-in smart template engine.
    """
    lang = force_language or detect_language(f"{job_title}\n{job_description}")
    matched_skills = extract_matching_skills(f"{job_title}\n{job_description}", role)
    company_clean = _clean_company_name(company)
    job_title_clean = (job_title or "").strip() or _CV_TRACK_DATA[role]["title"]

    prompt = _build_llm_prompt(role, job_title_clean, company_clean, job_description, lang, matched_skills)

    if NVIDIA_API_KEY:
        llm_body = _call_openai_compatible(NVIDIA_BASE_URL, NVIDIA_API_KEY, NVIDIA_MODEL, prompt)
        if llm_body:
            return CoverLetterResult(
                subject=_build_subject(job_title_clean, lang),
                body=_sanitize_plain_text(llm_body),
                language=lang,
                generator="nvidia",
                matched_skills=matched_skills,
            )

    if GEMINI_API_KEY:
        llm_body = _generate_with_gemini(prompt)
        if llm_body:
            return CoverLetterResult(
                subject=_build_subject(job_title_clean, lang),
                body=_sanitize_plain_text(llm_body),
                language=lang,
                generator="gemini",
                matched_skills=matched_skills,
            )

    if OPENAI_API_KEY:
        llm_body = _call_openai_compatible("https://api.openai.com/v1", OPENAI_API_KEY, OPENAI_MODEL, prompt)
        if llm_body:
            return CoverLetterResult(
                subject=_build_subject(job_title_clean, lang),
                body=_sanitize_plain_text(llm_body),
                language=lang,
                generator="openai",
                matched_skills=matched_skills,
            )

    body = _generate_template(role, job_title_clean, company_clean, lang, matched_skills)
    return CoverLetterResult(
        subject=_build_subject(job_title_clean, lang),
        body=_sanitize_plain_text(body),
        language=lang,
        generator="template",
        matched_skills=matched_skills,
    )


def _build_subject(job_title: str, lang: str) -> str:
    if lang == "id":
        return f"Lamaran Posisi {job_title} - {APPLICANT['name']}"
    return f"Application for {job_title} - {APPLICANT['name']}"


def _build_llm_prompt(
    role: str,
    job_title: str,
    company: str,
    job_description: str,
    lang: str,
    matched_skills: list[str],
) -> str:
    track = _CV_TRACK_DATA[role]
    highlights = track["highlights_id"] if lang == "id" else track["highlights_en"]
    target_company = company if company else ("perusahaan Bapak/Ibu" if lang == "id" else "your team")
    salutation_hint = (
        f"Yth. Tim Rekrutmen {company}," if (lang == "id" and company)
        else "Halo Tim Rekrutmen," if lang == "id"
        else f"Hi {company} Team," if company
        else "Hi Hiring Team,"
    )

    if lang == "id":
        return f"""Tulis email lamaran kerja singkat (120-170 kata) dalam Bahasa Indonesia yang santai-profesional, natural, dan terasa ditulis langsung oleh manusia (bukan template AI atau bahasa terjemahan kaku).

Data pelamar (HANYA pakai fakta di bawah ini):
- Nama: {APPLICANT['name']} (domisili Bandung)
- Posisi yang dilamar: {job_title} di {target_company}
- Pengalaman: PT Dwisamsara Indonesia (Jan 2023 - sekarang, 3+ tahun), lulusan S1 Teknik Informatika UIN SGD Bandung
- Proyek nyata yang relevan:
  1. {highlights[0]}
  2. {highlights[1]}
- Skill yang cocok dengan lowongan: {', '.join(matched_skills)}
- Kontak: {APPLICANT['email']} | {APPLICANT['phone']} | LinkedIn: {APPLICANT['linkedin']} | GitHub: {APPLICANT['github']} | Portfolio: {APPLICANT['portfolio']}

Cuplikan lowongan:
{(job_description or '')[:1800]}

ATURAN WAJIB:
- Mulai langsung dengan sapaan: "{salutation_hint}"
- DILARANG memakai klise AI/template kaku seperti: "rekam jejak terbukti", "berkontribusi nyata", "standar eksekusi tingkat tinggi", "solusi teknologi yang handal dan skalabel", "saya yakin dapat langsung diandalkan", "menantikan kesempatan untuk mendiskusikan kualifikasi saya lebih lanjut", "dengan ini saya bermaksud".
- Tulis mengalir dalam 2-3 paragraf pendek seperti orang mengirim email ke HR/engineering manager. Jangan pakai bullet list panjang.
- PLAIN TEXT ONLY: jangan pakai **bold**, *italic*, #, atau backtick.
- Tutup dengan kalimat sederhana (misal: "CV saya sudah saya lampirkan. Kalau profil saya cocok, saya senang bisa ngobrol lebih lanjut. Terima kasih.") lalu tanda tangan & kontak singkat.
- Output HANYA isi emailnya saja."""

    return f"""Write a short, natural, human-sounding job application email (120-165 words) in English—like a real software engineer emailing a recruiter or engineering manager directly.

Applicant facts (ONLY use facts below):
- Name: {APPLICANT['name']} (Bandung, Indonesia)
- Applying for: {job_title} at {target_company}
- Experience: PT Dwisamsara Indonesia (Jan 2023 - present, 3+ years), B.Eng. in Informatics Engineering, UIN Sunan Gunung Djati Bandung
- Relevant work:
  1. {highlights[0]}
  2. {highlights[1]}
- Matching skills: {', '.join(matched_skills)}
- Contact: {APPLICANT['email']} | {APPLICANT['phone']} | LinkedIn: {APPLICANT['linkedin']} | GitHub: {APPLICANT['github']} | Portfolio: {APPLICANT['portfolio']}

Job excerpt:
{(job_description or '')[:1800]}

STRICT RULES:
- Start directly with: "{salutation_hint}"
- NO AI clichés or stiff phrases ("proven track record", "thrilled to apply", "hit the ground running", "leverage my expertise", "dynamic team", "I am confident that").
- Write 2-3 short, natural paragraphs—no long bullet lists.
- PLAIN TEXT ONLY: no **bold**, *italics*, #, or backticks.
- Simple, genuine sign-off (e.g., "I've attached my CV—happy to chat if my background looks like a fit.") followed by contact links.
- Output ONLY the email body."""


def _call_openai_compatible(
    base_url: str, api_key: str, model: str, prompt: str
) -> str | None:
    try:
        resp = requests.post(
            f"{base_url.rstrip('/')}/chat/completions",
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
            },
            json={
                "model": model,
                "messages": [{"role": "user", "content": prompt}],
                "temperature": 0.4,
            },
            timeout=30,
        )
        if resp.status_code == 200:
            content = resp.json()["choices"][0]["message"].get("content") or ""
            return content.strip() or None
    except Exception:
        pass
    return None


def _generate_with_gemini(prompt: str) -> str | None:
    try:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{GEMINI_MODEL}:generateContent?key={GEMINI_API_KEY}"
        resp = requests.post(
            url,
            json={"contents": [{"parts": [{"text": prompt}]}]},
            timeout=25,
        )
        if resp.status_code == 200:
            return resp.json()["candidates"][0]["content"]["parts"][0]["text"].strip()
    except Exception:
        pass
    return None


def _generate_template(
    role: str,
    job_title: str,
    company: str,
    lang: str,
    matched_skills: list[str],
) -> str:
    track = _CV_TRACK_DATA[role]
    skills_str = ", ".join(matched_skills)

    if lang == "id":
        h1 = track["highlights_id"][0]
        salutation = f"Yth. Tim Rekrutmen {company}," if company else "Halo Tim Rekrutmen,"
        company_phrase = f" di {company}" if company else ""
        return f"""{salutation}

Saya Fahriz Dimasqy, saat ini bekerja sebagai {track['title']} di PT Dwisamsara Indonesia (sejak Jan 2023). Saya melihat lowongan {job_title}{company_phrase} dan tertarik untuk ikut melamar.

Sehari-hari saya mengerjakan sistem produksi untuk kebutuhan perbankan dan fintech menggunakan {skills_str}. Salah satu yang baru saya kerjakan: {h1}

CV lengkap sudah saya lampirkan di email ini. Kalau profil saya dirasa cocok dengan kebutuhan tim, saya senang bisa berdiskusi lebih lanjut.

Terima kasih,
{APPLICANT['name']}
{APPLICANT['email']} | {APPLICANT['phone']}
LinkedIn: {APPLICANT['linkedin']}
GitHub: {APPLICANT['github']} | Portfolio: {APPLICANT['portfolio']}"""

    h1 = track["highlights_en"][0]
    salutation = f"Hi {company} Team," if company else "Hi Hiring Team,"
    at_company = f" at {company}" if company else ""
    return f"""{salutation}

I'm Fahriz Dimasqy, a {track['title']} based in Bandung with 3+ years of experience at PT Dwisamsara Indonesia (since Jan 2023). I came across your {job_title} opening{at_company} and would love to be considered.

Most of my day-to-day work involves building production banking and fintech systems with {skills_str}. Recently, I {h1[0].lower() + h1[1:]}

I've attached my CV for your review. Happy to chat if my background looks like a good fit for the team.

Thanks,
{APPLICANT['name']}
{APPLICANT['email']} | {APPLICANT['phone']}
LinkedIn: {APPLICANT['linkedin']}
GitHub: {APPLICANT['github']} | Portfolio: {APPLICANT['portfolio']}"""
