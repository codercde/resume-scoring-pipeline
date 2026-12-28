from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Optional

from .models import (
    CPProfileResult,
    ParsedResumePayload,
    PRVerificationResult,
    RepoAuditResult,
    ScoreBreakdown,
)

ARCHETYPES_PATH = Path(__file__).resolve().parent.parent / "roles" / "archetypes.json"
ARCHETYPES = json.loads(ARCHETYPES_PATH.read_text(encoding="utf-8"))

VAGUE_VERBS = ("worked on", "helped with", "assisted with", "responsible for", "participated in", "involved in")
METRIC_RE = re.compile(r"(\d+(?:\.\d+)?%|\d+x|\$\d+|\d+\s*(?:ms|s|req/s|rps|users|k\+|m\+))", re.IGNORECASE)
MECHANISM_WORDS = (
    "index", "caching", "cache", "redis", "queue", "worker", "crdt", "websocket",
    "webhook", "idempot", "docker", "kubernetes", "postgres", "sql", "graphql",
    "oauth", "jwt", "rbac", "grpc", "protobuf", "ffmpeg", "prometheus", "ci/cd",
    "pipeline", "sharding", "partition", "mutex", "async", "batch", "rate limit",
    "compiler", "ebpf", "tls", "pqc", "encryption",
)

TIER1_CERT_KEYWORDS = (
    "solutions architect", "developer associate", "sysops", "devops engineer",
    "cka", "ckad", "cks", "oscp", "gcp professional", "azure solutions architect",
    "aws certified security", "terraform associate",
)
TIER2_CERT_KEYWORDS = (
    "cloud practitioner", "az-900", "gcp digital leader", "ai-900", "dp-900",
)
TIER3_CERT_KEYWORDS = (
    "udemy", "coursera", "youtube", "bootcamp", "participation", "workshop", "great learning", "simplilearn",
)


def score_single_repo_proof_50(audit: RepoAuditResult, project_bullets: list[str]) -> RepoAuditResult:
    """Compute deterministic 0-50 Proof score for a single project."""
    flags = list(audit.flags)

    if audit.status in ("unlinked_neutral", "private_or_404", "rate_limited"):
        # Non-punitive private/unlinked scoring: evaluate based on claim verifiability + live URL
        bullet_text = " ".join(project_bullets).lower()
        has_mech = sum(1 for w in MECHANISM_WORDS if w in bullet_text)
        has_metrics = len(METRIC_RE.findall(bullet_text))
        proof = min(38.0, 18.0 + has_mech * 4.0 + has_metrics * 4.0)
        if audit.hygiene.live_url_status == "ok":
            proof = min(50.0, proof + 10.0)
        elif audit.hygiene.live_url_status == "cold_start":
            proof = min(50.0, proof + 5.0)
        elif audit.hygiene.live_url_status == "broken":
            flags.append("broken_live_url")
        elif audit.hygiene.live_url_status == "missing" and audit.status in ("unlinked_neutral", "private_or_404"):
            proof = min(28.0, proof)
        audit.proof_score_50 = round(proof, 1)
        audit.flags = sorted(set(flags))
        return audit

    if audit.is_empty:
        audit.proof_score_50 = 0.0
        flags.append("empty_repo")
        audit.flags = sorted(set(flags))
        return audit

    if audit.clone_classification == "likely_clone":
        flags.append("likely_clone_or_copy_paste")
        audit.proof_score_50 = 10.0
        audit.complexity_tier = 4
        audit.complexity_score_50 = min(audit.complexity_score_50, 9.0)
        audit.flags = sorted(set(flags))
        return audit

    # 1. Authorship (15 pts)
    share = audit.author_commit_share
    if audit.contributor_count == 1:
        authorship = 15.0 if share >= 0.5 else 0.0
        if authorship == 0.0:
            flags.append("authorship_mismatch")
    else:
        if share >= 0.35:
            authorship = 15.0
        elif share >= 0.20:
            authorship = 10.0
        elif share >= 0.10:
            authorship = 5.0
        else:
            authorship = 0.0
            flags.append("low_authorship_share")

    # 2. Stack Truth Match (12 pts)
    if not audit.claimed_stack:
        stack_pts = 8.0
    else:
        ratio = len(audit.verified_stack) / max(len(audit.claimed_stack), 1)
        stack_pts = round(12.0 * ratio, 1)
        if ratio < 0.5:
            flags.append("stack_mismatch")

    # 3. Commit Iteration (10 pts)
    c = audit.author_commits
    if c <= 1 and audit.contributor_count == 1:
        flags.append("single_commit_dump")
    c_pts = 5.0 if c >= 15 else 3.0 if c >= 6 else 1.0 if c >= 2 else 0.0
    d = audit.active_days
    d_pts = 5.0 if d >= 14 else 3.0 if d >= 3 else 1.0 if d >= 1 else 0.0
    iter_pts = c_pts + d_pts

    # 4. Engineering Hygiene (13 pts)
    h = audit.hygiene
    live_pts = (
        2.0
        if (h.live_url_status == "ok" or h.has_release_or_pkg)
        else 1.0
        if h.live_url_status == "cold_start"
        else 0.0
    )
    if h.live_url_status == "broken":
        flags.append("broken_live_url")

    hygiene_pts = (
        (4.0 if h.has_tests else 0.0)
        + (3.0 if h.has_ci else 0.0)
        + (2.0 if h.has_docker_or_makefile else 0.0)
        + (2.0 if h.readme_chars >= 500 else 0.0)
        + live_pts
    )

    audit.proof_score_50 = round(min(50.0, authorship + stack_pts + iter_pts + hygiene_pts), 1)
    audit.flags = sorted(set(flags))
    return audit


