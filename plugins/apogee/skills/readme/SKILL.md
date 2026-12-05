---
name: readme
description: "Write or rewrite a whole README: interviews the user, drafts it on proven patterns, then has it fact-checked against the code. Use when the user asks to write, generate, improve or rewrite the README as a document; not for adding or fixing a line in it, which is an ordinary edit."
user-invocable: true
---

# /apogee:readme — Gold-Standard README Generation

> **Purpose:** Generate a README that converts skimmers into users and satisfies deep readers — then validate it with an independent fact-and-quality check.

## Quick Start

```bash
/apogee:readme                    # Interview + generate + validate (new README)
/apogee:readme --rewrite          # Rewrite existing README with same patterns
/apogee:readme --validate         # Review-validate an existing README without rewriting
```

---

## The Patterns

These are non-negotiable. Every README this skill produces follows them.

### 1. Lead with the problem, not the framework

Bad: "An event-sourced orchestration layer for distributed job pipelines."
Good: "Your nightly jobs fail silently. This tells you which one and why."

The reader should understand what pain you solve in one sentence. No jargon, no framework names, no theory. The problem is the hook. Design rationale and the frameworks behind it belong in the body, not the lead.

### 2. Acknowledge prior art

If your approach resembles established practices (agile, SCRUM, spec-driven development, CI/CD), say so explicitly:

> "If you've done X, you already know the fix. What's new is Y."

This disarms experienced practitioners who would otherwise dismiss you as reinventing the wheel. Claim only what's genuinely novel.

### 3. Show, don't claim

Bad: "This is what makes X different. The system compounds."
Good: A terminal transcript showing the system working.

Assertions without evidence trigger hostility. Concrete examples > adjectives. If you can't show it in a code block, it's not ready for the README.

### 4. State your differentiator once

One clear explanation. One demonstration. That's the max. Repeating your core value proposition in every section crosses from reinforcement into marketing copy. Trust the reader to absorb it the first time.

### 5. Trust block near install

Before a user installs anything that runs code, hooks, or modifies config, they need to see:

| Concern | Answer it |
|---------|-----------|
| What does it touch? | Files created/modified, hooks registered |
| Does it exfiltrate? | Telemetry, network calls, data leaving the machine |
| Permission surface | Shell commands, config changes, git behavior modifications |
| Reversibility | How to disable instantly, how to uninstall completely |

This goes near the install command, not buried in an FAQ.

### 6. Collapse depth, don't delete it

Detailed workflow steps, architecture deep-dives, theory, and reference material belong in `<details>` blocks. Skimmers get the fast path. Deep readers click to expand. Never delete depth to achieve brevity — collapse it.

### 7. Strip guru tone

No "What N months taught me." No "I come from X, so I applied Y." No "This is what makes us different." Let the tool speak for itself. Humility disarms. Condescension repels.

### 8. Section order serves adoption

```
Problem → Install → See It Work → Getting Started Path → How It Works (collapsed) → Reference
```

Theory and architecture come AFTER the user has seen examples and knows how to start. Never put "why this is important" before "how to try it."

---

## Execution Steps

Given `/apogee:readme [--rewrite] [--validate]`:

### Step 1: Pre-flight

```bash
ls README.md 2>/dev/null
```

**Mode detection:**
- `--validate` + README exists → skip to Step 5 (review validation only)
- `--rewrite` + README exists → read existing, use as context for rewrite
- README exists, no flags → ask:
  - "Rewrite — regenerate with gold-standard patterns"
  - "Validate — review-check the existing README"
  - "Cancel"
- No README exists → proceed to Step 2 (generate from scratch)

### Step 2: Gather Context

Read available project files silently (no output to user):

```bash
ls README.md PRODUCT.md package.json pyproject.toml go.mod Cargo.toml Makefile 2>/dev/null
ls -d src/ lib/ cmd/ app/ 2>/dev/null
ls LICENSE CHANGELOG.md 2>/dev/null
```

Extract:
- **Project name** from manifest files
- **Language/runtime** from build files
- **Existing description** from README or PRODUCT.md
- **License** from LICENSE file
- **Install method** from manifest (npm, pip, brew, go install, cargo, etc.)

### Step 3: Interview

Use AskUserQuestion for each section. Pre-populate suggestions from Step 2 where possible. Keep questions short.

#### 3a: The Problem

Ask: "What problem does this solve? One sentence — what pain does your user have?"

Options (derived from existing README/PRODUCT.md if available):
- Suggested problem statement
- A punchier variant
- "Let me type my own"

