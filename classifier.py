from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from config import CV_PATHS


@dataclass(frozen=True)
class RoleMatch:
    role: str  # "frontend" | "backend" | "fullstack"
    cv_path: Path
    confidence: float
    matched_signals: list[str]


_FULLSTACK_TITLE_PATTERNS = [
    r"\bfull[\s\-_]?stack\b",
    r"\bfullstack\b",
    r"\bmern\b",
    r"\bmean\b",
    r"\bmevn\b",
]

_FRONTEND_TITLE_PATTERNS = [
    r"\bfront[\s\-_]?end\b",
    r"\bfrontend\b",
    r"\breact(?:\.?js)?\b",
    r"\bvue(?:\.?js)?\b",
    r"\bnext\.?js\b",
    r"\bnuxt(?:\.?js)?\b",
    r"\bangular\b",
    r"\bui\s*(?:developer|engineer)\b",
    r"\bweb\s*ui\b",
    r"\btypescript\s*(?:developer|engineer)\b",
]

_BACKEND_TITLE_PATTERNS = [
    r"\bback[\s\-_]?end\b",
    r"\bbackend\b",
    r"\bjava\s*spring\b",
    r"\bspring\s*boot\b",
    r"\bnode\.?js\b",
    r"\bmicroservice",
    r"\bapi\s*(?:developer|engineer)\b",
    r"\bserver[\s\-_]?side\b",
    r"\bgolang\b",
    r"\bgo\s*(?:developer|engineer)\b",
    r"\bpython\s*(?:developer|engineer)\b",
    r"\bphp\b|\blaravel\b",
]

_FRONTEND_DESC_KEYWORDS = [
    "react", "vue", "vue 3", "quasar", "next.js", "nuxt", "typescript",
    "tailwind", "shadcn", "pinia", "vuex", "zustand", "tanstack", "vite",
    "html5", "css3", "scss", "pwa", "responsive", "figma", "ui/ux",
    "apexcharts", "echarts", "frontend", "front-end",
]

_BACKEND_DESC_KEYWORDS = [
    "rest api", "restful", "microservices", "java spring", "spring boot",
    "node.js", "express", "nestjs", "postgresql", "mysql", "redis",
    "database", "schema", "sql", "docker", "nginx", "ci/cd", "rabbitmq",
    "kafka", "authentication", "rbac", "backend", "back-end", "audit",
]


def _count_matches(text: str, patterns: list[str], is_regex: bool = True) -> list[str]:
    found: list[str] = []
    for pat in patterns:
        if is_regex:
            if re.search(pat, text, re.IGNORECASE):
                found.append(pat.replace(r"\b", ""))
        else:
            if re.search(rf"\b{re.escape(pat)}\b", text, re.IGNORECASE):
                found.append(pat)
    return found


def classify_role(title: str, description: str = "") -> RoleMatch:
    """
    Classify a job or hiring post into 'frontend', 'backend', or 'fullstack'
    and return the corresponding CV path.
    """
    title_l = (title or "").lower()
    desc_l = (description or "").lower()

    # 1. Explicit title match has highest priority
    fs_title = _count_matches(title_l, _FULLSTACK_TITLE_PATTERNS, is_regex=True)
    fe_title = _count_matches(title_l, _FRONTEND_TITLE_PATTERNS, is_regex=True)
    be_title = _count_matches(title_l, _BACKEND_TITLE_PATTERNS, is_regex=True)

    if fs_title or (fe_title and be_title):
        role = "fullstack"
        signals = fs_title or (fe_title + be_title)
        return _build_result(role, 0.95, signals)

    if fe_title and not be_title:
        return _build_result("frontend", 0.92, fe_title)

    if be_title and not fe_title:
        return _build_result("backend", 0.92, be_title)

    # 2. Fall back to weighted description + title scoring
    fe_desc = _count_matches(f"{title_l} {desc_l}", _FRONTEND_DESC_KEYWORDS, is_regex=False)
    be_desc = _count_matches(f"{title_l} {desc_l}", _BACKEND_DESC_KEYWORDS, is_regex=False)
    fs_desc = _count_matches(desc_l, _FULLSTACK_TITLE_PATTERNS, is_regex=True)

    fe_score = len(fe_desc)
    be_score = len(be_desc)

    if fs_desc or (fe_score >= 3 and be_score >= 3 and abs(fe_score - be_score) <= 2):
        return _build_result("fullstack", 0.80, fs_desc or (fe_desc[:3] + be_desc[:3]))

    if fe_score > be_score:
        conf = min(0.88, 0.55 + 0.05 * (fe_score - be_score))
        return _build_result("frontend", conf, fe_desc[:6])

    if be_score > fe_score:
        conf = min(0.88, 0.55 + 0.05 * (be_score - fe_score))
        return _build_result("backend", conf, be_desc[:6])

    # 3. Default to fullstack when generic "Software Engineer" has equal/no signals
    return _build_result("fullstack", 0.55, ["default_general_swe"])


def _build_result(role: str, confidence: float, signals: list[str]) -> RoleMatch:
    cv_path = CV_PATHS[role]
    if not cv_path.exists():
        raise FileNotFoundError(f"CV file for role '{role}' not found at: {cv_path}")
    return RoleMatch(
        role=role,
        cv_path=cv_path,
        confidence=round(confidence, 2),
        matched_signals=signals,
    )
