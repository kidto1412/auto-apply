from __future__ import annotations

import argparse
import sys

from classifier import classify_role
from config import DEFAULT_KEYWORDS, DEFAULT_LOCATION, MAX_APPLICATIONS_PER_RUN
from cover_letter import generate_cover_letter
from linkedin_browser import LinkedInSession
from linkedin_feed import run_feed_auto_apply
from linkedin_jobs import run_jobs_auto_apply
from tracker import export_csv, init_db


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="LinkedIn Auto-Apply (Jobs + Feed) with role-based CV routing & tailored cover letters."
    )
    parser.add_argument(
        "--source",
        choices=["jobs", "feed", "all"],
        default="all",
        help="Where to find jobs: 'jobs' (Easy Apply), 'feed' (Home Feed + hiring posts), or 'all' (default).",
    )
    parser.add_argument(
        "--keywords",
        nargs="+",
        default=DEFAULT_KEYWORDS,
        help="Job search keywords (e.g. 'Frontend Developer' 'Backend Developer' 'Full Stack Developer').",
    )
    parser.add_argument(
        "--location",
        default=DEFAULT_LOCATION,
        help="Job search location (default: Indonesia).",
    )
    parser.add_argument(
        "--feed-queries",
        nargs="+",
        default=[
            "lowongan frontend developer",
            "lowongan backend developer",
            "lowongan fullstack developer",
            "hiring react vue developer indonesia",
        ],
        help="Content search queries for hiring posts in LinkedIn Feed.",
    )
    parser.add_argument(
        "--no-home-feed",
        action="store_true",
        help="Skip scrolling home feed and only use --feed-queries when --source feed/all.",
    )
    parser.add_argument(
        "--max",
        type=int,
        default=MAX_APPLICATIONS_PER_RUN,
        help="Maximum applications/packages per source run.",
    )
    parser.add_argument(
        "--live",
        action="store_true",
        help="Actually submit Easy Apply & send recruiter emails. Without --live, runs in safe --dry-run mode.",
    )
    parser.add_argument(
        "--headless",
        action="store_true",
        help="Run browser headless (only recommended after initial login is saved).",
    )
    parser.add_argument(
        "--test-match",
        action="store_true",
        help="Run offline self-test on CV routing and cover letter generation without opening browser.",
    )
    return parser.parse_args()


def run_offline_self_test() -> int:
    samples = [
        (
            "Senior Frontend Engineer (React / TypeScript)",
            "PT Fintech Nusantara",
            "We need a Frontend Engineer experienced in React 18, TypeScript, Tailwind CSS, Vite, and XSS security.",
        ),
        (
            "Backend Developer - Java Spring & Microservices",
            "Bank Digital Indonesia",
            "Membangun RESTful microservices dengan Java Spring, PostgreSQL, Redis, Docker, dan sistem Maker-Checker.",
        ),
        (
            "Full Stack Developer (Vue 3 + Node.js)",
            "PT Cloud Solusi",
            "Lowongan Fullstack Developer menguasai Vue 3, Quasar, TypeScript, Node.js, PostgreSQL, dan Docker Nginx.",
        ),
    ]
    print("=== OFFLINE SELF-TEST: CV ROUTING & COVER LETTER ===\n")
    for title, company, desc in samples:
        match = classify_role(title, desc)
        cl = generate_cover_letter(match.role, title, company, desc)
        print(f"Job       : {title} @ {company}")
        print(f"Role      : {match.role} (confidence={match.confidence}, signals={match.matched_signals})")
        print(f"CV File   : {match.cv_path.name}")
        print(f"CL Meta   : lang={cl.language}, generator={cl.generator}, skills={cl.matched_skills}")
        print(f"Subject   : {cl.subject}")
        print(f"Preview   :\n{cl.body[:320]}...\n" + "-" * 60)
    return 0


def main() -> int:
    args = parse_args()
    init_db()

    if args.test_match:
        return run_offline_self_test()

    dry_run = not args.live
    mode_label = "DRY-RUN (safe preview, no submit/email)" if dry_run else "LIVE (submitting applications)"
    print(f"[AUTO-APPLY] Mode: {mode_label} | Source: {args.source} | Max: {args.max}")

    with LinkedInSession(headless=args.headless) as session:
        page = session.ensure_logged_in()

        if args.source in ("jobs", "all"):
            job_stats = run_jobs_auto_apply(
                page=page,
                keywords=args.keywords,
                location=args.location,
                max_applications=args.max,
                dry_run=dry_run,
            )
            print(f"\n[SUMMARY - JOBS] {job_stats}")

        if args.source in ("feed", "all"):
            feed_stats = run_feed_auto_apply(
                page=page,
                feed_queries=args.feed_queries,
                scan_home_feed=not args.no_home_feed,
                max_applications=args.max,
                dry_run=dry_run,
            )
            print(f"\n[SUMMARY - FEED] {feed_stats}")

    csv_path = export_csv()
    print(f"\n[DONE] Application log exported to: {csv_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
