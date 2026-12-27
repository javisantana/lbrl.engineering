# LBRL.engineering Daily Stats Agent

Queries `lbrl.engineering` analytics from AWS S3 Tables (`sql.engineering`) via DuckDB, checks live site & ingest health, summarizes the daily briefing via `agy`, saves a local copy to `agent/reports/YYYY-MM-DD.md`, and pings you on Telegram.

## Commands

```bash
./agent/run.sh --setup-telegram   # One-time: save TELEGRAM_BOT_TOKEN & chat_id to .env.local and send test ping
./agent/run.sh                    # Run now (DuckDB + agy briefing + save + Telegram)
./agent/run.sh --dry-run          # Print report without sending to Telegram
./agent/run.sh --no-llm --dry-run # Deterministic 0-token report
./agent/run.sh --json             # Raw JSON digest
./agent/install-launchd.sh 9 0    # Reinstall macOS LaunchAgent (default 09:00 local time)
```

## Configuration (`.env.local`, gitignored)

- `SQL_ENGINEERING_BUCKET_ARN`, `SQL_ENGINEERING_TABLE`, `SQL_ENGINEERING_SOURCE_ID`, `SQL_ENGINEERING_API_KEY`, `SQL_ENGINEERING_WRITE_KEY`
- `AWS_PROFILE` (defaults to `s3tables`), `AWS_REGION` (defaults to `eu-north-1`)
- `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID`
