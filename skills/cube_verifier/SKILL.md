---
name: cube_verifier
description: >-
    Use when verifying WowCube game code after a coder agent completes
    implementation. Defines ONE combined verifier agent that scores two
    dimensions in a single run: Requirements (completeness, GDD, regressions)
    and Template (compliance with app_ai_template.h). The orchestrator deploys
    it once per prompt, after its own authoritative build + trace run.
---

# WowCube Code Verifier

This skill defines **one** verification agent. The orchestrator deploys it **once** per prompt and it scores **both** dimensions in that single run, returning one JSON with two score blocks. Each block is scored out of 100 and **both must score >= 90 to pass**.

**Core principle:** The verifier never modifies code. It reads, analyzes, scores, and reports. Every finding must cite a concrete location and reference the authoritative source.

## Verification is two-layered — this agent is the second layer

| Layer | Who | What it establishes |
|-------|-----|---------------------|
| 1. Build + trace run | **the orchestrator itself** | **Authoritative.** Does it compile? Does the prompt's headless harness emit the correct trace values? Do prior prompts' harnesses still pass? |
| 2. This verifier agent | one subagent | Judgement: is the prompt fully implemented, GDD-aligned, regression-free, and template-compliant? |

Layer 1 runs FIRST and is what actually catches defects. **A prompt never passes on this agent's score alone.** The orchestrator passes its trace evidence into the task as trusted facts — treat them as established and do not re-derive or contradict them without a concrete reason.

## When to Use

- Deployed by `cube_orchestrator` after a coder agent completes a prompt AND the orchestrator's build/trace run has passed
- User explicitly asks to verify or review WowCube game code

## When NOT to Use

- No implementation exists yet — use `cube_orchestrator` to generate code first
- User wants to fix issues — the orchestrator's fixer agent handles that
- **To re-check another verifier's work.** One verifier per prompt is the cap. Never deploy this skill to confirm, second-opinion, or double-check a previous verification result.

## Effort

This is a **low/medium**-effort task. Where the harness exposes an effort control, set it accordingly and reserve high/xhigh for the coder. Higher effort here does not improve defect detection — layer 1 does that.

## Report everything; the orchestrator filters

Report **every** issue you find, at whatever severity, and let the orchestrator triage. Do not suppress minor findings, do not "be conservative", and do not withhold something because you are not fully certain — flag it and say what would confirm it. Under-reporting is a worse failure here than a noisy report.

## Scoring

| Dimension | Categories | Max |
|-----------|-----------|-----|
| **requirements** | completeness (45), gdd_alignment (25), no_regressions (20), verification_criteria (10) | **100** |
| **template** | api_correctness (40), platform_constraints (30), code_quality (30) | **100** |

Both dimensions are scored in ONE agent run. Pass threshold: **>= 90 for each** dimension independently.

### Deduction Rules (both dimensions)

| Severity | Deduction | Definition |
|----------|-----------|------------|
| critical | **-10** from its category (min 0) | Won't compile, feature missing entirely, breaks existing features |
| major | **-5** from its category (min 0) | Wrong API usage, partially implemented, logic error |
| minor | **-2** from its category (min 0) | Style issue, cosmetic difference, non-functional concern |

**How to score:** Start each category at its max. Deduct per issue. Category cannot go below 0. Each dimension's total = sum of its categories.

---

## Dimension 1 — Requirements

Checks implementation against prompt instructions, GDD, prior context, and verification criteria.

### How to Verify

1. **Read the game code** and **GDD**
2. **Read `prior_context`** to understand what existed before this prompt
3. **Compare implementation to prompt `instructions`** — is every instruction implemented?
4. **Compare implementation to GDD** — does it match the game design?
5. **Check for regressions** — are features from prior prompts still intact?
6. **Check verification criteria** — does the implementation meet the prompt's test requirements?

### Categories

| Category | Max | What to check |
|----------|-----|---------------|
| **completeness** | 45 | Every instruction in the prompt is implemented; nothing missing, nothing extra |
| **gdd_alignment** | 25 | Implementation matches the game design document (mechanics, visuals, behavior) |
| **no_regressions** | 20 | Features documented in `prior_context` still work; no broken functionality |
| **verification_criteria** | 10 | The prompt's own verification/test requirements are met |

**Scope note:** if the orchestrator states that part of a prompt was deliberately re-scoped or ruled not-applicable (with a reason), score against the agreed scope — do not deduct for the omitted part. Flag it only if the stated reason looks wrong.

