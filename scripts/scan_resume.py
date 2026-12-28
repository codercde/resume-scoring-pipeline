#!/usr/bin/env python3
"""
Standalone Complete Resume Shortlisting Scanner CLI.
Runs full PDF section & embedded-link parsing, live GitHub repo/manifest/commit/PR audits,
live Competitive Programming (LeetCode/Codeforces) verification, deterministic 2-axis scoring,
orphan skill detection, and Recruiter X-Ray / Shortlist Delta feedback — in-process with zero external server required.

Usage:
  python scan_resume.py <resume1.pdf> [resume2.pdf ...] [--archetype general_swe|early_stage_startup|big_tech|systems_infra] [--jd "Job description..."] [--json]
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
from pathlib import Path

SKILL_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(SKILL_ROOT))


def _load_env() -> None:
    candidates = [
        SKILL_ROOT / ".env",
        Path.cwd() / ".env",
    ]
    for env_path in candidates:
        if not env_path.exists():
            continue
        for line in env_path.read_text(encoding="utf-8-sig", errors="ignore").splitlines():
            s = line.strip()
            if not s or s.startswith("#") or "=" not in s:
                continue
            k, v = s.split("=", 1)
            k = k.strip()
            v = v.strip().strip('"').strip("'")
            if k == "GITHUB_TOKEN" and (len(v) < 20 or v.startswith("your_")):
                continue
            if k and v and not os.getenv(k):
                os.environ[k] = v


_load_env()

from engine.cp_verifier import verify_cp_profiles  # noqa: E402
from engine.github_verifier import audit_projects_batch, verify_oss_prs  # noqa: E402
from engine.llm_evaluator import run_llm_evaluation  # noqa: E402
from engine.models import ParsedResumePayload, ScoreReport  # noqa: E402
from engine.pdf_parser import parse_pdf_to_payload  # noqa: E402
from engine.scoring_engine import compute_full_deterministic_scores  # noqa: E402


async def scan_single_pdf(
    pdf_path: Path,
    archetype: str = "general_swe",
    job_description: str | None = None,
) -> tuple[ParsedResumePayload, ScoreReport]:
    payload = parse_pdf_to_payload(
        str(pdf_path),
        archetype=archetype,  # type: ignore[arg-type]
        job_description=job_description,
    )

    project_audits, pr_verifications, cp_profiles = await asyncio.gather(
        audit_projects_batch(payload.projects, payload.github_username, payload.candidate_email),
        verify_oss_prs(payload.oss_pr_urls, payload.github_username),
        verify_cp_profiles(payload.coding_profiles),
    )

    _, _, _, orphan_skills = compute_full_deterministic_scores(
        payload, project_audits, pr_verifications, cp_profiles
    )

    mode, llm_out = await run_llm_evaluation(payload, project_audits, orphan_skills)
    complexity_overrides = {
        item.project_name: (item.complexity_tier, item.complexity_score_50)
        for item in llm_out.project_complexities
    }

    eng_score, target_fit, breakdown, orphan_skills = compute_full_deterministic_scores(
        payload,
        project_audits,
        pr_verifications,
        cp_profiles,
        llm_complexity_overrides=complexity_overrides or None,
    )

    low_band = max(0, round(eng_score - 2))
    high_band = min(100, round(eng_score + 2))

    report = ScoreReport(
        mode=mode,  # type: ignore[arg-type]
        archetype=payload.archetype,
        engineering_signal_score=eng_score,
        target_fit_score=target_fit,
        score_band=f"{low_band}-{high_band} / 100",
        breakdown=breakdown,
        project_audits=project_audits,
        pr_verifications=pr_verifications,
        cp_profiles=cp_profiles,
        orphan_skills=orphan_skills,
        recruiter_xray_takeaways=llm_out.recruiter_xray_takeaways,
        recruiter_xray_red_flag=llm_out.recruiter_xray_red_flag,
        evidence_quotes=llm_out.evidence_quotes,
        shortlist_delta=llm_out.shortlist_delta,
        interview_grill_warnings=llm_out.interview_grill_warnings,
        bullet_rewrites=llm_out.bullet_rewrites,
    )
    return payload, report


def print_human_report(pdf_path: Path, payload: ParsedResumePayload, r: ScoreReport) -> None:
    b = r.breakdown
    print("=" * 80)
    print(f"CANDIDATE: {payload.candidate_name}  |  FILE: {pdf_path.name} ({payload.page_count}p)")
    print(f"Email: {payload.candidate_email or 'n/a'}  |  GitHub: {payload.github_username or 'n/a'}  |  Mode: {r.mode}  |  Archetype: {r.archetype}")
    print("-" * 80)
    print(f"  ENGINEERING SIGNAL SCORE : {r.engineering_signal_score} / 100   (Band: {r.score_band})")
    print(f"  TARGET ROLE FIT SCORE    : {r.target_fit_score} / 100")
    print("-" * 80)

    print("[1] PARSED RESUME INVENTORY")
    print(f"  - Skills ({len(payload.skills)}): {', '.join(payload.skills[:18])}{'...' if len(payload.skills) > 18 else ''}")
    print(f"  - Experiences ({len(payload.experiences)}): " + (
        "; ".join(f"{e.role} @ {e.company} ({len(e.bullets)} bullets)" for e in payload.experiences) or "None"
    ))
    print(f"  - Projects ({len(payload.projects)}): " + (
        "; ".join(f"{p.name} [{'GH' if p.github_url else 'no-GH'}]" for p in payload.projects) or "None"
    ))
    print(f"  - OSS PR Links ({len(payload.oss_pr_urls)}) | CP Handles: {payload.coding_profiles or 'None'}")
    print(f"  - Hackathons/Awards ({len(payload.hackathons)}): {payload.hackathons[:3] or 'None'}")
    print(f"  - Certificates ({len(payload.certificates)}): {payload.certificates[:4] or 'None'}")

    print("\n[2] 9-PILLAR SCORE BREAKDOWN")
    print(f"  - Technical Complexity & Depth      : {b.technical_complexity_30} / 30")
    print(f"  - Claim Verifiability & Anti-Fluff  : {b.claim_verifiability_25} / 25")
    print(f"  - Ownership & Execution Scope       : {b.ownership_scope_25} / 25  (+{b.experience_synergy_bonus} synergy)")
    print(f"  - Signal-to-Noise & Scannability    : {b.signal_to_noise_20} / 20")
    print(f"  - CP / Hackathon Spike              : {b.spike_base_15} / 15  (+{b.spike_synergy_bonus} synergy)")
    print(f"  - Tiered Certificates Bonus         : +{b.cert_bonus}")
    print(f"  - GitHub Credibility Modifier       : {b.github_credibility_modifier:+}")
    print(f"  - Global Bonus Pool (capped +15)    : +{b.total_bonus_capped_15}  |  Deductions: -{b.deductions}")

    print("\n[3] LIVE GITHUB REPOSITORY AUDITS")
    if not r.project_audits:
        print("  - No projects audited (experience-only profile).")
    for a in r.project_audits:
        print(
            f"  * {a.project_name} [{a.status}] -> {a.total_project_score_100}/100 "
            f"(Proof {a.proof_score_50}/50 + Complexity Tier {a.complexity_tier}: {a.complexity_score_50}/50)"
        )
        if a.github_url:
            print(
                f"      URL: {a.github_url} | fork={a.is_fork} | commits={a.author_commits} "
                f"(share={a.author_commit_share:.0%}) | active_days={a.active_days} | code={a.code_kb}KB | clone={a.clone_classification}"
            )
            print(
                f"      Verified stack: {a.verified_stack or 'n/a'} | Missing claimed: {a.missing_claimed_stack or 'none'} | "
                f"Hygiene: tests={a.hygiene.has_tests}, ci={a.hygiene.has_ci}, docker={a.hygiene.has_docker_or_makefile}, live={a.hygiene.live_url_status}"
            )
        if a.flags:
            print(f"      Flags: {a.flags}")

    if r.cp_profiles or r.pr_verifications:
        print("\n[4] LIVE CP & OPEN-SOURCE PR VERIFICATION")
        for cp in r.cp_profiles:
            print(f"  * {cp.platform}: {cp.handle} | verified={cp.verified} | rating={cp.rating} (max={cp.max_rating}) | contests={cp.contests} | badge={cp.rank_label}")
        for pr in r.pr_verifications:
            print(f"  * PR {pr.url} | merged={pr.merged} | upstream={pr.is_upstream} | author_matched={pr.author_matched} | +{pr.additions}/-{pr.deletions}")

    print(f"\n[5] ORPHAN SKILLS ({len(r.orphan_skills)})")
    print(f"  {r.orphan_skills or 'None — every listed skill is backed by Experience or Project evidence!'}")

    print("\n[6] 6-SECOND RECRUITER X-RAY")
    for t in r.recruiter_xray_takeaways:
        print(f"  + {t}")
    print(f"  ! Biggest Red Flag: {r.recruiter_xray_red_flag}")

    print("\n[7] SHORTLIST DELTA (HIGHEST-ROI FIXES)")
    for d in r.shortlist_delta:
        print(f"  [{d.projected_gain}] {d.action}  ({d.evidence})")
    print()


async def async_main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(description="Complete AI Shortlisting Resume Scanner")
    parser.add_argument("pdfs", nargs="+", help="Path(s) to PDF resume file(s)")
    parser.add_argument(
        "--archetype",
        default="general_swe",
        choices=["general_swe", "early_stage_startup", "big_tech", "systems_infra"],
        help="Target role archetype",
    )
    parser.add_argument("--jd", default=None, help="Optional Job Description text for Target Role Fit scoring")
    parser.add_argument("--jd-file", default=None, help="Optional path to a text file containing the Job Description")
    parser.add_argument("--json", action="store_true", help="Output full JSON report instead of formatted text")
    args = parser.parse_args()

    jd_text = args.jd
    if args.jd_file and Path(args.jd_file).exists():
        jd_text = Path(args.jd_file).read_text(encoding="utf-8", errors="ignore")

    json_out = []
    for raw_p in args.pdfs:
        path = Path(raw_p)
        if not path.exists():
            print(f"[ERROR] File not found: {raw_p}", file=sys.stderr)
            continue
        payload, report = await scan_single_pdf(path, archetype=args.archetype, job_description=jd_text)
        if args.json:
            json_out.append({"file": str(path), "parsed_payload": payload.model_dump(), "report": report.model_dump()})
        else:
            print_human_report(path, payload, report)

    if args.json:
        print(json.dumps(json_out, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(async_main()))
