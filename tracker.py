from __future__ import annotations

import csv
import re
import sqlite3
from datetime import datetime
from pathlib import Path
from config import COVER_LETTER_DIR, DB_PATH, OUTPUT_DIR


def _ensure_dirs() -> None:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    COVER_LETTER_DIR.mkdir(parents=True, exist_ok=True)


def _normalize(value: str) -> str:
    return re.sub(r"\s+", " ", (value or "").strip().lower())


def init_db() -> None:
    _ensure_dirs()
    with sqlite3.connect(DB_PATH) as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS applications (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                external_id TEXT UNIQUE NOT NULL,
                source TEXT NOT NULL,
                job_title TEXT NOT NULL,
                company TEXT NOT NULL,
                role_category TEXT NOT NULL,
                cv_file TEXT NOT NULL,
                status TEXT NOT NULL,
                apply_target TEXT,
                cover_letter_subject TEXT,
                cover_letter_text TEXT,
                cover_letter_path TEXT,
                notes TEXT,
                created_at TEXT NOT NULL
            )
            """
        )
        # Safe migration for existing DBs
        existing_cols = {
            row[1] for row in conn.execute("PRAGMA table_info(applications)").fetchall()
        }
        for col in ("cover_letter_subject", "cover_letter_text"):
            if col not in existing_cols:
                conn.execute(f"ALTER TABLE applications ADD COLUMN {col} TEXT")
        conn.commit()


def already_processed(
    external_id: str = "",
    company: str = "",
    job_title: str = "",
    apply_target: str = "",
) -> bool:
    """
    Prevent duplicate applications across both Jobs and Feed by checking:
    1. external_id
    2. apply_target (same email or same job URL)
    3. normalized (company + job_title)
    """
    init_db()
    with sqlite3.connect(DB_PATH) as conn:
        if external_id:
            if conn.execute(
                "SELECT 1 FROM applications WHERE external_id = ? LIMIT 1",
                (external_id,),
            ).fetchone():
                return True

        target_norm = _normalize(apply_target)
        if target_norm:
            if conn.execute(
                "SELECT 1 FROM applications WHERE LOWER(TRIM(apply_target)) = ? LIMIT 1",
                (target_norm,),
            ).fetchone():
                return True

        comp_norm = _normalize(company)
        title_norm = _normalize(job_title)
        if comp_norm and title_norm and comp_norm not in ("unknown company", "linkedin post author"):
            if conn.execute(
                """
                SELECT 1 FROM applications
                WHERE LOWER(TRIM(company)) = ? AND LOWER(TRIM(job_title)) = ?
                LIMIT 1
                """,
                (comp_norm, title_norm),
            ).fetchone():
                return True

    return False


def save_cover_letter_file(external_id: str, company: str, job_title: str, subject: str, body: str) -> Path:
    _ensure_dirs()
    safe_slug = re.sub(r"[^a-zA-Z0-9_-]+", "_", f"{company}_{job_title}_{external_id}")[:80].strip("_")
    path = COVER_LETTER_DIR / f"{safe_slug}.txt"
    content = f"Subject: {subject}\n\n{body}\n"
    path.write_text(content, encoding="utf-8")
    return path


def record_application(
    external_id: str,
    source: str,
    job_title: str,
    company: str,
    role_category: str,
    cv_file: str,
    status: str,
    apply_target: str = "",
    cover_letter_subject: str = "",
    cover_letter_text: str = "",
    cover_letter_path: str = "",
    notes: str = "",
) -> None:
    init_db()
    now = datetime.now().isoformat(timespec="seconds")
    with sqlite3.connect(DB_PATH) as conn:
        conn.execute(
            """
            INSERT OR REPLACE INTO applications
            (external_id, source, job_title, company, role_category, cv_file, status,
             apply_target, cover_letter_subject, cover_letter_text, cover_letter_path, notes, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                external_id,
                source,
                job_title,
                company,
                role_category,
                cv_file,
                status,
                apply_target,
                cover_letter_subject,
                cover_letter_text,
                cover_letter_path,
                notes,
                now,
            ),
        )
        conn.commit()


def export_csv() -> Path:
    init_db()
    csv_path = OUTPUT_DIR / "applications_log.csv"
    with sqlite3.connect(DB_PATH) as conn:
        rows = conn.execute(
            """
            SELECT created_at, company, job_title, role_category, cv_file, status,
                   source, apply_target, cover_letter_subject, cover_letter_text,
                   cover_letter_path, notes, external_id
            FROM applications
            ORDER BY id DESC
            """
        ).fetchall()

    headers = [
        "created_at", "company", "job_title", "role_category", "cv_file",
        "status", "source", "apply_target", "cover_letter_subject",
        "cover_letter_text", "cover_letter_path", "notes", "external_id",
    ]
    with csv_path.open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.writer(f)
        writer.writerow(headers)
        writer.writerows(rows)
    return csv_path
