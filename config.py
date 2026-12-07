from __future__ import annotations

import os
from pathlib import Path
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")

LINKEDIN_BASE_URL = "https://www.linkedin.com"
PROFILE_URL = "https://www.linkedin.com/in/fahriz-d-a18747138/"

# Persistent browser profile so login session & cookies survive across runs
BROWSER_DATA_DIR = BASE_DIR / ".browser_profile"
DB_PATH = BASE_DIR / "applications.db"
OUTPUT_DIR = BASE_DIR / "output"
COVER_LETTER_DIR = OUTPUT_DIR / "cover_letters"

CV_PATHS = {
    "frontend": BASE_DIR / "CV_Fahriz_Dimasqy.pdf",
    "backend": BASE_DIR / "CV_Fahriz_Dimasqy_Backend.pdf",
    "fullstack": BASE_DIR / "CV_Fahriz_Dimasqy_FullStack.pdf",
}

APPLICANT = {
    "name": "Fahriz Dimasqy",
    "phone": "+62 853-1285-8608",
    "phone_local": "085312858608",
    "email": "dimasqy.fahriz@gmail.com",
    "location": "Bandung, Indonesia",
    "linkedin": PROFILE_URL,
    "github": "https://github.com/fahrizdimasqy",
    "portfolio": "https://fahrizdimasqy.github.io",
    "years_experience": "3",
}

DEFAULT_KEYWORDS = [
    k.strip()
    for k in os.getenv(
        "DEFAULT_KEYWORDS",
        "Frontend Developer,Backend Developer,Full Stack Developer",
    ).split(",")
    if k.strip()
]
DEFAULT_LOCATION = os.getenv("DEFAULT_LOCATION", "Indonesia")
MAX_APPLICATIONS_PER_RUN = int(os.getenv("MAX_APPLICATIONS_PER_RUN", "15"))
HEADLESS = os.getenv("HEADLESS", "false").lower() == "true"

OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "").strip()
OPENAI_MODEL = os.getenv("OPENAI_MODEL", "gpt-4o-mini").strip()
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "").strip()
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite").strip()
NVIDIA_API_KEY = os.getenv("NVIDIA_API_KEY", "").strip()
NVIDIA_MODEL = os.getenv("NVIDIA_MODEL", "nvidia/nemotron-3.5-super-vl-120b-a12b").strip()
NVIDIA_BASE_URL = os.getenv("NVIDIA_BASE_URL", "https://integrate.api.nvidia.com/v1").strip().rstrip("/")

SMTP_HOST = os.getenv("SMTP_HOST", "smtp.gmail.com").strip()
SMTP_PORT = int(os.getenv("SMTP_PORT", "587"))
SMTP_USER = os.getenv("SMTP_USER", APPLICANT["email"]).strip()
SMTP_PASSWORD = os.getenv("SMTP_PASSWORD", "").strip()