def estimate_heuristic_complexity_50(project_bullets: list[str], readme_excerpt: str) -> tuple[int, float]:
    """Deterministic fallback for project complexity when LLM is disabled."""
    text = (" ".join(project_bullets) + " " + readme_excerpt).lower()
    hits = sum(1 for w in MECHANISM_WORDS if w in text)
    metrics = len(METRIC_RE.findall(text))
    if hits >= 5 or (hits >= 3 and metrics >= 2):
        return 1, min(50.0, 40.0 + hits)
    if hits >= 2:
        return 2, min(39.0, 26.0 + hits * 3.0)
    if hits >= 1:
        return 3, 18.0
    return 4, 8.0


def aggregate_project_scores(project_totals_100: list[float], has_strong_experience: bool) -> float:
    """Top-heavy 50/35/15 weighted average so a weak 3rd project never drags down 2 strong ones."""
    if not project_totals_100:
        return 0.0
    s = sorted(project_totals_100, reverse=True)
    if len(s) >= 3:
        return round(0.50 * s[0] + 0.35 * s[1] + 0.15 * s[2], 1)
    if len(s) == 2:
        return round(0.60 * s[0] + 0.40 * s[1], 1)
    single = s[0]
    if not has_strong_experience:
        single = min(single, 85.0)
    return round(single, 1)


def _norm_skill(s: str) -> str:
    return re.sub(r"[\s.\-_/]+", "", s.lower()).removesuffix("js")


def find_orphan_skills(payload: ParsedResumePayload) -> list[str]:
    # Strip the Technical Skills section from raw_text so skills aren't self-evidenced
    raw_without_skills = re.sub(
        r"(?is)\b(?:technical\s+)?skills\b.*?(?=\b(?:experience|projects|education|achievements)\b|\Z)",
        " ",
        payload.raw_text or "",
    )
    evidence_corpus = " ".join(
        [b for e in payload.experiences for b in e.bullets]
        + [b for p in payload.projects for b in p.bullets]
        + [" ".join(p.claimed_stack) for p in payload.projects]
        + [raw_without_skills]
    ).lower()
    norm_corpus = _norm_skill(evidence_corpus)
    orphans = []
    for skill in payload.skills:
        s = skill.strip()
        if len(s) < 2:
            continue
        ns = _norm_skill(s)
        if s.lower() not in evidence_corpus and (not ns or ns not in norm_corpus):
            orphans.append(s)
    return orphans


