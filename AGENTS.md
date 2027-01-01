# Agent instructions for BeatForge

This file is read by Mistral Vibe, Mistral coding agents, and any other AI agent that opens a PR against `Zesseth/BeatForge`. Human contributors: see [`CONTRIBUTING.md`](CONTRIBUTING.md).

If you only read one section, read **§ 1 Non-negotiables**. Violating any item there will get your PR rejected without further review.

---

## 0. What this project is

BeatForge is a **privacy-first, Linux-first CLI tool** that produces **REAPER-importable drum MIDI** from:

- text prompts (e.g. *"punk 180bpm, snare on 2&4, fills before chorus"*), and/or
- a local audio file (bass, guitar, or rough mix), and/or
- an existing drum MIDI that the user wants edited.

Output is always **editable MIDI**, never rendered audio. The user pairs the MIDI with their own drum sampler in REAPER.

The architecture is intentionally **rules-first, ML-as-a-pluggable-enhancement**, and **privacy-as-a-hard-constraint**. Read [`ROADMAP.md`](ROADMAP.md) for the milestone breakdown and [`PRIVACY.md`](PRIVACY.md) for the privacy policy. Read both before opening a PR that touches more than tests.

---

## 1. Non-negotiables

1. **Audio never leaves the machine.** Not as PCM, not as spectrograms, not as MFCCs, not as embeddings, not as onset *envelopes*. Only the symbolic derivatives listed in `PRIVACY.md` § 2 may appear in any outbound payload, and only for features explicitly marked `network: symbolic-llm-allowed`.
2. **Network is off by default.** Default for every issue is `network: none`. The only features allowed to use the network are:
   - `drumgen models install` (`network: weight-download-only`, allow-list in `MODEL_SOURCES.md`)
   - the optional `drumgen refine-symbolic` (`network: symbolic-llm-allowed`, opt-in via explicit CLI flag)
