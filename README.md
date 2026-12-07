# LinkedIn Auto-Apply (Jobs + Feed) — Fahriz Dimasqy

Otomasi lamaran kerja LinkedIn dari **Jobs (Easy Apply)** maupun **Feed Postingan Hiring**, dengan routing CV otomatis dan cover letter yang disesuaikan per lowongan.

## Routing CV Otomatis
- **Frontend** -> `CV_Fahriz_Dimasqy.pdf`
- **Backend** -> `CV_Fahriz_Dimasqy_Backend.pdf`
- **Full-Stack** -> `CV_Fahriz_Dimasqy_FullStack.pdf`

## Setup
```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
playwright install chromium
cp .env.example .env
```

Isi `.env` jika ingin:
- `GEMINI_API_KEY` atau `OPENAI_API_KEY` -> cover letter di-generate AI secara spesifik per JD (opsional; tanpa API key tetap berjalan dengan smart template engine ID/EN otomatis).
- `SMTP_PASSWORD` (Gmail App Password) -> otomatis kirim email + attachment CV saat menemukan postingan hiring di Feed yang mencantumkan email HR.

## Cara Pakai

1. **Test offline CV routing & cover letter:**
   ```bash
   python main.py --test-match
   ```

2. **Dry-run (Aman — login LinkedIn, cek lowongan, pilih CV, generate cover letter, berhenti sebelum Submit):**
   ```bash
   python main.py --source all --max 5
   ```
   Saat pertama kali jalan, browser Chromium akan terbuka. Login ke akun LinkedIn Anda (`https://www.linkedin.com/in/fahriz-d-a18747138/`). Session tersimpan di `.browser_profile/`.

3. **Live Apply (Jobs saja / Feed saja / Semua):**
   ```bash
   # Jobs + Feed
   python main.py --source all --live --max 10

   # Hanya LinkedIn Jobs (Easy Apply)
   python main.py --source jobs --keywords "Frontend Developer" "Backend Developer" "Full Stack Developer" --location "Indonesia" --live

   # Hanya Feed Postingan Hiring
   python main.py --source feed --live
   ```

## Output & Tracking
- `applications.db` — SQLite untuk mencegah duplikasi lamaran.
- `output/applications_log.csv` — rekap status semua lamaran, CV yang dipakai, dan target URL/email.
- `output/cover_letters/` — arsip semua cover letter yang di-generate.