def score_claim_verifiability_25(payload: ParsedResumePayload, orphan_skills: list[str]) -> float:
    all_bullets = [b for e in payload.experiences for b in e.bullets] + [
        b for p in payload.projects for b in p.bullets
    ]
    if not all_bullets:
        return 8.0

    strong_bullets = 0
    vague_count = 0
    for b in all_bullets:
        low = b.lower()
        if any(v in low for v in VAGUE_VERBS):
            vague_count += 1
        has_metric = bool(METRIC_RE.search(b))
        has_mech = any(w in low for w in MECHANISM_WORDS)
        if has_metric and has_mech:
            strong_bullets += 2
        elif has_metric or has_mech:
            strong_bullets += 1

    density = min(1.0, strong_bullets / max(len(all_bullets) * 1.4, 1.0))
    base = 7.0 + 18.0 * density
    penalty = min(5.0, vague_count * 1.0) + min(4.0, max(0, len(orphan_skills) - 3) * 0.5)
    return round(max(0.0, min(25.0, base - penalty)), 1)


def score_experience_max_track_synergy(
    payload: ParsedResumePayload,
    pr_verifications: list[PRVerificationResult],
    project_audits: list[RepoAuditResult],
) -> tuple[float, float]:
    """Max-Track + Synergy across Internship/Work, Open Source, and Shipped Product."""
    # Track 1: Internship / Production Work (0-25)
    intern_score = 0.0
    for exp in payload.experiences:
        b_text = " ".join(exp.bullets).lower()
        mech_hits = sum(1 for w in MECHANISM_WORDS if w in b_text)
        metric_hits = len(METRIC_RE.findall(b_text))
        intern_score += min(12.5, 6.0 + mech_hits * 1.4 + metric_hits * 1.5)
    intern_score = min(25.0, intern_score)

    # Track 2: Open Source (0-25)
    oss_score = 0.0
    for pr in pr_verifications:
        if pr.merged and pr.is_upstream and pr.author_matched and not pr.is_docs_only:
            oss_score += 9.0
        elif pr.merged and pr.is_upstream and pr.is_docs_only:
            oss_score += 2.0
        elif pr.is_upstream and pr.author_matched:
            oss_score += 3.0
    # External-org repos (owner != candidate github_username) count as open-source contributions
    if payload.github_username:
        gh_user = payload.github_username.lower()
        for a in project_audits:
            m = re.match(r"https?://(?:www\.)?github\.com/([^/]+)/", a.github_url or "")
            if m and m.group(1).lower() != gh_user and a.status == "scored" and not a.is_fork:
                oss_score += 12.0
    # Text-based Open Source Contributions section bullets (e.g., Tailscale, Kubeflow, pgmoneta)
    oss_sec = re.search(
        r"(?is)\bopen[- ]source\s+contributions?\b(.*?)(?=\n\s*(?:experience|projects|education|skills|achievements|certifications?)\b|\Z)",
        payload.raw_text,
    )
    if oss_sec:
        oss_bullets = len(re.findall(r"(?m)^\s*[•\-\*]\s+", oss_sec.group(1)))
        oss_score += min(12.0, oss_bullets * 4.0)
    else:
        # Also catch OSS bullets under Achievements or other sections
        oss_line_hits = len(
            re.findall(
                r"(?im)^\s*[•\-\*]\s+.*\b(open[- ]source|merged\s+pr|pull\s+request|upstream|gsoc|lfx|hacktoberfest)\b",
                payload.raw_text,
            )
        )
        oss_score += min(12.0, oss_line_hits * 4.0)
    # Fallback text signal if user mentions merged upstream PRs without pasting PR links
    if oss_score == 0.0 and re.search(r"(merged\s+pr|pull\s+request|open[- ]source\s+contribut)", payload.raw_text, re.I):
        oss_score = 10.0
    oss_score = min(25.0, oss_score)

    # Track 3: Shipped Product (0-25)
    live_prod_count = sum(1 for a in project_audits if a.hygiene.live_url_status == "ok" and a.total_project_score_100 >= 70)
    shipped_score = min(25.0, live_prod_count * 12.0)

    tracks = sorted([intern_score, oss_score, shipped_score], reverse=True)
    base_exp = tracks[0]

    if tracks[1] >= 15.0:
        synergy = 5.0
    elif tracks[1] >= 10.0:
        synergy = 3.0
    else:
        synergy = 0.0

    return round(base_exp, 1), synergy


