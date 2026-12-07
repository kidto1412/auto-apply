from __future__ import annotations

import re
from pathlib import Path
from urllib.parse import quote_plus
from playwright.sync_api import Locator, Page

from classifier import classify_role
from config import APPLICANT, LINKEDIN_BASE_URL
from cover_letter import generate_cover_letter
from emailer import can_send_email, send_application_email
from external_apply import try_external_portal_apply
from linkedin_browser import human_delay
from tracker import already_processed, record_application, save_cover_letter_file

_EMAIL_REGEX = re.compile(r"[a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,}")


def run_jobs_auto_apply(
    page: Page,
    keywords: list[str],
    location: str,
    max_applications: int = 10,
    dry_run: bool = True,
) -> dict[str, int]:
    """Search LinkedIn Jobs (Easy Apply) and apply with role-matched CV + cover letter."""
    stats = {"processed": 0, "applied": 0, "dry_run": 0, "skipped": 0, "failed": 0}

    for kw in keywords:
        if stats["applied"] + stats["dry_run"] >= max_applications:
            break

        for page_idx in range(4):  # up to 4 pages (start=0, 25, 50, 75)
            if stats["applied"] + stats["dry_run"] >= max_applications:
                break

            start = page_idx * 25
            search_url = (
                f"{LINKEDIN_BASE_URL}/jobs/search/"
                f"?keywords={quote_plus(kw)}&location={quote_plus(location)}&f_AL=true&start={start}"
            )
            print(f"\n[JOBS] Searching: '{kw}' in '{location}' (Easy Apply, page {page_idx + 1})")
            page.goto(search_url, wait_until="domcontentloaded")
            try:
                page.wait_for_function(
                    """() => (
                        document.querySelectorAll("a[href*='/jobs/view/']").length >= 5 ||
                        document.querySelectorAll("[data-occludable-job-id], [data-job-id], [data-entity-urn*='jobPosting']").length >= 5
                    )""",
                    timeout=10000,
                )
            except Exception:
                pass
            human_delay(1.5, 2.5)

            job_urls = _collect_job_urls(page)
            print(f"[JOBS] Found {len(job_urls)} unique job URLs for '{kw}' (page {page_idx + 1})")
            if not job_urls:
                print(f"[JOBS][DEBUG] URL={page.url} | Title={page.title()}")
                break

        for job_url in job_urls:
            if stats["applied"] + stats["dry_run"] >= max_applications:
                break

            try:
                m = re.search(r"/jobs/view/(?:[^/]+-)?(\d+)", job_url) or re.search(r"/jobs/view/([^/?]+)", job_url)
                job_id = m.group(1) if m else str(abs(hash(job_url)))[:10]
                ext_id = f"job_{job_id}"
                if already_processed(external_id=ext_id, apply_target=job_url):
                    stats["skipped"] += 1
                    continue

                page.goto(job_url, wait_until="domcontentloaded")
                human_delay(1.8, 2.8)

                title, company, description = _extract_job_details(page)
                if not title:
                    print(f"[JOBS][SKIP] Could not extract title for job_id={job_id} (URL={page.url} | PageTitle={page.title()})")
                    stats["skipped"] += 1
                    continue

                job_url = f"{LINKEDIN_BASE_URL}/jobs/view/{job_id}/"
                emails = sorted(
                    e for e in set(_EMAIL_REGEX.findall(description))
                    if not e.endswith(("example.com", "domain.com"))
                )
                primary_target = emails[0] if emails else job_url

                if already_processed(
                    external_id=ext_id,
                    company=company,
                    job_title=title,
                    apply_target=primary_target,
                ):
                    print(f"[JOBS][SKIP] Duplicate: {title} @ {company}")
                    stats["skipped"] += 1
                    continue

                role_match = classify_role(title, description)
                cl = generate_cover_letter(role_match.role, title, company, description)
                cl_path = save_cover_letter_file(ext_id, company, title, cl.subject, cl.body)

                print(
                    f"[JOBS] {title} @ {company} -> role={role_match.role} "
                    f"(conf={role_match.confidence}) | CV={role_match.cv_path.name} | CL={cl.language}/{cl.generator}"
                )

                stats["processed"] += 1

                # Priority 1: Apply via email if recruiter email is present in job description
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
                        source="linkedin_jobs_email",
                        job_title=title,
                        company=company,
                        role_category=role_match.role,
                        cv_file=role_match.cv_path.name,
                        status=status,
                        apply_target=recipient,
                        cover_letter_subject=cl.subject,
                        cover_letter_text=cl.body,
                        cover_letter_path=str(cl_path),
                        notes=notes,
                    )
                    human_delay(1.5, 3.0)
                    continue

                # Priority 2: Easy Apply
                status, notes = _handle_easy_apply_modal(
                    page=page,
                    cv_path=role_match.cv_path,
                    cover_letter_body=cl.body,
                    dry_run=dry_run,
                )
                apply_target_final = job_url
                source_final = "linkedin_jobs"

                # Priority 3: External Portal Apply if Easy Apply button was not present
                if status == "skipped" and "No Easy Apply" in notes:
                    ext_status, ext_url, ext_notes = try_external_portal_apply(
                        context=page.context,
                        page=page,
                        cv_path=role_match.cv_path,
                        cover_letter_body=cl.body,
                        dry_run=dry_run,
                    )
                    status = ext_status
                    apply_target_final = ext_url
                    notes = ext_notes
                    source_final = "linkedin_jobs_external"

                if status in ("applied", "applied_external"):
                    stats["applied"] += 1
                elif status in ("dry_run_ready", "external_dry_run_ready"):
                    stats["dry_run"] += 1
                elif status in ("skipped", "external_manual_required", "external_partial_filled", "needs_login"):
                    stats["skipped"] += 1
                else:
                    stats["failed"] += 1

                record_application(
                    external_id=ext_id,
                    source=source_final,
                    job_title=title,
                    company=company,
                    role_category=role_match.role,
                    cv_file=role_match.cv_path.name,
                    status=status,
                    apply_target=apply_target_final,
                    cover_letter_subject=cl.subject,
                    cover_letter_text=cl.body,
                    cover_letter_path=str(cl_path),
                    notes=notes,
                )
                human_delay(1.5, 3.0)

            except Exception as exc:
                stats["failed"] += 1
                print(f"[JOBS][WARN] Error processing card: {exc}")
                _dismiss_modal_if_open(page)

    return stats


