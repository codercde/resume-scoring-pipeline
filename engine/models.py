from __future__ import annotations

from typing import Literal, Optional
from pydantic import BaseModel, Field, field_validator


Archetype = Literal["general_swe", "early_stage_startup", "big_tech", "systems_infra"]


class ProjectInput(BaseModel):
    name: str
    bullets: list[str] = Field(default_factory=list)
    claimed_stack: list[str] = Field(default_factory=list)
    github_url: Optional[str] = None
    live_url: Optional[str] = None


class ExperienceInput(BaseModel):
    role: str
    company: str
    duration: Optional[str] = None
    bullets: list[str] = Field(default_factory=list)
    is_internship: bool = True


class ParsedResumePayload(BaseModel):
    candidate_name: Optional[str] = None
    candidate_email: Optional[str] = None
    github_username: Optional[str] = None
    raw_text: str
    all_links: list[str] = Field(default_factory=list)
    skills: list[str] = Field(default_factory=list)
    experiences: list[ExperienceInput] = Field(default_factory=list)
    projects: list[ProjectInput] = Field(default_factory=list)
    oss_pr_urls: list[str] = Field(default_factory=list)
    coding_profiles: dict[str, str] = Field(default_factory=dict)  # e.g. {"codeforces": "handle", "leetcode": "handle"}
    hackathons: list[str] = Field(default_factory=list)
    certificates: list[str] = Field(default_factory=list)
    page_count: int = 1
    archetype: Archetype = "general_swe"
    job_description: Optional[str] = None

    @field_validator("hackathons", mode="before")
    @classmethod
    def _normalize_hackathons(cls, v):
        if not isinstance(v, list):
            return v
        out = []
        for item in v:
            if isinstance(item, dict):
                name = item.get("name") or item.get("title") or ""
                rank = item.get("rank") or item.get("position") or item.get("award") or ""
                out.append(f"{name} ({rank})".strip() if rank else str(name))
            else:
                out.append(str(item))
        return out


class HygieneSignals(BaseModel):
    has_tests: bool = False
    has_ci: bool = False
    has_docker_or_makefile: bool = False
    readme_chars: int = 0
    live_url_status: Literal["ok", "cold_start", "broken", "missing"] = "missing"
    has_release_or_pkg: bool = False


class RepoAuditResult(BaseModel):
    project_name: str
    github_url: Optional[str] = None
    live_url: Optional[str] = None
    status: Literal["scored", "private_or_404", "unlinked_neutral", "rate_limited"] = "unlinked_neutral"
    is_fork: bool = False
    is_empty: bool = False
    contributor_count: int = 1
    author_commits: int = 0
    author_commit_share: float = 0.0
    active_days: int = 0
    is_multi_module: bool = False
    code_kb: int = 0
    claimed_stack: list[str] = Field(default_factory=list)
    verified_stack: list[str] = Field(default_factory=list)
    missing_claimed_stack: list[str] = Field(default_factory=list)
    hygiene: HygieneSignals = Field(default_factory=HygieneSignals)
    clone_classification: Literal["original", "template_customized", "likely_clone", "unverified"] = "unverified"
    proof_score_50: float = 0.0
    complexity_tier: int = 2
    complexity_score_50: float = 25.0
    total_project_score_100: float = 0.0
    flags: list[str] = Field(default_factory=list)
    readme_excerpt: str = ""
    root_entries: list[str] = Field(default_factory=list)


class PRVerificationResult(BaseModel):
    url: str
    platform: Literal["github", "gitlab"]
    merged: bool = False
    is_upstream: bool = False
    author_matched: bool = False
    is_docs_only: bool = False
    changed_files: int = 0
    additions: int = 0
    deletions: int = 0
    status: str = "unverified"


class CPProfileResult(BaseModel):
    platform: str
    handle: str
    verified: bool = False
    rating: Optional[int] = None
    max_rating: Optional[int] = None
    contests: int = 0
    rank_label: Optional[str] = None


class ShortlistDeltaItem(BaseModel):
    projected_gain: str
    action: str
    evidence: str


class GrillWarningItem(BaseModel):
    claim: str
    likely_question: str


class BulletRewriteItem(BaseModel):
    before: str
    after: str


class ScoreBreakdown(BaseModel):
    technical_complexity_30: float
    claim_verifiability_25: float
    ownership_scope_25: float
    signal_to_noise_20: float
    experience_synergy_bonus: float
    spike_base_15: float
    spike_synergy_bonus: float
    cert_bonus: float
    github_credibility_modifier: float
    total_bonus_capped_15: float
    deductions: float


class ScoreReport(BaseModel):
    mode: Literal["hybrid_llm", "deterministic_only"]
    archetype: str
    engineering_signal_score: float
    target_fit_score: float
    score_band: str
    breakdown: ScoreBreakdown
    project_audits: list[RepoAuditResult]
    pr_verifications: list[PRVerificationResult]
    cp_profiles: list[CPProfileResult]
    orphan_skills: list[str]
    recruiter_xray_takeaways: list[str]
    recruiter_xray_red_flag: str
    evidence_quotes: list[str]
    shortlist_delta: list[ShortlistDeltaItem]
    interview_grill_warnings: list[GrillWarningItem]
    bullet_rewrites: list[BulletRewriteItem]