def score_spikes_max_track_synergy(
    payload: ParsedResumePayload,
    cp_profiles: list[CPProfileResult],
) -> tuple[float, float]:
    """Max-Track + Synergy across CP/Contests and Hackathons (0-15 base + up to +4 synergy)."""
    cp_score = 0.0
    for cp in cp_profiles:
        if not cp.verified or not cp.max_rating:
            continue
        if cp.platform == "codeforces":
            r = cp.max_rating
            pts = 15.0 if r >= 1900 else 13.0 if r >= 1600 else 10.0 if r >= 1400 else 7.0 if r >= 1200 else 3.0
            if cp.contests < 3:
                pts *= 0.6
            cp_score = max(cp_score, pts)
        elif cp.platform == "leetcode":
            r = cp.max_rating
            pts = 14.0 if r >= 2100 else 11.0 if r >= 1850 else 8.0 if r >= 1650 else 4.0
            cp_score = max(cp_score, pts)

    # Check ICPC / IICPC / GATE / DSA solved counts in text
    low_text = payload.raw_text.lower()
    if "icpc world finalist" in low_text:
        cp_score = 15.0
    elif "icpc regional" in low_text or "iicpc" in low_text:
        cp_score = max(cp_score, 12.0)

    gate_m = re.search(r"\bgate\b[^\n]{0,50}?(\d{2}(?:\.\d+)?)\s*(?:%|percentile)", low_text)
    if gate_m:
        pct = float(gate_m.group(1))
        if pct >= 99.0:
            cp_score = max(cp_score, 12.0)
        elif pct >= 97.5:
            cp_score = max(cp_score, 9.0)
        elif pct >= 95.0:
            cp_score = max(cp_score, 6.0)

    if cp_score < 6.0:
        lc_solved = re.findall(r"\b(\d{3,4})\+\s*(?:problems?|questions?|dsa)?[^\n]{0,40}?\b(?:leetcode|codeforces|gfg|geeksforgeeks|coding)\b|\b(?:leetcode|dsa)\b[^\n]{0,40}?\b(\d{3,4})\+\s*(?:problems?|questions?|solved)?", low_text)
        for g1, g2 in lc_solved:
            cnt = int(g1 or g2)
            if cnt >= 800:
                cp_score = max(cp_score, 6.0)
            elif cnt >= 500:
                cp_score = max(cp_score, 4.5)
            elif cnt >= 300:
                cp_score = max(cp_score, 3.0)

    # Hackathons track (0-15) — participation-only = 0
    hack_score = 0.0
    for h in payload.hackathons:
        hl = h.lower()
        if any(k in hl for k in ("winner", "1st", "first place", "champion")):
            hack_score += 10.0
        elif any(k in hl for k in ("finalist", "2nd", "3rd", "runner", "top 5", "top 10")):
            hack_score += 7.0
        elif "participat" in hl:
            hack_score += 0.0
    hack_score = min(15.0, hack_score)

    tracks = sorted([cp_score, hack_score], reverse=True)
    base_spike = round(tracks[0], 1)

    if tracks[1] >= 10.0:
        synergy = 4.0
    elif tracks[1] >= 6.0:
        synergy = 2.0
    else:
        synergy = 0.0

    return base_spike, synergy


def _has_keyword(text: str, keywords: tuple[str, ...]) -> bool:
    return any(re.search(rf"\b{re.escape(k)}\b", text) for k in keywords)


def score_certificates_tiered(certificates: list[str]) -> tuple[float, int]:
    """3-Tier certificate filter: returns (bonus_pts_max_4, tier3_noise_count)."""
    bonus = 0.0
    tier3_count = 0
    for cert in certificates:
        cl = cert.lower()
        if _has_keyword(cl, TIER1_CERT_KEYWORDS):
            bonus += 3.0
        elif _has_keyword(cl, TIER2_CERT_KEYWORDS):
            bonus += 1.5
        elif _has_keyword(cl, TIER3_CERT_KEYWORDS):
            tier3_count += 1
        else:
            tier3_count += 1
    return round(min(4.0, bonus), 1), tier3_count


def score_signal_to_noise_20(payload: ParsedResumePayload, tier3_cert_count: int) -> float:
    score = 20.0
    if payload.page_count > 1 and len(payload.experiences) < 3:
        score -= 4.0
    word_count = len(payload.raw_text.split())
    if word_count > 850:
        score -= 3.0
    elif word_count < 180:
        score -= 4.0
    if tier3_cert_count >= 3:
        score -= 2.5
    if not payload.all_links:
        score -= 2.0
    return round(max(0.0, min(20.0, score)), 1)