def apply_single_job_url(page: Page, job_url: str, dry_run: bool = True) -> tuple[str, str]:
    """Open a specific LinkedIn job URL (e.g. linked from a Feed post) and run Easy Apply."""
    m = re.search(r"/jobs/view/(\d+)", job_url)
    job_id = m.group(1) if m else str(abs(hash(job_url)))[:10]
    ext_id = f"job_{job_id}"
    if already_processed(ext_id):
        return "skipped", "Already processed"

    page.goto(job_url, wait_until="domcontentloaded")
    human_delay(2.0, 3.5)

    title, company, description = _extract_job_details(page)
    if not title:
        return "failed", "Could not extract job details from URL"

    if already_processed(external_id=ext_id, company=company, job_title=title, apply_target=job_url):
        return "skipped", "Duplicate job already processed"

    role_match = classify_role(title, description)
    cl = generate_cover_letter(role_match.role, title, company, description)
    cl_path = save_cover_letter_file(ext_id, company, title, cl.subject, cl.body)

    status, notes = _handle_easy_apply_modal(page, role_match.cv_path, cl.body, dry_run=dry_run)
    record_application(
        external_id=ext_id,
        source="linkedin_feed_job_link",
        job_title=title,
        company=company,
        role_category=role_match.role,
        cv_file=role_match.cv_path.name,
        status=status,
        apply_target=job_url,
        cover_letter_subject=cl.subject,
        cover_letter_text=cl.body,
        cover_letter_path=str(cl_path),
        notes=notes,
    )
    return status, notes