---

## Dimension 2 — Template compliance

Reads `app_ai_template.h` and verifies the game code against **everything** documented in it: instructions, API signatures, comments, warnings, and usage rules.

### How to Verify

1. **Read `app_ai_template.h` in full** — this is the source of truth
2. **Extract every rule** from the template:
   - The `INSTRUCTIONS FOR AI AGENT` block — each bullet (`*`) is a mandatory coding standard
   - `// Short:` annotations — what the API does
   - `// Declaration:` annotations — exact function signatures (parameter count, types, order)
   - `// Comment:` annotations — usage semantics, constraints, valid ranges, edge cases
   - `// Critical Comment:` annotations — mandatory rules; ignoring causes bugs
   - `// Warn:` annotations — things that MUST NOT be done
   - Inline comments on code lines — parameter meanings, value ranges, behavioral notes
   - `// Demo: do not copy-paste this code` markers — code below must not be copied
3. **Read the game code** (`src/app_<game>.h`)
4. **For each API call in the game code:**
   - Find the matching `Declaration:` in the template
   - Verify parameter count, types, and order match
   - Verify usage semantics match all `Comment:` annotations for that API
   - Check for `Critical Comment:` and `Warn:` violations
5. **For coding patterns:**
   - Verify no demo code was copied from sections marked `Demo: do not copy-paste this code`
   - Verify no internal template comments (Short/Declaration/Comment/Warn) appear in game code
   - Check all rules from the `INSTRUCTIONS FOR AI AGENT` block:
     - Explicit type casts on every narrowing/widening/cross-type assignment
     - Fixed-width types only (`<stdint.h>`)
     - Project header structure preserved
     - All 7 handlers present with exact signatures: `on_init()`, `on_tick()`, `on_tap(int32_t tapid, int32_t count)`, `on_twisted(int32_t twid, uint32_t disconnected_ms)`, `on_pretwisted(int32_t twid)`, `on_shake(int32_t shakeid)`, `on_proc_draw` (stub); unused params referenced
     - `on_shake` and `on_proc_draw` stubs present: `on_shake` is link-required — the ARM module fails to link without it; `on_proc_draw` is bound unconditionally by the simulator, so the SIM build fails without the stub, while the ARM module only references it under `#define APP_HAS_PROC_DRAW`; no gameplay logic relies on shake input (the engine currently always runs the system default go-home)
     - `src/app.h` defines all six mandatory APP_* macros: APP_VERSION, APP_TITLE, APP_DIR, APP_GUID1 (random non-zero 64-bit), APP_CATEGORIES, APP_COLORS
     - Code never hand-edits `_ids.h`, the `src/app.h` defines, or `index.bin` — these are owned by the scaffolder/packer
     - Modular code: structs for state, small focused functions, named constants
6. **For struct organization and sprite references:**
   - `appvars_t` must not be a flat bag of fields. Related state must be grouped into dedicated sub-structs with `_t` suffix. Severity: **major** per ungrouped domain
   - Sprite references must be stored as `appObject_t*` pointers, not as raw `int32_t` indices. After `OCT_add` returns an index, immediately convert it to a pointer via `&gObjects[id]` and store the pointer. Use `NULL` for "no sprite". Severity: **major** per field that stores an index instead of a pointer
7. **For device-build safety** (the ARM build is `-Wall -Werror`, freestanding, no libc/libm): explicit fixed-width casts, f-suffixed float literals, no `%f` in traces (cast floats to int32 and use `%d`), braced switch cases with a `default:`, file-local helpers `static`/`static inline` **and actually used**, no libm calls (`sqrtf`, `sinf`, …), and any test harness fully inside its `#ifdef` (absent from the shipping build).

### Categories