def compute_target_fit_100(
    payload: ParsedResumePayload,
    engineering_signal: float,
    base_spike: float,
    pr_verifications: list[PRVerificationResult],
) -> float:
    arch = ARCHETYPES.get(payload.archetype, ARCHETYPES["general_swe"])
    corpus = payload.raw_text.lower()

    if payload.job_description and len(payload.job_description.strip()) > 30:
        jd_tokens = set(re.findall(r"[a-z][a-z0-9+#.-]{2,}", payload.job_description.lower()))
        stopwords = {
            "the", "and", "for", "with", "that", "this", "from", "will", "you", "are",
            "have", "our", "your", "team", "work", "role", "experience", "years", "strong",
        }
        jd_terms = [t for t in jd_tokens if t not in stopwords][:40]
        matched = sum(1 for t in jd_terms if t in corpus)
        jd_alignment = (matched / max(len(jd_terms), 1)) * 100.0
        fit = 0.55 * engineering_signal + 0.45 * jd_alignment
    else:
        focus = arch["focus_keywords"]
        matched = sum(1 for k in focus if k in corpus)
        arch_alignment = min(100.0, (matched / max(len(focus), 1)) * 100.0)
        fit = 0.80 * engineering_signal + 0.20 * arch_alignment

    # Subtle archetype tilt
    if payload.archetype == "systems_infra" and any(p.merged and p.is_upstream for p in pr_verifications):
        fit += 4.0
    if payload.archetype == "big_tech" and base_spike >= 10.0:
        fit += 3.0

    return round(max(0.0, min(100.0, fit)), 1)