def _collect_job_urls(page: Page) -> list[str]:
    list_container = page.locator(
        "div.jobs-search-results-list, ul.scaffold-layout__list-container, "
        "div.scaffold-layout__list > div > ul, div.scaffold-layout__list"
    ).first
    if list_container.count() > 0:
        for _ in range(4):
            try:
                list_container.evaluate("el => el.scrollBy(0, 700)")
            except Exception:
                page.mouse.wheel(0, 700)
            human_delay(0.5, 0.9)
    else:
        for _ in range(3):
            page.mouse.wheel(0, 700)
            human_delay(0.5, 0.9)

    seen: set[str] = set()
    urls: list[str] = []

    # 1. Extract from data-occludable-job-id / data-job-id / data-entity-urn attributes
    for attr in ("data-occludable-job-id", "data-job-id", "data-entity-urn"):
        nodes = page.locator(f"[{attr}]")
        for i in range(min(nodes.count(), 60)):
            val = (nodes.nth(i).get_attribute(attr) or "").strip()
            m_urn = re.search(r"(\d{6,})", val)
            if m_urn:
                u = f"{LINKEDIN_BASE_URL}/jobs/view/{m_urn.group(1)}/"
                if u not in seen:
                    seen.add(u)
                    urls.append(u)

    # 2. Extract from all /jobs/view/ anchor links
    links = page.locator("a[href*='/jobs/view/']")
    for i in range(min(links.count(), 80)):
        href = (links.nth(i).get_attribute("href") or "").split("?")[0].strip()
        if not href:
            continue
        if href.startswith("/"):
            href = f"{LINKEDIN_BASE_URL}{href}"
        # Normalize id.linkedin.com -> www.linkedin.com so session cookies apply
        href = re.sub(r"^https?://[a-z]{2}\.linkedin\.com", LINKEDIN_BASE_URL, href)
        if href not in seen:
            seen.add(href)
            urls.append(href)

    return urls[:40]


def _extract_job_id(card: Locator) -> str:
    for attr in ["data-occludable-job-id", "data-job-id"]:
        val = card.get_attribute(attr)
        if val and val.strip().isdigit():
            return val.strip()
    link = card.locator("a[href*='/jobs/view/']").first
    if link.count() > 0:
        href = link.get_attribute("href") or ""
        m = re.search(r"/jobs/view/(\d+)", href)
        if m:
            return m.group(1)
    return ""


def _first_non_empty_text(page: Page, selectors: list[str]) -> str:
    for sel in selectors:
        loc = page.locator(sel)
        cnt = loc.count()
        for i in range(min(cnt, 3)):
            try:
                txt = loc.nth(i).inner_text().strip()
                if txt:
                    return txt
            except Exception:
                pass
    return ""


def _extract_job_details(page: Page) -> tuple[str, str, str]:
    try:
        page.wait_for_function(
            """() => Array.from(document.querySelectorAll(
                "h1, .topcard__title, .job-details-jobs-unified-top-card__job-title"
            )).some(el => el.innerText && el.innerText.trim().length > 2)""",
            timeout=8000,
        )
    except Exception:
        pass

    title = _first_non_empty_text(
        page,
        [
            ".job-details-jobs-unified-top-card__job-title h1",
            ".job-details-jobs-unified-top-card__job-title",
            "h1.topcard__title",
            "h1.t-24",
            "div.jobs-details__main-content h1",
            "main h1",
            "h1",
        ],
    )
    if title:
        title = title.splitlines()[0].strip()

    # Fallback: parse from document <title>, e.g. "Frontend Developer at mytripology — ..."
    page_title = page.title() or ""
    if not title and " at " in page_title:
        title = page_title.split(" at ")[0].strip()

    company = _first_non_empty_text(
        page,
        [
            ".job-details-jobs-unified-top-card__company-name a",
            ".job-details-jobs-unified-top-card__company-name",
            "a.topcard__org-name-link",
            "span.topcard__flavor",
            ".jobs-unified-top-card__company-name a",
            "div.jobs-details__main-content a[href*='/company/']",
        ],
    )
    company = company.splitlines()[0].strip() if company else ""
    if not company and " at " in page_title:
        rest = page_title.split(" at ", 1)[1]
        company = rest.split("—")[0].split("|")[0].split("-")[0].strip()
    if not company:
        company = "Unknown Company"

    description = _first_non_empty_text(
        page,
        [
            "#job-details",
            "div.jobs-description__content",
            "div.jobs-box__html-content",
            "div.show-more-less-html__markup",
            "div.description__text",
            "article.jobs-description__container",
        ],
    )
    return title, company, description


