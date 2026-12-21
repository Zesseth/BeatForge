#!/usr/bin/env bash
# Applies the repository rulesets defined in .github/ to Zesseth/BeatForge:
#   - branch-protection-ruleset.json -> "Protect main" (branch)
#   - tag-protection-ruleset.json    -> "Protect release tags v*" (tag)
#   - copilot-review-ruleset.json    -> "Automatic Copilot review for main" (branch)
#
# Rulesets are only enforced on PUBLIC repositories (or paid plans); on a
# private Free-tier repo the API rejects with HTTP 403.
#
# Usage:
#   ./scripts/apply-branch-protection.sh
#
# Requires: gh CLI (logged in with `repo` scope).
#
# The tag ruleset lets the repository owner bypass the rules so releases can
# still be tagged. OWNER_ID defaults to the current owner's user id; override
# it if the repository is ever transferred:
#   OWNER_ID=12345 ./scripts/apply-branch-protection.sh
#
# If CI job names change in .github/workflows/, update the
# required_status_checks contexts in .github/branch-protection-ruleset.json
# to match the check run names, then re-run this script.

set -euo pipefail

REPO="${REPO:-Zesseth/BeatForge}"
OWNER_ID="${OWNER_ID:-13746676}"
RULESET_DIR="$(dirname "$0")/../.github"

apply_ruleset() {
  local file="$1"
  local name="$2"
  local existing_id payload

  if [ ! -f "$file" ]; then
    echo "Ruleset file not found: $file" >&2
    exit 1
  fi

  # Substitute the owner-id placeholder (used by the tag ruleset).
  payload=$(sed "s/\"__OWNER_ID__\"/$OWNER_ID/g" "$file")

  # Check if a ruleset with the same name already exists; update if so, otherwise create.
  existing_id=$(gh api "repos/$REPO/rulesets" --jq ".[] | select(.name == \"$name\") | .id" 2>/dev/null || true)

  if [ -n "$existing_id" ]; then
    echo "Updating ruleset '$name' (id $existing_id) on $REPO ..."
    gh api -X PUT "repos/$REPO/rulesets/$existing_id" --input - \
      --jq '"updated id=\(.id) name=\(.name) enforcement=\(.enforcement)"' <<< "$payload"
  else
    echo "Creating ruleset '$name' on $REPO ..."
    gh api -X POST "repos/$REPO/rulesets" --input - \
      --jq '"created id=\(.id) name=\(.name) enforcement=\(.enforcement)"' <<< "$payload"
  fi
}

apply_ruleset "$RULESET_DIR/branch-protection-ruleset.json" "Protect main"
apply_ruleset "$RULESET_DIR/tag-protection-ruleset.json" "Protect release tags v*"
apply_ruleset "$RULESET_DIR/copilot-review-ruleset.json" "Automatic Copilot review for main"

echo "Done. Verify in repo Settings -> Rules -> Rulesets."