def compute_full_deterministic_scores(
    payload: ParsedResumePayload,
    project_audits: list[RepoAuditResult],
    pr_verifications: list[PRVerificationResult],
    cp_profiles: list[CPProfileResult],
    llm_complexity_overrides: Optional[dict[str, tuple[int, float]]] = None,
) -> tuple[float, float, ScoreBreakdown, list[str]]:
    # 1. Score each project out of 100 (50 Proof + 50 Complexity)
    for idx, audit in enumerate(project_audits):
        proj_bullets = payload.projects[idx].bullets if idx < len(payload.projects) else []
        score_single_repo_proof_50(audit, proj_bullets)

        if audit.clone_classification == "likely_clone":
            audit.complexity_tier = 4
            audit.complexity_score_50 = 8.0
        elif llm_complexity_overrides and audit.project_name in llm_complexity_overrides:
            tier, comp = llm_complexity_overrides[audit.project_name]
            audit.complexity_tier = tier
            audit.complexity_score_50 = max(0.0, min(50.0, comp))
        else:
            tier, comp = estimate_heuristic_complexity_50(proj_bullets, audit.readme_excerpt)
            audit.complexity_tier = tier
            audit.complexity_score_50 = comp

        # Modern tech stack bonus (+1.5 per modern tech, up to +5.0; 0 for basic HTML/CSS/clone)
        if audit.clone_classification != "likely_clone":
            modern_set = {
                "nextjs", "fastapi", "go", "rust", "postgresql", "redis", "docker",
                "kubernetes", "graphql", "grpc", "websocket", "langchain", "rag",
                "llm", "kafka", "prometheus", "terraform", "prisma", "typescript",
            }
            stack_pool = {s.lower() for s in (audit.verified_stack or audit.claimed_stack)}
            modern_hits = len(stack_pool & modern_set)
            if modern_hits > 0:
                audit.complexity_score_50 = round(min(50.0, audit.complexity_score_50 + min(5.0, modern_hits * 1.5)), 1)

        audit.total_project_score_100 = round(audit.proof_score_50 + audit.complexity_score_50, 1)

    has_strong_exp = len(payload.experiences) >= 1
    combined_projects_100 = aggregate_project_scores(
        [a.total_project_score_100 for a in project_audits],
        has_strong_experience=has_strong_exp,
    )
    technical_complexity_30 = round((combined_projects_100 / 100.0) * 30.0, 1)

    # 2. Claim Verifiability (25)
    orphan_skills = find_orphan_skills(payload)
    claim_verifiability_25 = score_claim_verifiability_25(payload, orphan_skills)

    # 3. Ownership & Execution Scope (25) + Synergy
    ownership_scope_25, exp_synergy = score_experience_max_track_synergy(
        payload, pr_verifications, project_audits
    )

    # Experienced candidates without standalone personal projects should not lose all 30 technical complexity pts
    if not payload.projects and payload.experiences:
        technical_complexity_30 = round((ownership_scope_25 / 25.0) * 24.0, 1)

    # 4. Certificates & Signal-to-Noise (20)
    cert_bonus, tier3_count = score_certificates_tiered(payload.certificates)
    signal_to_noise_20 = score_signal_to_noise_20(payload, tier3_count)

    # 5. Spikes (CP vs Hackathons)
    spike_base_15, spike_synergy = score_spikes_max_track_synergy(payload, cp_profiles)

    # 6. GitHub Credibility Modifier (+5 max, -4 penalty only on provable red flags)
    verified_repos = [a for a in project_audits if a.status == "scored"]
    has_hard_mismatch = any(
        f in a.flags
        for a in verified_repos
        for f in ("authorship_mismatch", "likely_clone_or_copy_paste", "empty_repo")
    )
    if verified_repos:
        avg_proof_pct = (sum(a.proof_score_50 for a in verified_repos) / (50.0 * len(verified_repos))) * 100.0
        gh_bonus = 5.0 if avg_proof_pct >= 75 else 3.0 if avg_proof_pct >= 60 else 1.0 if avg_proof_pct >= 45 else 0.0
    else:
        gh_bonus = 0.0
    gh_penalty = -6.0 if has_hard_mismatch else 0.0
    if not has_hard_mismatch and any("single_commit_dump" in a.flags for a in verified_repos):
        gh_penalty -= 3.0
    if not has_hard_mismatch and any("stack_mismatch" in a.flags for a in verified_repos):
        gh_penalty -= 3.0
    if any("broken_live_url" in a.flags for a in verified_repos):
        gh_penalty -= 1.5
    dead_links = sum(1 for a in project_audits if a.status == "private_or_404")
    if dead_links:
        gh_penalty -= min(6.0, dead_links * 3.0)
    if any(not cp.verified for cp in cp_profiles):
        gh_penalty -= 2.0
    if any(a.is_fork and a.author_commits == 0 for a in verified_repos):
        gh_penalty -= 4.0
    if len(orphan_skills) >= 8:
        gh_penalty -= 3.0
    if any(len(e.bullets) == 0 for e in payload.experiences):
        gh_penalty -= 2.0
    all_b = [b for e in payload.experiences for b in e.bullets] + [b for p in payload.projects for b in p.bullets]
    if all_b:
        vague_hits = sum(1 for b in all_b if any(v in b.lower() for v in VAGUE_VERBS))
        metric_hits = sum(len(METRIC_RE.findall(b)) for b in all_b)
        if vague_hits >= 3 and metric_hits == 0:
            gh_penalty -= 2.0

    # Global Bonus Pool capped at +7
    spike_contribution = round((spike_base_15 / 15.0) * 4.0, 1)
    raw_bonus_pool = exp_synergy + spike_synergy + spike_contribution + cert_bonus + gh_bonus
    capped_bonus = round(min(7.0, raw_bonus_pool), 1)

    if len(orphan_skills) >= 3:
        signal_to_noise_20 = round(max(0.0, signal_to_noise_20 - 2.0), 1)

    base_total = technical_complexity_30 + claim_verifiability_25 + ownership_scope_25 + signal_to_noise_20
    engineering_signal = round(max(0.0, min(100.0, base_total + capped_bonus + gh_penalty)), 1)

    target_fit = compute_target_fit_100(payload, engineering_signal, spike_base_15, pr_verifications)

    breakdown = ScoreBreakdown(
        technical_complexity_30=technical_complexity_30,
        claim_verifiability_25=claim_verifiability_25,
        ownership_scope_25=ownership_scope_25,
        signal_to_noise_20=signal_to_noise_20,
        experience_synergy_bonus=exp_synergy,
        spike_base_15=spike_base_15,
        spike_synergy_bonus=spike_synergy,
        cert_bonus=cert_bonus,
        github_credibility_modifier=round(gh_bonus + gh_penalty, 1),
        total_bonus_capped_15=capped_bonus,
        deductions=gh_penalty,
    )
    return engineering_signal, target_fit, breakdown, orphan_skills
