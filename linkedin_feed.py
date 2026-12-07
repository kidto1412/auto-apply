from __future__ import annotations

import re
from urllib.parse import quote_plus
from playwright.sync_api import Locator, Page

from classifier import classify_role
from config import LINKEDIN_BASE_URL
from cover_letter import generate_cover_letter
from emailer import can_send_email, send_application_email
from external_apply import try_external_portal_apply
from linkedin_browser import human_delay
from linkedin_jobs import apply_single_job_url
from tracker import already_processed, record_application, save_cover_letter_file


_HIRING_KEYWORDS = [
    "we are hiring", "we're hiring", "is hiring", "now hiring", "currently hiring",
    "hiring!", "hiring:", "hiring a ", "hiring an ", "hiring for ",
    "open position", "open positions", "open role", "open roles", "job opening",
    "membuka lowongan", "lowongan kerja", "loker ", "#hiring", "#lowongankerja", "#loker",
    "dibutuhkan segera", "dibutuhkan:", "dicari segera", "dicari:",
    "send your cv", "send cv", "send your resume", "submit your cv",
    "kirim cv", "kirimkan cv", "kirim lamaran", "lamar sekarang",
    "join our team", "bergabung bersama kami", "apply now", "drop your cv",
]

_JOB_SEEKER_EXCLUDE_PATTERNS = [
    r"#opentowork\b",
    r"\bopen\s+to\s+work\b",
    r"\bopen\s+to\s+(?:new\s+)?opportunit(?:y|ies)\b",
    r"\bopen\s+for\s+(?:new\s+)?(?:roles|opportunities|work)\b",
    r"\blooking\s+for\s+(?:a\s+)?(?:new\s+)?(?:job|role|opportunity|opportunities|position)\b",
    r"\bactively\s+looking\b",
    r"\bseeking\s+(?:a\s+)?(?:new\s+)?(?:role|job|opportunity|position)\b",
    r"\bsedang\s+mencari\s+(?:kerja|pekerjaan|kesempatan|peluang)\b",
    r"\bmencari\s+pekerjaan\b",
    r"\bsaya\s+(?:seorang|adalah)\s+.*?(?:developer|engineer|programmer)\b",
    r"\bi['’]?m\s+(?:a|an)\s+.*?(?:developer|engineer|programmer)\b",
    r"\bi\s+am\s+(?:a|an)\s+.*?(?:developer|engineer|programmer)\b",
    r"\bmy\s+(?:resume|cv|portfolio)\b",
    r"\bplease\s+(?:reach\s+out|contact\s+me|hire\s+me)\b",
    r"\bhubungi\s+saya\b",
    r"\bavailable\s+immediately\b",
    r"\bready\s+to\s+work\b",
]

_EMAIL_REGEX = re.compile(r"[a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,}")
_JOB_LINK_REGEX = re.compile(r"https?://(?:www\.)?linkedin\.com/jobs/view/\d+[^\s\"']*")
_URL_REGEX = re.compile(r"https?://[^\s\"'<>]+")