#### 3b: The Fix

Ask: "How does it fix that problem? One sentence — what does your tool actually do?"

#### 3c: Who Is It For

Ask: "Who is this for? Name the runtime, framework, or role."

Example: "Python developers using FastAPI" or "Anyone running Claude Code or Cursor"

#### 3d: Install

Ask: "What's the install command? (We'll put this front and center)"

Options:
- Detected from manifest (e.g., `npm install <pkg>`, `pip install <pkg>`)
- "Let me type my own"

#### 3e: Quick Demo

Ask: "What's the simplest thing a user can do after installing to see it work? (A command, a code snippet, or a terminal session)"

#### 3f: Trust Concerns

Ask: "Does your tool do any of these? Check all that apply."
- Runs shell commands or hooks
- Modifies config files outside the project
- Makes network calls
- Creates files in the user's repo
- None of the above

#### 3g: Prior Art (optional)

Ask: "Are there similar tools? If so, how is yours different? (Be honest — readers who know the space will check)"

Options:
- "Yes, let me describe" → follow up
- "Not really / I'll skip this"

### Step 4: Generate README

Using the interview responses and the 8 patterns above, generate the README with this structure:

```markdown
<div align="center">

# {Project Name}

### {Problem statement — one line}

{Badges}

{Nav links}

</div>

---

> [!IMPORTANT]
> {Trust block — local-only, what it touches, how to disable, how to uninstall}
> (Skip if no trust concerns from 3f)

{Install command}

---

## The Problem

{2-3 sentences expanding the problem. Acknowledge prior art if applicable.
State what's genuinely new about your approach — once.}

---

## See It Work

{Terminal transcript or code example from 3e. Show, don't describe.}

---

## Install

{Full install details, alternative methods in <details> blocks.
"What it touches" table if trust concerns exist.}

---

## Getting Started

{Adoption path — Day 1, Week 1, etc. Or just "Run X, then Y."}

---

## How It Works

{One paragraph summary + diagram if applicable.}

<details>
<summary><b>Details</b> — {phases, architecture, etc.}</summary>

{Deep content here}

</details>

---

## {Reference sections as needed}

{Skills, API, CLI, etc. — collapsed where appropriate}

---

## FAQ

{Top 3 questions inline, link to full FAQ if it exists}

---

## Contributing

## License
```

**Generation rules:**
- Every `<details>` block must have a blank line after `<summary>` (enables markdown rendering)
- Use markdown inside details blocks, not inline HTML (`<code>`, `<a href>`, `<br>`)
- Trailing blank line before `</details>`
- No emoji unless the user's existing content uses them

Write the generated README to `README.md`.

### Step 5: Review Validation

A README is prose, not code, so `/apogee:review-work` (built for code branches) is the wrong tool.
Spawn **one** read-only agent (`subagent_type: "Explore"`), fresh, with the path to `README.md` and
this brief, and nothing about what you intended:

```
Review README.md on two axes. Read-only.
A. FACTS: verify every concrete claim (install steps, commands, flags, file paths, what a tool
   touches, default behaviour, example output) against the repository's code and docs. Report
   only claims that are false, misleading or unverifiable, with the file:line that shows it.
B. QUALITY: flag real instances, quoting the sentence, of: flywheel echo (core value stated 3+
   times), framework-first lead, guru tone, jargon before its definition, trust info below the
   fold, no visible uninstall, the install command in 3+ places, theory before examples, claims
   without evidence, broken <details> formatting, broken relative links or anchors.
Each finding: [high|medium|low] <section>: <quote> — what is wrong — evidence — suggested fix.
```

Judge the findings as `review-work` does, and reject what misread intent with one line each. A
valid FACTS finding is fixed at once: a false claim never ships. Valid QUALITY findings go to the
user through `AskUserQuestion`: fix them all, pick which, or ship as is. If the agent cannot run,
fall back to `/apogee:second-opinion` (the `agy` CLI) with the same brief.

### Step 6: Apply Fixes

Apply the fixes chosen, then re-read the changed sections against The Patterns.

### Step 7: Report

```
## README Complete

**File:** README.md
**Sections:** {count}
**Patterns applied:** {list which of the 8 patterns were relevant}
**Review verdict:** {PASS/WARN/FAIL}

{If WARN/FAIL: list the top findings and whether they were fixed}
```

---

## See Also

- `/apogee:public-docs` — professional human-facing project documentation (different scope — guides/API docs, not the README)
- `/apogee:second-opinion` — independent `agy` review, fallback for Step 5
