# CodinzHub Forensic Resume Shortlisting Engine

**CodinzHub Forensic Resume Shortlisting Engine** goes beyond keyword matching. It parses raw PDF resumes (including hidden `/URI` hyperlink annotations), verifies project claims live against **GitHub** (commits, authorship share, manifests, hygiene, and clone detection), **open-source PRs & external-org contributions**, **hackathons**, **LeetCode**, and **Codeforces**, and computes deterministic two-axis scores (**Engineering Signal** + **Target Role Fit**) with zero external backend required.

---

## Quick Start

### 1. Scan a Resume
```powershell
python scripts/scan_resume.py "C:\path\to\resume.pdf"
```

### 2. Useful Options
| Command | What it does |
| :--- | :--- |
| `python scripts/scan_resume.py r1.pdf r2.pdf` | Scan multiple PDFs in one batch |
| `--archetype big_tech` | Tune Target Role Fit (`general_swe`, `early_stage_startup`, `big_tech`, `systems_infra`) |
| `--jd "Backend Go, Postgres, Redis..."` | Score against a specific Job Description |
| `--jd-file jd.txt` | Load Job Description from a text file |
| `--json` | Output full structured JSON (`ParsedResumePayload` + `ScoreReport`) |

### 3. Optional `.env` Setup (Recommended)
The scanner works out-of-the-box without API keys, but GitHub limits unauthenticated requests to **60/hour**. Adding a free read-only GitHub PAT raises this to **5,000/hour**:

```env
GITHUB_TOKEN=github_pat_...
GEMINI_API_KEY=your_optional_gemini_key
```

*(Create a Fine-Grained GitHub PAT with **Public Repositories (read-only)** and no write permissions.)*

---

## How It Works (4-Stage Pipeline)

```mermaid
flowchart LR
    A["PDF Resume<br/>(Text + /URI Links)"] --> B["1. Coordinate PDF Parser<br/>(Sections, Stack, Handles)"]
    B --> C["2. Live Verifiers"]
    C --> C1["GitHub GraphQL/REST<br/>(Commits, Manifests, Clones)"]
    C --> C2["OSS PRs & External Orgs<br/>(Merged PRs, Org Repos)"]
    C --> C3["LeetCode & Codeforces<br/>(Ratings, Contests, Badges)"]
    C1 & C2 & C3 --> D["3. Deterministic Scoring<br/>(Signal + Role Fit - Penalties)"]
    D --> E["4. Recruiter X-Ray<br/>(& Shortlist Delta Fixes)"]
```

1. **Coordinate-Aware PDF Parsing (`engine/pdf_parser.py`)**
   - Extracts text, page count, and clickable `/URI` link annotations mapped by page & Y-coordinate to each project block.
   - Splits content into `Skills`, `Experience`, `Projects`, `Open Source`, `Achievements`, `Certifications`, and `Education`.
   - Filters out coursework/soft-skill noise (`DSA`, `DBMS`, `OS`) so they aren't flagged as orphan skills.
2. **Live External Verification (`github_verifier.py` & `cp_verifier.py`)**
   - **GitHub:** Checks repo status (`200` vs `404`), fork status, author commit count & share, active days, code size, monorepo manifests (`package.json`, `requirements.txt`, `go.mod`, `Cargo.toml`, `Dockerfile`), tests/CI hygiene, live demo URLs, and common tutorial/clone patterns.
   - **Open Source:** Verifies `/pull/` & `/-/merge_requests/` links, external-org repos (`owner != github_username`), and open-source contribution bullets.
   - **Competitive Programming:** Queries live **LeetCode** & **Codeforces** APIs for ratings, contests, and badges, plus GATE percentiles and solved counts.
3. **Deterministic 2-Axis Scoring (`engine/scoring_engine.py`)**
   - Computes **Engineering Signal (`0–100`)** and **Target Role Fit (`0–100`)** with transparent pillar breakdowns and strict red-flag penalties.
4. **Recruiter X-Ray & Shortlist Delta (`engine/llm_evaluator.py`)**
   - Outputs top 3 engineering takeaways, the single biggest red flag, orphan skills, and highest-ROI resume fixes (`+3` to `+5 pts`).

---

## Scoring Breakdown

```mermaid
flowchart TD
    P1["Technical Complexity & Depth<br/>(0 - 30 pts)"] --> BASE["Base Score (0 - 100)"]
    P2["Claim Verifiability & Anti-Fluff<br/>(0 - 25 pts)"] --> BASE
    P3["Ownership & Execution Scope<br/>(0 - 25 pts)"] --> BASE
    P4["Signal-to-Noise & Scannability<br/>(0 - 20 pts)"] --> BASE
    BON["Global Bonus Pool<br/>(Capped at +7 pts)"] --> SIG["Engineering Signal (0 - 100)"]
    PEN["Red-Flag Penalties<br/>(-1.5 to -16+ pts)"] --> SIG
    BASE --> SIG
    SIG --> FIT["Target Role Fit (0 - 100)<br/>(80% Signal + 20% Role / 55% + 45% JD)"]
```

### Axis 1: Engineering Signal (`0–100`)

| Category | Max | What It Checks |
| :--- | :---: | :--- |
| **Projects & Tech Depth** | `30` | Top 3 projects (`50/35/15` weight), modern tech stack bonus, and live GitHub proof *(experience-only resumes scale up to `24/30`)* |
| **Impact & Anti-Fluff** | `25` | Real engineering mechanisms + quantified metrics (`%`, `ms`, `users`), minus vague verbs and unbacked skills |
| **Ownership & Open Source** | `25` | Strongest track across **Work/Internships**, **Open Source** (PRs & external-org repos), and **Live Shipped Products** |
| **Resume Clarity** | `20` | Clean 1-page structure, clickable verification links, and minimal skill/certificate padding |
| **Bonus Spikes** | `+7` | Extra credit for LeetCode/Codeforces ratings, GATE percentiles, hackathon wins, and pro certifications |

