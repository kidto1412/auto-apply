from __future__ import annotations

from pathlib import Path
from playwright.sync_api import BrowserContext, Page
from config import APPLICANT
from linkedin_browser import human_delay


_CAPTCHA_OR_LOGIN_MARKERS = [
    "captcha", "recaptcha", "turnstile", "hcaptcha", "verify you are human",
    "sign in to", "log in to", "create an account", "forgot password",
]


def try_external_portal_apply(
    context: BrowserContext,
    page: Page,
    cv_path: Path,
    cover_letter_body: str,
    dry_run: bool = True,
    direct_external_url: str | None = None,
) -> tuple[str, str, str]:
    """
    Attempt to apply via an external job portal (either by clicking LinkedIn's external Apply
    button or by navigating to direct_external_url).
    Returns (status, apply_target_url, notes).
    """
    target_page: Page | None = None
    opened_new_tab = False

    try:
        if direct_external_url:
            target_page = context.new_page()
            opened_new_tab = True
            target_page.set_default_timeout(15000)
            target_page.goto(direct_external_url, wait_until="domcontentloaded")
            human_delay(2.0, 3.5)
        else:
            apply_btn = page.locator(
                "button.jobs-apply-button:has-text('Apply'), "
                "a.jobs-apply-button:has-text('Apply'), "
                "a[data-tracking-control-name*='apply'], "
                "button:has-text('Apply')"
            ).first

            if apply_btn.count() == 0 or not apply_btn.is_visible():
                return "skipped", page.url, "No Easy Apply or External Apply button found"

            # Clicking external Apply may open a new tab or navigate in the same tab
            try:
                with context.expect_page(timeout=6000) as new_page_info:
                    apply_btn.click()
                target_page = new_page_info.value
                opened_new_tab = True
                target_page.wait_for_load_state("domcontentloaded", timeout=15000)
            except Exception:
                target_page = page
                human_delay(2.5, 4.0)

        assert target_page is not None
        final_url = target_page.url

        # If LinkedIn itself redirected to authwall/login
        if "linkedin.com/login" in final_url or "linkedin.com/uas/login" in final_url:
            return "needs_login", final_url, "External apply triggered LinkedIn login wall"

        body_lower = (target_page.locator("body").inner_text() or "").lower()
        if any(m in body_lower for m in _CAPTCHA_OR_LOGIN_MARKERS):
            # Only treat as blocked if there is no visible file/form input we can fill
            if target_page.locator("input[type='file'], form input[type='email']").count() == 0:
                return (
                    "external_manual_required",
                    final_url,
                    f"External portal requires login/CAPTCHA; CV={cv_path.name} & cover letter ready",
                )

        filled_count = _autofill_external_form(target_page, cv_path, cover_letter_body)
        if filled_count == 0:
            return (
                "external_manual_required",
                final_url,
                f"No standard form fields detected on {final_url}; CV={cv_path.name} & cover letter saved",
            )

        submit_btn = target_page.locator(
            "button[type='submit']:visible, input[type='submit']:visible, "
            "button:has-text('Submit Application'):visible, "
            "button:has-text('Submit'):visible, "
            "button:has-text('Apply Now'):visible, "
            "button:has-text('Kirim'):visible"
        ).first

        if submit_btn.count() > 0:
            if dry_run:
                return (
                    "external_dry_run_ready",
                    final_url,
                    f"Dry-run: filled {filled_count} fields + {cv_path.name} on external portal",
                )
            submit_btn.click()
            human_delay(2.5, 4.0)
            return (
                "applied_external",
                final_url,
                f"Submitted external portal form ({filled_count} fields) with {cv_path.name}",
            )

        return (
            "external_partial_filled",
            final_url,
            f"Filled {filled_count} fields on external portal; manual final step needed",
        )

    except Exception as exc:
        return "failed", direct_external_url or page.url, f"External portal error: {exc}"
    finally:
        if opened_new_tab and target_page is not None:
            try:
                target_page.close()
            except Exception:
                pass


def _autofill_external_form(page: Page, cv_path: Path, cover_letter_body: str) -> int:
    filled = 0

    # 1. Upload CV PDF
    file_inputs = page.locator("input[type='file']")
    for i in range(file_inputs.count()):
        try:
            file_inputs.nth(i).set_input_files(str(cv_path))
            filled += 1
            human_delay(0.6, 1.0)
        except Exception:
            pass

    # 2. Fill text/email/tel/url inputs based on name, id, placeholder, aria-label, or <label>
    inputs = page.locator(
        "input[type='text'], input[type='email'], input[type='tel'], "
        "input[type='url'], input[type='number'], input:not([type])"
    )
    for i in range(min(inputs.count(), 40)):
        inp = inputs.nth(i)
        try:
            if not inp.is_visible() or inp.input_value().strip():
                continue
            hint = _collect_field_hint(page, inp)
            val = _match_value_for_hint(hint)
            if val:
                inp.fill(val)
                filled += 1
        except Exception:
            pass

    # 3. Fill cover letter / summary textareas
    textareas = page.locator("textarea")
    for i in range(min(textareas.count(), 10)):
        ta = textareas.nth(i)
        try:
            if ta.is_visible() and not ta.input_value().strip():
                ta.fill(cover_letter_body[:3000])
                filled += 1
        except Exception:
            pass

    return filled


def _collect_field_hint(page: Page, inp) -> str:
    parts = [
        inp.get_attribute("name") or "",
        inp.get_attribute("id") or "",
        inp.get_attribute("placeholder") or "",
        inp.get_attribute("aria-label") or "",
    ]
    inp_id = inp.get_attribute("id")
    if inp_id:
        lbl = page.locator(f"label[for='{inp_id}']").first
        if lbl.count() > 0:
            parts.append(lbl.inner_text() or "")
    return " ".join(parts).lower()


def _match_value_for_hint(hint: str) -> str:
    if "first" in hint and "name" in hint:
        return "Fahriz"
    if "last" in hint and "name" in hint:
        return "Dimasqy"
    if any(k in hint for k in ("full name", "fullname", "nama lengkap", "your name", "name")):
        return APPLICANT["name"]
    if "email" in hint or "e-mail" in hint:
        return APPLICANT["email"]
    if any(k in hint for k in ("phone", "mobile", "telepon", "whatsapp", "hp")):
        return APPLICANT["phone"]
    if "linkedin" in hint:
        return APPLICANT["linkedin"]
    if "github" in hint:
        return APPLICANT["github"]
    if any(k in hint for k in ("portfolio", "website", "personal site", "url")):
        return APPLICANT["portfolio"]
    if any(k in hint for k in ("city", "location", "kota", "domisili", "address")):
        return APPLICANT["location"]
    if any(k in hint for k in ("year", "experience", "pengalaman")):
        return APPLICANT["years_experience"]
    return ""