def _handle_easy_apply_modal(
    page: Page,
    cv_path: Path,
    cover_letter_body: str,
    dry_run: bool,
) -> tuple[str, str]:
    apply_btn = page.locator(
        "button.jobs-apply-button:has-text('Easy Apply'), "
        "button[aria-label*='Easy Apply']"
    ).first

    if apply_btn.count() == 0 or not apply_btn.is_visible():
        return "skipped", "No Easy Apply button (external apply or already applied)"

    apply_btn.click()
    human_delay(1.2, 2.0)

    modal = page.locator("div.jobs-easy-apply-modal, div[role='dialog']").first
    if modal.count() == 0:
        return "failed", "Easy Apply modal did not open"

    for step in range(1, 9):
        _fill_modal_step_fields(modal, cv_path, cover_letter_body)
        human_delay(0.8, 1.4)

        submit_btn = modal.locator("button[aria-label='Submit application'], button:has-text('Submit application')").first
        if submit_btn.count() > 0 and submit_btn.is_visible():
            if dry_run:
                print("  -> [DRY-RUN] Reached Submit button. Discarding draft without submitting.")
                _dismiss_modal_if_open(page)
                return "dry_run_ready", f"Dry-run completed at step {step}; CV {cv_path.name} ready"
            submit_btn.click()
            human_delay(2.0, 3.0)
            _dismiss_post_apply_popup(page)
            print("  -> [APPLIED] Application submitted!")
            return "applied", f"Submitted Easy Apply with {cv_path.name}"

        review_btn = modal.locator("button[aria-label='Review your application'], button:has-text('Review')").first
        if review_btn.count() > 0 and review_btn.is_visible():
            review_btn.click()
            human_delay(1.0, 1.8)
            continue

        next_btn = modal.locator("button[aria-label='Continue to next step'], button:has-text('Next')").first
        if next_btn.count() > 0 and next_btn.is_visible():
            next_btn.click()
            human_delay(1.0, 1.8)
            continue

        break

    _dismiss_modal_if_open(page)
    return "needs_manual_input", "Modal had custom required questions that need manual review"


def _fill_modal_step_fields(modal: Locator, cv_path: Path, cover_letter_body: str) -> None:
    # 1. Upload matched CV PDF if a file input is present
    file_inputs = modal.locator("input[type='file']")
    for i in range(file_inputs.count()):
        inp = file_inputs.nth(i)
        try:
            inp.set_input_files(str(cv_path))
            human_delay(0.8, 1.4)
        except Exception:
            pass

    # 2. Fill empty text inputs (phone, years of experience, etc.)
    text_inputs = modal.locator("input[type='text'], input[type='tel'], input[type='number']")
    for i in range(text_inputs.count()):
        inp = text_inputs.nth(i)
        try:
            if not inp.is_visible() or inp.input_value().strip():
                continue
            label_text = _get_input_label(modal, inp).lower()
            if "phone" in label_text or "mobile" in label_text or "telepon" in label_text:
                inp.fill(APPLICANT["phone_local"])
            elif "year" in label_text or "tahun" in label_text or "experience" in label_text:
                inp.fill(APPLICANT["years_experience"])
            elif "city" in label_text or "location" in label_text or "kota" in label_text:
                inp.fill("Bandung, Indonesia")
            elif "linkedin" in label_text:
                inp.fill(APPLICANT["linkedin"])
            elif "github" in label_text:
                inp.fill(APPLICANT["github"])
            elif "portfolio" in label_text or "website" in label_text:
                inp.fill(APPLICANT["portfolio"])
        except Exception:
            pass

    # 3. Fill cover letter / summary textareas if empty
    textareas = modal.locator("textarea")
    for i in range(textareas.count()):
        ta = textareas.nth(i)
        try:
            if ta.is_visible() and not ta.input_value().strip():
                ta.fill(cover_letter_body[:2000])
        except Exception:
            pass


def _get_input_label(modal: Locator, inp: Locator) -> str:
    inp_id = inp.get_attribute("id")
    if inp_id:
        lbl = modal.locator(f"label[for='{inp_id}']").first
        if lbl.count() > 0:
            return lbl.inner_text()
    return inp.get_attribute("aria-label") or ""


def _dismiss_modal_if_open(page: Page) -> None:
    try:
        close_btn = page.locator("button[aria-label='Dismiss']").first
        if close_btn.count() > 0 and close_btn.is_visible():
            close_btn.click()
            human_delay(0.5, 1.0)
            discard_btn = page.locator("button[data-control-name='discard_application_confirm_btn'], button:has-text('Discard')").first
            if discard_btn.count() > 0 and discard_btn.is_visible():
                discard_btn.click()
                human_delay(0.5, 1.0)
    except Exception:
        pass


def _dismiss_post_apply_popup(page: Page) -> None:
    try:
        done_btn = page.locator("button[aria-label='Dismiss'], button:has-text('Done')").first
        if done_btn.count() > 0 and done_btn.is_visible():
            done_btn.click()
    except Exception:
        pass
