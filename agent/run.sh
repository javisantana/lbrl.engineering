#!/usr/bin/env bash
# Small daily stats & reporting agent for lbrl.engineering.
#
# Usage:
#   ./agent/run.sh                   # Collect DuckDB stats, synthesize briefing with agy, save report, ping Telegram
#   ./agent/run.sh --no-llm          # Deterministic 0-token report + save + ping Telegram
#   ./agent/run.sh --dry-run         # Print report to stdout and save locally without pinging Telegram
#   ./agent/run.sh --json            # Print raw JSON digest (0 tokens, no Telegram)
#   ./agent/run.sh --setup-telegram  # Configure TELEGRAM_BOT_TOKEN & TELEGRAM_CHAT_ID in .env.local
set -euo pipefail

export PATH="/opt/homebrew/bin:/Users/javi/.local/bin:/usr/local/bin:/usr/bin:/bin:${PATH:-}"

AGENT_DIR=$(cd "$(dirname "$0")" && pwd)
REPO_ROOT=$(cd "$AGENT_DIR/.." && pwd)
REPORTS_DIR="$AGENT_DIR/reports"
mkdir -p "$REPORTS_DIR"

NO_LLM=0
DRY_RUN=0
JSON_ONLY=0
SKIP_S3=0

while [[ $# -gt 0 ]]; do
  case "$1" in
    --no-llm) NO_LLM=1 ;;
    --dry-run|--no-telegram) DRY_RUN=1 ;;
    --json) JSON_ONLY=1 ;;
    --skip-s3) SKIP_S3=1 ;;
    --setup-telegram)
      exec python3 "$AGENT_DIR/stats.py" --setup-telegram
      ;;
    -h|--help)
      sed -n '2,10p' "$0" | sed 's/^# \{0,1\}//'
      exit 0
      ;;
    *)
      echo "Unknown option: $1" >&2
      exit 2
      ;;
  esac
  shift
done

SKIP_FLAG=()
(( SKIP_S3 )) && SKIP_FLAG=(--skip-s3)

if (( JSON_ONLY )); then
  exec python3 "$AGENT_DIR/stats.py" --json "${SKIP_FLAG[@]}"
fi

TODAY=$(date +%Y-%m-%d)
WORK=$(mktemp -d)
trap 'rm -rf "$WORK"' EXIT

DIGEST_JSON="$WORK/digest.json"
FALLBACK_TXT="$WORK/fallback.txt"
REPORT_FILE="$REPORTS_DIR/$TODAY.md"

python3 "$AGENT_DIR/stats.py" "${SKIP_FLAG[@]}" --out "$DIGEST_JSON" > "$FALLBACK_TXT"

REPORT_TEXT=""
if (( NO_LLM == 0 )) && command -v agy >/dev/null 2>&1; then
  PROMPT=$(cat <<'EOF'
You are the daily stats agent for lbrl.engineering (a high-performance data engineering consultancy).
Write a crisp, high-signal daily report for Telegram based ONLY on the JSON digest below.

Rules:
- Plain text (no markdown tables, no bold asterisks spam, clean bullet lines).
- Max 14 lines total — scannable in 10 seconds on a phone.
- Line 1: "LBRL.engineering — YYYY-MM-DD" + status tag ([OK] or [ALERT]).
- Cover: 24h vs 7d sessions/visitors/engagement, contact intent (email clicks / copy email), top referrers or writing clicks if any, and site/ingest health.
- End with 1 short, concrete takeaway or "No action needed." (never invent numbers or fluff).
- Do not call any tools; answer directly from the JSON below.

Digest:
EOF
)
  FULL_PROMPT="$PROMPT"$'\n'"$(cat "$DIGEST_JSON")"
  AGY_ARGS=(--disable-slash-commands --print-timeout 60s)
  if [[ -n "${AGY_MODEL:-}" ]]; then
    AGY_ARGS+=(--model "$AGY_MODEL")
  fi
  if AGY_OUT=$(cd "$REPO_ROOT" && agy "${AGY_ARGS[@]}" --print "$FULL_PROMPT" 2>/dev/null); then
    if [[ -n "${AGY_OUT// /}" ]]; then
      REPORT_TEXT="$AGY_OUT"
    fi
  fi
fi

if [[ -z "$REPORT_TEXT" ]]; then
  REPORT_TEXT=$(cat "$FALLBACK_TXT")
fi

printf '%s\n' "$REPORT_TEXT" > "$REPORT_FILE"
printf '[%s] report=%s\n' "$(date -u +%Y-%m-%dT%H:%M:%SZ)" "$REPORT_FILE" >> "$REPORTS_DIR/history.log"

if (( DRY_RUN )); then
  cat "$REPORT_FILE"
  exit 0
fi

# Send via Telegram if configured; otherwise print report + clear setup hint without losing the saved file.
if python3 "$AGENT_DIR/stats.py" --send-file "$REPORT_FILE"; then
  echo "Sent daily report to Telegram and saved $REPORT_FILE"
else
  echo "Saved $REPORT_FILE (Telegram not configured yet — run ./agent/run.sh --setup-telegram)" >&2
  cat "$REPORT_FILE"
  exit 0
fi