def run_feed_auto_apply(
    page: Page,
    feed_queries: list[str] | None = None,
    scan_home_feed: bool = True,
    max_applications: int = 10,
    dry_run: bool = True,
) -> dict[str, int]:
    """
    Scan LinkedIn home feed and/or content search posts for hiring announcements,
    classify the role, select the matching CV, tailor a cover letter, and apply
    via embedded LinkedIn Job link, recruiter email (SMTP), or save ready-to-send package.
    """
    stats = {"scanned": 0, "hiring_posts": 0, "applied": 0, "dry_run": 0, "skipped": 0, "failed": 0}
    urls_to_scan: list[tuple[str, str]] = []

    if scan_home_feed:
        urls_to_scan.append(("home_feed", f"{LINKEDIN_BASE_URL}/feed/"))

    for q in feed_queries or []:
        encoded = quote_plus(q)
        urls_to_scan.append(
            (f"feed_search:{q}", f"{LINKEDIN_BASE_URL}/search/results/content/?keywords={encoded}&sortBy=%22date_posted%22")
        )

    for source_label, target_url in urls_to_scan:
        if stats["applied"] + stats["dry_run"] >= max_applications:
            break

        print(f"\n[FEED] Scanning {source_label} ...")
        page.goto(target_url, wait_until="domcontentloaded")
        try:
            page.wait_for_selector(
                "div.feed-shared-update-v2, div[data-urn], div[data-id*='urn:li:activity'], "
                "div.occludable-update, main [role='article'], main [role='listitem']",
                timeout=12000,
            )
        except Exception:
            pass
        human_delay(1.5, 2.5)

        # Scroll & scan incrementally so virtualized DOM nodes aren't lost and home_feed can scan deeper
        post_selectors = [
            "div.feed-shared-update-v2",
            "div[data-urn*='activity']",
            "div[data-id*='urn:li:activity']",
            "div[data-view-name='feed-full-update']",
            "div.occludable-update",
            "main div[role='listitem']",
        ]
        is_home = source_label == "home_feed"
        target_post_cap = (
            max(80, min(250, max_applications * 10))
            if is_home
            else max(40, min(200, max_applications * 4))
        )
        max_scrolls = max(25 if is_home else 15, min(60, target_post_cap // 3))

        seen_keys: set[str] = set()
        scanned_in_source = 0
        scrolls_done = 0
        stagnant = 0
        prev_scroll_y = -1

        while scanned_in_source < target_post_cap and stats["applied"] + stats["dry_run"] < max_applications:
            posts = _get_best_post_locator(page, post_selectors)
            cur_dom_count = posts.count() if posts is not None else 0

            if cur_dom_count == 0 and scrolls_done == 0:
                print(f"[FEED][DEBUG] URL={page.url} | Title={page.title()}")

            new_in_batch = 0
            for i in range(cur_dom_count):
                if scanned_in_source >= target_post_cap or stats["applied"] + stats["dry_run"] >= max_applications:
                    break

                post = posts.nth(i)
                try:
                    _expand_see_more(post)
                    text = post.inner_text().strip()
                    if not text:
                        continue

                    post_id = _extract_post_id(post, text)
                    if post_id in seen_keys:
                        continue
                    seen_keys.add(post_id)
                    new_in_batch += 1
                    scanned_in_source += 1
                    stats["scanned"] += 1

                    if not _is_hiring_post(text):
                        continue

                    ext_id = f"feed_{post_id}"
                    if already_processed(ext_id):
                        stats["skipped"] += 1
                        continue

                    stats["hiring_posts"] += 1
                    author = _extract_post_author(post)
                    inferred_title = _infer_job_title_from_post(text)

                    emails = _extract_emails(post, text)
                    job_links = _extract_linkedin_job_links(post, text)
                    ext_links = _extract_external_links(post, text)
                    primary_target = emails[0] if emails else (job_links[0] if job_links else (ext_links[0] if ext_links else ""))

                    if already_processed(
                        external_id=ext_id,
                        company=author,
                        job_title=inferred_title,
                        apply_target=primary_target,
                    ):
                        print(f"[FEED][SKIP] Duplicate: {inferred_title} @ {author}")
                        stats["skipped"] += 1
                        continue

                    role_match = classify_role(inferred_title, text)
                    cl = generate_cover_letter(role_match.role, inferred_title, author, text)
                    cl_path = save_cover_letter_file(ext_id, author, inferred_title, cl.subject, cl.body)

                    print(
                        f"[FEED] Hiring post by '{author}' -> '{inferred_title}' | role={role_match.role} "
                        f"| CV={role_match.cv_path.name} | emails={emails} | job_links={len(job_links)}"
                    )

                    # Route 1 (Priority): Recruiter Email in post -> Send email with CV attached (or dry-run)
                    if emails:
                        recipient = emails[0]
                        if dry_run:
                            status = "dry_run_email_ready"
                            notes = f"Dry-run: would email {recipient} with {role_match.cv_path.name}"
                            stats["dry_run"] += 1
                        elif can_send_email():
                            ok, msg = send_application_email(recipient, cl.subject, cl.body, role_match.cv_path)
                            status = "emailed" if ok else "email_failed"
                            notes = msg
                            if ok:
                                stats["applied"] += 1
                            else:
                                stats["failed"] += 1
                        else:
                            status = "email_draft_saved"
                            notes = f"SMTP not configured; cover letter saved for {recipient}"
                            stats["dry_run"] += 1

                        record_application(
                            external_id=ext_id,
                            source=source_label,
                            job_title=inferred_title,
                            company=author,
                            role_category=role_match.role,
                            cv_file=role_match.cv_path.name,
                            status=status,
                            apply_target=recipient,
                            cover_letter_subject=cl.subject,
                            cover_letter_text=cl.body,
                            cover_letter_path=str(cl_path),
                            notes=notes,
                        )
                        continue

                    # Route 2: No email -> Embedded LinkedIn Job link -> Easy Apply in a new tab to preserve feed scroll
                    if job_links:
                        job_page = page.context.new_page()
                        try:
                            status, notes = apply_single_job_url(job_page, job_links[0], dry_run=dry_run)
                        finally:
                            job_page.close()
                        if status == "applied":
                            stats["applied"] += 1
                        elif status == "dry_run_ready":
                            stats["dry_run"] += 1
                        else:
                            stats["skipped"] += 1

                        record_application(
                            external_id=ext_id,
                            source=source_label,
                            job_title=inferred_title,
                            company=author,
                            role_category=role_match.role,
                            cv_file=role_match.cv_path.name,
                            status=f"routed_job:{status}",
                            apply_target=job_links[0],
                            cover_letter_subject=cl.subject,
                            cover_letter_text=cl.body,
                            cover_letter_path=str(cl_path),
                            notes=notes,
                        )
                        continue

                    # Route 3: External link -> try external portal form auto-fill
                    if ext_links:
                        ext_status, ext_url, ext_notes = try_external_portal_apply(
                            context=page.context,
                            page=page,
                            cv_path=role_match.cv_path,
                            cover_letter_body=cl.body,
                            dry_run=dry_run,
                            direct_external_url=ext_links[0],
                        )
                        if ext_status == "applied_external":
                            stats["applied"] += 1
                        elif ext_status in ("external_dry_run_ready", "external_manual_required", "external_partial_filled"):
                            stats["dry_run"] += 1
                        else:
                            stats["skipped"] += 1
                        record_application(
                            external_id=ext_id,
                            source=f"{source_label}_external",
                            job_title=inferred_title,
                            company=author,
                            role_category=role_match.role,
                            cv_file=role_match.cv_path.name,
                            status=ext_status,
                            apply_target=ext_url,
                            cover_letter_subject=cl.subject,
                            cover_letter_text=cl.body,
                            cover_letter_path=str(cl_path),
                            notes=ext_notes,
                        )
                        continue

                    # Route 4: DM-only hiring post -> save tailored package
                    apply_target = f"{LINKEDIN_BASE_URL}/feed/update/{post_id}/"
                    record_application(
                        external_id=ext_id,
                        source=source_label,
                        job_title=inferred_title,
                        company=author,
                        role_category=role_match.role,
                        cv_file=role_match.cv_path.name,
                        status="package_ready_manual",
                        apply_target=apply_target,
                        cover_letter_subject=cl.subject,
                        cover_letter_text=cl.body,
                        cover_letter_path=str(cl_path),
                        notes="Tailored cover letter & matched CV saved; apply via DM",
                    )
                    stats["dry_run"] += 1

                except Exception as exc:
                    stats["failed"] += 1
                    print(f"[FEED][WARN] Error processing post: {exc}")

            if scanned_in_source >= target_post_cap or stats["applied"] + stats["dry_run"] >= max_applications:
                break
            if scrolls_done >= max_scrolls:
                break

            cur_scroll_y = _scroll_feed_down(page, posts)
            scrolls_done += 1
            human_delay(1.2, 2.2)

            if new_in_batch == 0 and cur_scroll_y == prev_scroll_y:
                stagnant += 1
                if stagnant >= 5:
                    break
            else:
                stagnant = 0
            prev_scroll_y = cur_scroll_y

        print(f"[FEED] Scanned {scanned_in_source} posts from {source_label} (scrolls={scrolls_done})")

    return stats


def _get_best_post_locator(page: Page, post_selectors: list[str]) -> Locator | None:
    best_loc: Locator | None = None
    best_count = 0
    for sel in post_selectors:
        loc = page.locator(sel)
        try:
            c = loc.count()
        except Exception:
            c = 0
        if c > best_count:
            best_count = c
            best_loc = loc
    return best_loc


def _scroll_feed_down(page: Page, posts: Locator | None) -> int:
    if posts is not None:
        try:
            cnt = posts.count()
            if cnt > 0:
                posts.nth(cnt - 1).scroll_into_view_if_needed(timeout=3000)
        except Exception:
            pass

    scroll_pos = page.evaluate(
        """() => {
            window.scrollBy(0, Math.max(window.innerHeight * 1.5, 1800));
            const main = document.querySelector('main, .scaffold-layout__main');
            if (main && main.scrollHeight > main.clientHeight) {
                main.scrollTop += Math.max(window.innerHeight * 1.5, 1800);
            }
            return Math.round(window.scrollY || document.documentElement.scrollTop || 0);
        }"""
    )

    show_more = page.locator(
        "button:has-text('Show more results'), "
        "button:has-text('Show more feed updates'), "
        "button:has-text('Load more'), "
        "button.scaffold-finite-scroll__load-button"
    ).first
    try:
        if show_more.count() > 0 and show_more.is_visible():
            show_more.click()
            human_delay(1.0, 1.8)
    except Exception:
        pass

    return int(scroll_pos or 0)


def _expand_see_more(post: Locator) -> None:
    try:
        btn = post.locator(
            "button.feed-shared-inline-show-more-text__see-more-less-toggle, "
            "button[aria-label*='see more'], button:has-text('…more'), button:has-text('...more')"
        ).first
        if btn.count() > 0 and btn.is_visible():
            btn.click()
            human_delay(0.3, 0.6)
    except Exception:
        pass


def _is_hiring_post(text: str) -> bool:
    lower = text.lower()
    # Reject job-seeker / #opentowork posts immediately
    if any(re.search(pat, lower) for pat in _JOB_SEEKER_EXCLUDE_PATTERNS):
        return False

    has_hiring_signal = any(k in lower for k in _HIRING_KEYWORDS)
    has_dev_signal = any(
        k in lower
        for k in [
            "frontend", "front-end", "backend", "back-end", "fullstack", "full-stack",
            "full stack", "react", "vue", "node", "java", "software engineer", "web developer",
        ]
    )
    return has_hiring_signal and has_dev_signal


def _extract_post_id(post: Locator, text: str) -> str:
    urn = post.get_attribute("data-urn") or ""
    m = re.search(r"(\d{10,})", urn)
    if m:
        return m.group(1)
    return str(abs(hash(text[:200])))[:12]


def _extract_post_author(post: Locator) -> str:
    selectors = [
        ".update-components-actor__title span[dir='ltr']",
        ".update-components-actor__name span[aria-hidden='true']",
        ".feed-shared-actor__name span[dir='ltr']",
        "[data-view-name='feed-actor'] span[aria-hidden='true']",
        "a[href*='/in/'] span[aria-hidden='true']",
        "a[href*='/company/'] span[aria-hidden='true']",
        ".update-components-actor__title",
        "a[href*='/in/']",
        "a[href*='/company/']",
    ]
    for sel in selectors:
        loc = post.locator(sel).first
        try:
            if loc.count() > 0:
                txt = loc.inner_text().strip()
                if txt:
                    first_line = txt.splitlines()[0].strip()
                    first_line = re.sub(r"\s*[•·]\s*(?:1st|2nd|3rd|\d+\+?).*$", "", first_line).strip()
                    if first_line and len(first_line) <= 80:
                        return first_line
        except Exception:
            continue
    return "LinkedIn Post Author"


def _infer_job_title_from_post(text: str) -> str:
    patterns = [
        r"(?:hiring|dicari|dibutuhkan|looking for|posisi|role)\s*:?\s*(?:a\s+|an\s+)?([A-Za-z0-9\s/\-\+]{4,50}(?:Developer|Engineer|Programmer))",
        r"\b((?:Senior|Junior|Mid|Lead)?\s*(?:Front[\s\-]?End|Back[\s\-]?End|Full[\s\-]?Stack|React|Vue|Node\.js|Java|Software)\s*(?:Developer|Engineer))\b",
    ]
    for pat in patterns:
        m = re.search(pat, text, re.IGNORECASE)
        if m:
            return re.sub(r"\s+", " ", m.group(1)).strip(" :-\n")
    return "Software Engineer"


def _extract_emails(post: Locator, text: str) -> list[str]:
    found = set(_EMAIL_REGEX.findall(text))
    mailto_links = post.locator("a[href^='mailto:']")
    for i in range(mailto_links.count()):
        href = mailto_links.nth(i).get_attribute("href") or ""
        found.add(href.replace("mailto:", "").split("?")[0].strip())
    return sorted(e for e in found if not e.endswith(("example.com", "domain.com")))


def _extract_linkedin_job_links(post: Locator, text: str) -> list[str]:
    links = set(_JOB_LINK_REGEX.findall(text))
    anchors = post.locator("a[href*='/jobs/view/']")
    for i in range(anchors.count()):
        href = anchors.nth(i).get_attribute("href") or ""
        if href.startswith("/"):
            href = f"{LINKEDIN_BASE_URL}{href}"
        links.add(href.split("?")[0])
    return sorted(links)


def _extract_external_links(post: Locator, text: str) -> list[str]:
    links = set(_URL_REGEX.findall(text))
    anchors = post.locator("a[href^='http']")
    for i in range(anchors.count()):
        href = anchors.nth(i).get_attribute("href") or ""
        if "linkedin.com" not in href:
            links.add(href)
    return sorted(l for l in links if "linkedin.com" not in l)
