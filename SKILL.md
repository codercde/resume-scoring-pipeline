---
name: resume-shortlisting-verify
description: >-
  Complete AI Resume Shortlisting Scanner: end-to-end PDF resume parsing (skills,
  experiences, projects, embedded hyperlink annotations, open-source PRs, hackathons,
  certificates, CP handles), live GitHub repo/commit/manifest/hygiene verification,
  live LeetCode/Codeforces rating verification, 2-axis deterministic shortlisting
  scores (Engineering Signal + Target Role Fit), orphan-skill detection, and Recruiter
  X-Ray / Shortlist Delta feedback. Activate whenever the user asks to scan, audit,
  score, shortlist, review, or verify one or more PDF resumes.
---

# Complete AI Resume Shortlisting Scanner

Self-contained resume shortlisting & forensic audit engine. No external server is needed — the entire parser, GitHub GraphQL/REST auditor, LeetCode/Codeforces verifier, and 9-pillar deterministic scoring engine live inside `./engine/` and run directly via `./scripts/scan_resume.py`.

## 1. Run Complete Scan

Execute `scan_resume.py` on one or more PDF resumes:

```powershell
python "c:\Users\Lenovo\Downloads\cf\.agents\skills\resume-shortlisting-verify\scripts\scan_resume.py" "C:\path\to\resume.pdf"
```

### Optional Flags
- `--archetype <general_swe|early_stage_startup|big_tech|systems_infra>` — tunes Target Role Fit weights (default: `general_swe`).
- `--jd "<job description text>"` or `--jd-file "C:\path\to\jd.txt"` — scores Target Role Fit directly against a specific Job Description.
- `--json` — emits the full structured `ParsedResumePayload` + `ScoreReport` JSON.

### Environment Tokens (Optional, in `.agents/skills/resume-shortlisting-verify/.env`)
- `GITHUB_TOKEN=<read_only_pat>` — raises GitHub API quota from `60/hr` to `5,000/hr` and enables batched GraphQL commit/blame/manifest audits.
- `GEMINI_API_KEY=<key>` — enables `hybrid_llm` complexity tier overrides alongside deterministic math.

## 2. What the Scanner Performs Automatically

1. **Coordinate-Aware PDF Section & Hyperlink Parsing (`engine/pdf_parser.py`)**
   - Extracts raw text, page count, plain-text URLs, and clickable PDF `/URI` annotations mapped by page & Y-coordinate to their exact project block.
   - Splits the resume into `Skills`, `Experience`, `Projects`, `Open Source`, `Achievements`, `Certifications`, and `Education`.
   - Extracts per-project `claimed_stack` and bullets (joining wrapped multi-line bullets), experience roles/companies/durations/bullets, OSS PR URLs, CP handles (`leetcode`, `codeforces`), hackathons, and certificates.
2. **Live External Verification (`engine/github_verifier.py`, `engine/cp_verifier.py`)**
   - **GitHub Repos:** Repo status (`200 OK` vs `404`/private), fork check, author commit count & commit share, active coding days, code size (KB), multi-module layout, manifest + README stack verification, tests/CI/Docker hygiene, live demo URL status, and tutorial/clone classification.
   - **Open-Source Work:** Verifies `/pull/` & `/-/merge_requests/` URLs, external-org repos (`owner != github_username`), and open-source contribution bullets.
   - **Competitive Programming:** Queries live Codeforces API and LeetCode GraphQL for contest ratings, max ratings, contest counts, and badges, plus text-based GATE percentiles and DSA solved counts.
3. **Deterministic 2-Axis Scoring (`engine/scoring_engine.py`)**
   - **Engineering Signal Score (`/100` + Score Band):**
     - Technical Complexity & Depth (`/30` — top-heavy 50/35/15 project weighting, or derived up to `24/30` from Ownership Scope for experience-only engineers)
     - Claim Verifiability & Anti-Fluff (`/25` — mechanism + metric density minus vague verbs & orphan-skill penalty)
     - Ownership & Execution Scope (`/25` — Max-Track across Work/Internships, Open Source, and Shipped Product + up to `+5` synergy)
     - Signal-to-Noise & Scannability (`/20`)
     - Global Bonus Pool (capped at `+15` across CP/Hackathon spikes, 3-tier certificates, experience synergy, and GitHub credibility modifiers)
   - **Target Role Fit Score (`/100`):** Archetype-weighted + JD keyword/stack alignment.

## 3. How to Present Results to the User

After running `scan_resume.py`:
1. Present the **Scores & 9-Pillar Breakdown** (`Engineering Signal`, `Target Role Fit`, `Orphan Skills`, and `Live GitHub / CP Audit` facts).
2. Add your own **Staff-Engineer Recruiter X-Ray** grounded strictly in the parsed bullets and verified GitHub facts:
   - **Top 3 Engineering Signals** & **Biggest Red Flag** (e.g., 404 repo links, forked/unmodified repos, missing tests, or unbacked orphan skills).
   - **Top 3 Shortlist Delta Fixes** (`+X pts` concrete actions to raise shortlisting odds).
   - **2 Interview Grill Questions** & **Before → After Bullet Rewrites** (`Constraint → Mechanism → Quantified Metric`).