<details>
<summary><strong>Click to expand: Full Engineering Signal Scoring Formula</strong></summary>

1. **Projects & Tech Depth (`0–30 pts`):**
   - Each project is scored out of `100` (`50` Proof + `50` Complexity).
   - **Proof (`0–50`):** Authorship commit share (`0–15`), claimed-vs-manifest stack match (`0–12`), commit & active-day iteration (`0–10`), and hygiene (`0–13`: tests, CI, Docker, README, live URL).
   - **Complexity (`0–50`):** Tier 1 (`40–50`), Tier 2 (`26–39`), Tier 3 (`18`), Tier 4 (`8`), plus up to `+5.0` for verified modern stacks (`Next.js`, `FastAPI`, `Go`, `Rust`, `PostgreSQL`, `Redis`, `Docker`, `K8s`, `RAG/LLM`, `gRPC`).
   - **Aggregation:** Top 3 projects weighted `50% / 35% / 15%` (`60% / 40%` for 2 projects). Experienced engineers with `0` personal projects scale up to `24 / 30` from Ownership Scope.
2. **Impact & Anti-Fluff (`0–25 pts`):**
   - `7.0` base + up to `18.0` for mechanism + metric density across Experience and Project bullets.
   - Deducts `-1.0` per vague passive verb (up to `-5.0`) and `-0.5` per orphan skill beyond 3 (up to `-4.0`).
3. **Ownership & Open Source (`0–25 pts`):**
   - **Max-Track** picks the highest score among:
     - **Work / Internships (`0–25`):** `6.0` base per role + `1.4 × mechanisms` + `1.5 × metrics` (capped at `12.5` per role).
     - **Open Source (`0–25`):** Merged upstream PRs (`+9`), external-org non-fork repos (`+12`), and OSS bullets (`+4` each, up to `+12`).
     - **Shipped Products (`0–25`):** `+12` per live deployed product scoring `>= 70/100`.
4. **Resume Clarity (`0–20 pts`):**
   - Starts at `20.0`; deducts for `> 1` page with `< 3` experiences (`-4`), word count `> 850` (`-3`) or `< 180` (`-4`), `>= 3` Tier-3 MOOCs (`-2.5`), `>= 3` orphan skills (`-2.0`), or zero links (`-2.0`).
5. **Bonus Spikes (Capped at `+7.0 pts`):**
   - Combines Experience Synergy (`+3` to `+5`), CP/GATE/Hackathon Spikes, 3-Tier Certificates (`+1.5` to `+4`), and GitHub Credibility (`+1` to `+5`).

</details>

### Red-Flag Penalties (Deductions)

| Issue Detected | Penalty |
| :--- | :---: |
| `authorship_mismatch`, `likely_clone_or_copy_paste`, or `empty_repo` | `-6.0` |
| Unmodified fork (`is_fork` with `0` author commits) | `-4.0` |
| Dead / `404` GitHub repo link | `-3.0` per link (up to `-6.0`) |
| Single-commit dump (`author_commits <= 1` on solo repo) | `-3.0` |
| Claimed stack missing from repo manifests (`stack_mismatch`) | `-3.0` |
| Heavy skill-stuffing (`>= 8` orphan skills) | `-3.0` |
| Unverified LeetCode / Codeforces handle | `-2.0` |
| Zero-bullet Experience entry | `-2.0` |
| Buzzword overload (`>= 3` vague verbs & `0` metrics) | `-2.0` |
| Broken live demo URL (`broken_live_url`) | `-1.5` |
| Unlinked project with no public GitHub & no live demo URL | Proof capped at `28 / 50` |

### 3-Tier Certificate Filter

| Tier | Examples | Score Impact |
| :--- | :--- | :---: |
| **Tier 1 (Pro)** | AWS Solutions Architect / Developer / SysOps / DevOps, CKA/CKAD/CKS, OSCP, GCP Professional, Azure Architect, Terraform Associate | `+3.0` each (max `+4.0`) |
| **Tier 2 (Foundational)** | AWS Cloud Practitioner, AZ-900, AI-900, DP-900, GCP Digital Leader | `+1.5` each |
| **Tier 3 (MOOC / Noise)** | Udemy, Coursera, Bootcamps, Workshops, Participation certificates | `0` pts (`-2.5` Signal-to-Noise if `>= 3`) |

### Axis 2: Target Role Fit (`0–100`)
- **Archetype Mode:** `80%` Engineering Signal + `20%` role keyword alignment (`general_swe`, `early_stage_startup`, `big_tech`, `systems_infra`).
- **Job Description Mode (`--jd`):** `55%` Engineering Signal + `45%` JD term coverage.

---

## Project Structure

```text
├── SKILL.md                  # Agent skill manifest
├── README.md                 # Documentation (this file)
├── .gitignore                # Keeps .env & __pycache__ private
├── roles/archetypes.json     # Role archetype keywords & weights
├── engine/
│   ├── models.py             # Pydantic schemas
│   ├── pdf_parser.py         # Coordinate-aware PDF & /URI parser
│   ├── github_verifier.py    # GitHub GraphQL/REST repo & PR auditor
│   ├── cp_verifier.py        # Live LeetCode & Codeforces verifier
│   ├── scoring_engine.py     # 9-pillar deterministic scoring & penalties
│   └── llm_evaluator.py      # Recruiter X-Ray & Shortlist Delta
└── scripts/
    └── scan_resume.py        # Standalone CLI entry point
```
