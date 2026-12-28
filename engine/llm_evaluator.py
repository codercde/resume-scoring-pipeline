from __future__ import annotations

import json
import os
from typing import Optional

from pydantic import BaseModel, Field

from .models import (
    BulletRewriteItem,
    GrillWarningItem,
    ParsedResumePayload,
    RepoAuditResult,
    ShortlistDeltaItem,
)


class ProjectComplexityLLM(BaseModel):
    project_name: str
    complexity_tier: int = Field(ge=1, le=4)
    complexity_score_50: float = Field(ge=0, le=50)


class LLMEvaluationOutput(BaseModel):
    project_complexities: list[ProjectComplexityLLM] = Field(default_factory=list)
    recruiter_xray_takeaways: list[str] = Field(default_factory=list)
    recruiter_xray_red_flag: str
    evidence_quotes: list[str] = Field(default_factory=list)
    shortlist_delta: list[ShortlistDeltaItem] = Field(default_factory=list)
    interview_grill_warnings: list[GrillWarningItem] = Field(default_factory=list)
    bullet_rewrites: list[BulletRewriteItem] = Field(default_factory=list)


def _deterministic_feedback(
    payload: ParsedResumePayload,
    project_audits: list[RepoAuditResult],
    orphan_skills: list[str],
) -> LLMEvaluationOutput:
    takeaways = []
    if payload.experiences:
        takeaways.append(f"Work experience: {payload.experiences[0].role} at {payload.experiences[0].company}.")
    if project_audits:
        best = max(project_audits, key=lambda a: a.total_project_score_100)
        takeaways.append(f"Top project: {best.project_name} ({best.status}, {len(best.verified_stack)} verified stack items).")
    if payload.oss_pr_urls:
        takeaways.append(f"Open-source proof: {len(payload.oss_pr_urls)} PR/MR link(s) submitted for verification.")
    if not takeaways:
        takeaways.append("Resume parsed in deterministic mode; add GEMINI_API_KEY for deep semantic X-ray.")

    red_flag = "None detected in deterministic pass."
    for a in project_audits:
        if "likely_clone_or_copy_paste" in a.flags:
            red_flag = f"Project '{a.project_name}' triggered clone/copy-paste signals."
            break
        if "private_or_404_link" in a.flags:
            red_flag = f"GitHub link for '{a.project_name}' returned 404/private — swap for a live demo URL."
            break
        if "stack_mismatch" in a.flags:
            red_flag = f"Project '{a.project_name}' is missing claimed stack in repo manifests: {', '.join(a.missing_claimed_stack)}."
            break
    if red_flag.startswith("None") and len(orphan_skills) >= 4:
        red_flag = f"{len(orphan_skills)} orphan skills listed without bullet evidence ({', '.join(orphan_skills[:5])})."

    deltas = []
    if orphan_skills:
        deltas.append(
            ShortlistDeltaItem(
                projected_gain="+4 pts",
                action=f"Remove or evidence {len(orphan_skills)} orphan skills ({', '.join(orphan_skills[:5])}).",
                evidence="Listed in Skills section but never referenced in Experience or Projects.",
            )
        )
    for a in project_audits:
        if a.missing_claimed_stack:
            deltas.append(
                ShortlistDeltaItem(
                    projected_gain="+5 pts",
                    action=f"Align claimed stack for {a.project_name}: {', '.join(a.missing_claimed_stack)} not found in repo manifests.",
                    evidence=f"Verified stack in repo: {', '.join(a.verified_stack) or 'none detected'}.",
                )
            )
        if not a.hygiene.has_tests and a.status == "scored":
            deltas.append(
                ShortlistDeltaItem(
                    projected_gain="+3 pts",
                    action=f"Add automated tests to {a.project_name} to lift Engineering Hygiene.",
                    evidence="No test directory or test config found at repository root.",
                )
            )
    if not deltas:
        deltas.append(
            ShortlistDeltaItem(
                projected_gain="+5 pts",
                action="Add concrete Constraint -> Mechanism -> Metric outcomes to your top 2 bullets.",
                evidence="Deterministic pass rewards quantified latency, throughput, or user adoption.",
            )
        )

    quotes = [b for p in payload.projects for b in p.bullets[:1]][:3]
    rewrites = []
    if quotes:
        rewrites.append(
            BulletRewriteItem(
                before=quotes[0],
                after="Identify the bottleneck, specify the exact mechanism (e.g., Redis cache / DB index / worker queue), and state the measured before-vs-after impact.",
            )
        )

    grills = [
        GrillWarningItem(
            claim=quotes[0] if quotes else "Top technical project architecture",
            likely_question="Walk me through the hardest failure mode or scaling bottleneck in this system and why you chose this architecture over alternatives.",
        )
    ]

    return LLMEvaluationOutput(
        project_complexities=[],
        recruiter_xray_takeaways=takeaways[:3],
        recruiter_xray_red_flag=red_flag,
        evidence_quotes=quotes,
        shortlist_delta=deltas[:3],
        interview_grill_warnings=grills,
        bullet_rewrites=rewrites,
    )


async def run_llm_evaluation(
    payload: ParsedResumePayload,
    project_audits: list[RepoAuditResult],
    orphan_skills: list[str],
) -> tuple[str, LLMEvaluationOutput]:
    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    if not api_key:
        return "deterministic_only", _deterministic_feedback(payload, project_audits, orphan_skills)

    model_name = os.getenv("GEMINI_MODEL", "gemini-2.5-flash").strip()
    compact_context = {
        "archetype": payload.archetype,
        "job_description": (payload.job_description or "")[:1500],
        "experiences": [e.model_dump() for e in payload.experiences[:4]],
        "projects": [p.model_dump() for p in payload.projects[:3]],
        "repo_audits": [
            {
                "project_name": a.project_name,
                "status": a.status,
                "verified_stack": a.verified_stack,
                "missing_claimed_stack": a.missing_claimed_stack,
                "clone_classification": a.clone_classification,
                "flags": a.flags,
                "root_entries": a.root_entries[:12],
                "readme_excerpt": a.readme_excerpt[:500],
            }
            for a in project_audits
        ],
        "orphan_skills": orphan_skills[:12],
    }

    prompt = (
        "You are a staff engineer and hiring manager auditing a technical resume. "
        "Do NOT compute final resume totals (our backend computes all math deterministically). "
        "Rate each project's technical complexity tier (1=Production/Systems 40-50, 2=Solid Full-Stack 25-39, "
        "3=Basic CRUD/Wrapper 10-24, 4=Tutorial Clone/Boilerplate 0-9). "
        "Produce a crisp 6-second recruiter X-ray (top 3 takeaways + 1 biggest red flag), "
        "exact evidence quotes from the resume, top 3 Shortlist Delta edits with projected point gains, "
        "2-3 Interview Grill Warnings for high-risk claims, and 2 Before->After bullet rewrites "
        "using Constraint -> Mechanism -> Outcome.\n\n"
        f"INPUT JSON:\n{json.dumps(compact_context)}"
    )

    try:
        from google import genai

        client = genai.Client(api_key=api_key)
        response = client.models.generate_content(
            model=model_name,
            contents=prompt,
            config={
                "response_mime_type": "application/json",
                "response_json_schema": LLMEvaluationOutput.model_json_schema(),
                "temperature": 0.15,
            },
        )
        parsed = LLMEvaluationOutput.model_validate_json(response.text)
        return "hybrid_llm", parsed
    except Exception:
        return "deterministic_only", _deterministic_feedback(payload, project_audits, orphan_skills)