3. **REAPER-ready, always.** Any change that produces a `.mid` artifact must keep it valid: GM drum notes, MIDI channel 10 (note: that is `channel=9` in `mido`'s 0-indexed API — the channel-9-vs-10 confusion is the most common bug in this repo, so name variables `gm_drum_channel_0idx = 9` to make it obvious).
4. **Determinism levels are per milestone**, not "always byte-identical":
   - **M0–M3** (rules-based) — **byte-identical** outputs for the same inputs + same `--seed`.
   - **M4–M5** (ML-backed) — **structurally equivalent** outputs (note-count per bar ± 5%, same section structure, same overall density profile). Byte-identical outputs across CPU/GPU/CUDA versions are **not** promised.
5. **AGPL-3.0-or-later licensing flows downstream.** BeatForge is strong copyleft. Do not introduce a dependency, model checkpoint, or dataset that ships under a license incompatible with AGPL-3.0-or-later — that means no non-commercial, research-only, custom EULA, or field-of-use-restricted assets, and no Apache-2.0 *code* that contains incompatible patent terms in edge cases (vanilla Apache-2.0 IS one-way compatible into AGPL-3.0, so most permissive deps are fine). When in doubt, comment on the issue and wait for human review.
6. **No secrets in commits. No AI-authorship trailers in commit messages.** The human merging the PR is the author. `Co-authored-by: Mistral Vibe` and any similar AI-authorship trailer are banned.
7. **ALL pull requests are created as DRAFT.** Never open a PR as "ready for review". Never click "Ready for review" without the repo owner's explicit, per-PR approval. Reason: GitHub Copilot auto-reviews all non-draft PRs, and the owner gates that step personally. Draft PRs are invisible to Copilot review. When asked to "open a PR", always use `gh pr create --draft`. If asked to mark a PR ready, confirm first: "Marking this ready will trigger automatic Copilot review — confirm?"

---

## 2. Repository state and milestones

**Current state:** M0 and M1 are implemented and merged (issues #20–#26): the CLI scaffold, `make-empty`, `validate-midi`, the no-audio-egress harness, `generate-basic`, `parse-prompt`, and prompt-driven `generate` all work, with 58 tests green. The remaining milestones are open on the issue board. The work is organised into six milestones:

| Milestone | Theme | Issues | Status |
| --- | --- | --- | --- |
| M0 | Foundation (scaffold, MIDI baseline, validator, privacy harness, docs) | M0.1 – M0.5 | ✅ merged |
| M1 | Rules-based generation (no audio, no network) | M1.1 – M1.3 | ✅ merged |
| M2 | Local audio analysis & alignment | M2.1 – M2.3 | 🔲 open |
| M3 | Sections + MIDI editing | M3.1 – M3.3 | 🔲 open |
| M4 | Symbolic groove model (pluggable backend, weight download only) | M4.1 – M4.3 | 🔲 open |
| M5 | Humanization, polish, optional symbolic LLM refine | M5.1 – M5.5 | 🔲 open |

Each issue specifies: files to touch, commands to run, artifacts produced, validation steps, network policy, dependencies, and DoD. Treat that template as a contract.

ML work (M4 onward) is **blocked** until M0–M2 are merged. This is not a suggestion — opening an ML PR while the privacy harness is missing is a privacy regression.

---

## 3. Target file layout

You may create paths from this list freely. Anything outside it requires a comment on the issue first.

```
src/beatforge/
  __init__.py
  cli/main.py              # drumgen entrypoint
  midi/
    writer.py              # Standard MIDI File output
    validator.py           # REAPER-ready ruleset
    patterns.py            # rule-based patterns
  prompt/
    stylespec.py           # StyleSpec schema
    parser.py              # rule-based prompt → StyleSpec
  gen/
    basic.py               # generate-basic
    styled.py              # prompt-driven generate
    aligned.py             # audio-aligned generate
    ml.py                  # generate-ml (uses models/)
  audio/
    analyze.py             # tempo + beats (librosa/madmom)
    groove.py              # onsets + section hints (timestamps only)
  edit/
    transforms.py
    engine.py
    propagate.py
    hybrid.py              # edit-ml
  humanize/layer.py
  project/
    schema.py              # project.yaml model
    loader.py
  models/
    registry.py
    install.py
    interface.py           # SymbolicGrooveModel protocol
    backends/
      rules.py
      transformer.py
  privacy/
    egress_allowlist.py
  refine/llm.py            # M5.5, optional, opt-in
tests/
  fixtures/
  audio/
  models/
  privacy/
  test_*.py
tools/
  static_no_audio_egress.py
docs/
  STYLESPEC.md
  ANALYSIS_JSON.md
  GROOVE_JSON.md
  PROJECT_YAML.md
  REAPER_WORKFLOW.md
  LLM_REFINE.md
examples/
  01_make_empty.sh
  02_prompt_only.sh
  03_audio_aligned.sh
  04_edit_hybrid.sh
.github/
  branch-protection-ruleset.json  # "Protect main" ruleset (branch)
  tag-protection-ruleset.json     # "Protect release tags v*" ruleset (tag)
  copilot-review-ruleset.json     # "Automatic Copilot review for main" ruleset
  workflows/
    ci.yml
    privacy.yml
scripts/
  apply-branch-protection.sh      # applies all three rulesets (requires gh CLI)
```

---

## 4. Standard tooling baseline

- Python 3.11 (any modern Linux distro; CI runs on Ubuntu 24.04, maintainer validates on Fedora).
- Virtualenv at `.venv`.
- `pyproject.toml` is the source of truth; pin major versions of `librosa`, `mido`/`pretty_midi`, and any ML libs exactly.
- Linters: `ruff check .` + `ruff format --check .`.
- Typing: `mypy src` (start permissive, tighten over time).
- Tests: `pytest -q`. Markers: `no_network` (must always pass), `slow` (CI may skip on PRs).
- Privacy gate: `python tools/static_no_audio_egress.py` + `pytest tests/privacy -q`.

Pre-merge checklist for every PR:

1. `ruff check .`
2. `ruff format --check .`
3. `mypy src`
4. `pytest -q`
5. `pytest -m no_network`
6. `python tools/static_no_audio_egress.py`
7. (M0.4 onward) `pytest tests/privacy -q`
8. For code changes, run the full local check on Linux; documentation-only changes may mark this `N/A`. Record your OS (`cat /etc/os-release`), `python --version`, and the results in the PR. Any Linux distro is fine for the contributor check — the maintainer validates on Fedora before merge, and changes that fail on Fedora are not merged.
9. For changes that produce or modify `.mid` artifacts, run `drumgen validate-midi`, import the output into REAPER on Linux, and verify GM drum notes, channel 10, tempo, and time signature. Record the REAPER version and result in the PR.

---

## 5. Common pitfalls (read this before your first PR)

- **MIDI channel 10 vs `mido`'s 0-indexed channel 9.** Use a named constant.
- **`pretty_midi` vs `mido` lock-in.** Pick one library per module, do not mix in the same file. Document the choice in the module docstring.
- **`librosa.load` resamples by default.** That's fine for analysis but document the sample rate in `analysis.json` so reproducibility holds.
- **Determinism on Linux CI vs developer laptop.** Hash-randomization (`PYTHONHASHSEED`) is the usual culprit. Set `PYTHONHASHSEED=0` in tests that assert byte-identical output, and document why.
- **`time.time()` and `random.random()` are forbidden in generation paths.** Use a passed-in `np.random.Generator` or `random.Random(seed)` instance. Anything else breaks determinism.
- **Do not commit audio fixtures.** Test fixtures must be synthesised at test time (e.g. a 2-second click track via `numpy` + `soundfile`) so the repo stays small and free of copyright concerns. See `tests/audio/make_fixture.py` for the pattern (introduced in M2.1).
- **REAPER channel routing.** Generated MIDI must use channel 10. REAPER routes channel 10 to whatever sampler the user maps. Do not assume any specific sampler.
- **Linux is the runtime target.** Development on Windows or macOS is fine, but CI runs on Ubuntu and the runtime must work on any modern Linux distro (the maintainer validates on Fedora). Avoid path-separator and shell-specific assumptions.

---

## 6. How to read an issue

Every issue uses this structure:

- **Intent** — one sentence describing what this issue delivers.
- **Files to touch** — exact paths to create or edit. Outside this list = comment first.
- **CLI surface** — exact command line(s).
- **Requirements** — behavioural spec.
- **Commands to run** — exact shell commands the agent should run to validate.
- **Artifacts produced** — files or CLI behaviours that must exist when done.
- **Validation steps** — tests and manual checks.
- **Network policy** — `none` / `weight-download-only` / `symbolic-llm-allowed`.
- **Dependencies** — other issues that must be merged first.
- **DoD** — explicit pass/fail bullets.

If an issue is ambiguous, comment on it describing the ambiguity and your proposed resolution. **Do not silently make a different decision.**

---

## 7. Branching, commits, PRs

- Branch off `main` as `feat/<short-slug>`, `fix/<short-slug>`, `docs/<short-slug>`, or `chore/<short-slug>`.
- `main` is protected: direct pushes are blocked, force pushes are blocked, deletions are blocked.
- Commit messages: Conventional Commits style preferred (`feat:`, `fix:`, `docs:`, `chore:`). Reference the issue with `Closes #N` in the PR body.
- One issue = one PR whenever possible. If a PR closes multiple issues, list them all in the description.
- Do **not** add `Co-authored-by: Mistral Vibe` or any other AI-authorship trailer. The author is the human who merges.
- **Open every PR as a draft** (`gh pr create --draft ...`). The owner personally marks PRs ready for review — this gates GitHub Copilot's automatic review, which only runs on non-draft PRs. Never mark a PR ready without explicit per-PR approval from the owner.

---

## 8. When you get stuck

- **Ambiguity:** comment on the issue with the ambiguity + your proposed resolution. Pause until human responds.
- **Failing validation:** mark the PR draft, document what's failing and why, ping in the PR description.
- **Privacy or licensing risk discovered mid-PR:** open a separate issue with the `privacy` (or `infra`) label and pause the current PR until that issue is resolved.
- **Scope creep:** if the work expands beyond the issue's "Files to touch" list, stop and open a follow-up issue. Do not silently grow the PR.

---

## 9. Repository protection (GitHub rulesets)

This repo is **public**, so GitHub enforces rulesets on the Free tier. Three repository rulesets are active. They are defined as code in `.github/` and (re-)applied with [`scripts/apply-branch-protection.sh`](scripts/apply-branch-protection.sh) (requires `gh` CLI):

- **"Protect main"** (`.github/branch-protection-ruleset.json`, target: default branch):
  - all changes go through a pull request — direct pushes are blocked
  - required status checks, strict (branch must be up to date with `main`): `test (3.11)`, `test (3.12)`, `no-audio-egress`
  - force pushes and branch deletion blocked
  - conversation resolution required before merge; stale reviews are dismissed on new pushes
  - 0 required approvers, so a solo maintainer can self-merge their own PRs (an author can never approve their own PR)
  - **no bypass actors** — the rules bind the owner/admin too, same policy as `Zesseth/Sahkonseuranta`
- **"Protect release tags v*"** (`.github/tag-protection-ruleset.json`, target: tags `v*`): creation, update and deletion are blocked for everyone except the owner (bypass), so an external contributor cannot cut or overwrite a release tag.
- **"Automatic Copilot review for main"** (`.github/copilot-review-ruleset.json`, target: `main`): Copilot code review runs on pushes; draft PRs are not reviewed.

If CI job names change in `.github/workflows/`, update the `required_status_checks` contexts in `branch-protection-ruleset.json` to match the check run names and re-run the script.

Re-apply or repair all rulesets at any time with:

```bash
./scripts/apply-branch-protection.sh
```

---

## 10. Central AI memory

All agent session notes, learnings and logs for this project are stored in
the central memory repository `ai-memory` (GitHub: Zesseth/ai-memory), under
`projects/BeatForge/` (same parent directory as this repo on the development
machine):

- At session start run `git -C ../ai-memory pull --ff-only` and read the
  latest project notes there before re-deriving context.
- After saving notes, commit and push ai-memory (`git add . && git commit
  -m "<description>" && git push origin main`). Never end a session with
  uncommitted memory content. A user-level Vibe hook syncs ai-memory both
  ways after every turn as a safety net, but do not rely on it as the
  primary mechanism.
- Never store API keys or other secrets in any repository.

### Ready-PR push discipline (Review new pushes is enabled)

Every push to a **ready** PR triggers a NEW Copilot review and consumes AI
credits (repo rulesets have `review_on_push=true`). Follow this workflow:

1. **Feature branches and draft PRs:** push freely in small increments — no
   review is triggered (`review_draft_pull_requests=false`).
2. **Ready PRs (in review):** WAIT for the Copilot review to finish, collect
   ALL fixes, and push them as ONE combined batch. Never push fix-by-fix to
   a ready PR.
3. **If small incremental changes are unavoidable on a ready PR:** ask the
   owner to convert the PR back to draft for the work period — pushes in
   draft trigger no review. Note: the draft-to-ready transition itself
   triggers a new review, so the round-trip costs one review; use judiciously.