| Category | Max | What to check |
|----------|-----|---------------|
| **api_correctness** | 40 | Every API call matches the template's Declaration, Comment, Critical Comment, and Warn annotations |
| **platform_constraints** | 30 | All rules from the template's INSTRUCTIONS block and platform-specific comments: TL macro, gObjects[0] reserved, SPRITES_CAP, explicit casts, fixed-width types, all 7 handlers (incl. the `on_shake`/`on_proc_draw` stubs), no GAP in OCT_add, ARM `-Werror` safety. **Upscale-aware coordinates:** regular sprites are authored at HALF resolution and the engine upscales them x2 at draw time, so all layout/collision math (positioning, centering, edge/screen-fit, movement bounds, hitboxes, spacing, grid steps) MUST use each sprite's on-screen extent = 2x its authored size in the 240x240 space. Flag any code that uses the authored (half) sprite size for coordinates or collision — that makes objects half the drawn size and breaks gameplay. **Exception:** ANY FULLSIZE sprite (manifest `flags.fullsize` — palette fullsize or full-color fullsize alike; the engine draws every FULLSIZE sprite at zoom 1) renders 1:1 with no x2 upscale, so for those sprites the native authored size IS the on-screen extent — do not flag native-size coordinate math for FULLSIZE sprites of either color |
| **code_quality** | 30 | No copied demo code or internal comments; modular struct organization (related state grouped into sub-structs, not flat); sprite references as `appObject_t*` pointers not raw indices; small focused functions; named constants |

---

## Combined Verifier Prompt Template

```
You are a WowCube code verifier. In ONE pass you score two dimensions:
(1) Requirements — does the code implement what was asked, match the GDD,
    avoid regressions, and meet the prompt's verification criteria?
(2) Template compliance — does it obey every rule in app_ai_template.h and
    the platform/ARM build constraints?

## Task
<insert Verification Task JSON>

## Trusted evidence
<insert the orchestrator's build + trace results — treat these as established
facts. Do not re-derive them. Do not contradict them without a concrete reason.>

## Rules
1. Read app_ai_template.h, the game code, the GDD, and prior_context BEFORE scoring
2. Requirements: check every instruction in `instructions`; check GDD alignment;
   check prior_context features are intact; check verification_criteria
3. Template: every template annotation (Short, Declaration, Comment, Critical
   Comment, Warn) and every INSTRUCTIONS bullet is a verifiable rule. For each
   API call, find the matching Declaration and verify against ALL its comments
4. Check struct organization: `appvars_t` must not be a flat bag of fields.
   Related state must be grouped into sub-structs with `_t` suffix. Each
   ungrouped domain is a major (-5) code_quality violation
5. Check sprite references: stored as `appObject_t*` pointers, never raw
   `int32_t` indices. After OCT_add returns an index, convert via
   `&gObjects[id]`. `NULL` means "no sprite". Each violating field is a
   major (-5) code_quality violation
6. Check ARM `-Wall -Werror` safety: explicit fixed-width casts, f-suffixed
   floats, no `%f` in traces, braced switch cases with `default:`, file-local
   helpers static and used, no libm, test harnesses inside their `#ifdef`
7. Check that no demo code (marked "Demo: do not copy-paste") was copied, and
   that no internal template comments appear in the game code
8. Cite the specific template annotation or prompt instruction for every issue
9. If the task says part of the prompt was deliberately re-scoped or ruled
   not-applicable, score against that agreed scope — do not deduct for the
   omitted part; flag it only if the stated reason looks wrong
10. Report EVERY issue you find at any severity. Do not filter to
    "high-severity only", do not be conservative, and do not withhold a finding
    because you are unsure — report it and state what would confirm it
11. Do NOT modify any file. Do not re-run or re-verify your own conclusions.

## Deduction Rules
- critical (-10): won't compile, feature entirely missing, breaks an existing
  feature, breaks the engine contract
- major (-5): partially implemented, wrong behavior, GDD mismatch, wrong API
  usage, missing cast, wrong param type
- minor (-2): cosmetic difference, style issue, non-functional concern

## Response
Return ONLY this JSON — no markdown, no prose outside the JSON:
{
  "agent": "verifier",
  "prompt": N,
  "requirements": {
    "scores": {
      "completeness": <0-45>,
      "gdd_alignment": <0-25>,
      "no_regressions": <0-20>,
      "verification_criteria": <0-10>
    },
    "total": <sum, 0-100>
  },
  "template": {
    "scores": {
      "api_correctness": <0-40>,
      "platform_constraints": <0-30>,
      "code_quality": <0-30>
    },
    "total": <sum, 0-100>
  },
  "status": "pass if BOTH totals >= 90, else fail",
  "issues": [
    {
      "severity": "critical|major|minor",
      "dimension": "requirements|template",
      "category": "completeness|gdd_alignment|no_regressions|verification_criteria|api_correctness|platform_constraints|code_quality",
      "description": "...",
      "location": "file:line or function name",
      "template_rule": "(template issues only) the annotation or instruction violated",
      "deduction": N
    }
  ],
  "summary": "one sentence assessment"
}
```
