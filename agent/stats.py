#!/usr/bin/env python3
"""Daily stats collector, formatter, and Telegram notifier for lbrl.engineering.

Queries the sql.engineering S3 Tables Iceberg table (`lbrl-engineering` / `analytics.events`)
with DuckDB, checks live HTTP/2 probes and sql.engineering source health, and optionally
sends the report via Telegram Bot API. Zero external Python dependencies (stdlib only).
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

AGENT_DIR = Path(__file__).resolve().parent
REPO_ROOT = AGENT_DIR.parent
ENV_LOCAL_PATH = REPO_ROOT / ".env.local"


def load_env_file(path: Path = ENV_LOCAL_PATH) -> dict[str, str]:
    """Load KEY=VALUE pairs from .env.local into os.environ without overriding set env vars."""
    loaded: dict[str, str] = {}
    if not path.is_file():
        return loaded
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, val = line.split("=", 1)
        key = key.strip()
        val = val.strip()
        if len(val) >= 2 and val[0] == val[-1] and val[0] in ("'", '"'):
            val = val[1:-1]
        loaded[key] = val
        os.environ.setdefault(key, val)
    return loaded


def upsert_env_file(updates: dict[str, str], path: Path = ENV_LOCAL_PATH) -> None:
    """Safely update or append KEY="VALUE" entries in .env.local."""
    lines = path.read_text(encoding="utf-8").splitlines() if path.is_file() else []
    seen: set[str] = set()
    out: list[str] = []
    for line in lines:
        stripped = line.strip()
        if stripped and not stripped.startswith("#") and "=" in stripped:
            k = stripped.split("=", 1)[0].strip()
            if k in updates:
                out.append(f'{k}="{updates[k]}"')
                seen.add(k)
                continue
        out.append(line)
    for k, v in updates.items():
        if k not in seen:
            out.append(f'{k}="{v}"')
    path.write_text("\n".join(out) + "\n", encoding="utf-8")


def export_aws_env(region: str, profile: str | None = None) -> dict[str, str]:
    env = os.environ.copy()
    env["AWS_REGION"] = region
    if env.get("AWS_ACCESS_KEY_ID") and env.get("AWS_SECRET_ACCESS_KEY"):
        return env
    attempts: list[list[str]] = []
    if profile:
        attempts.append(["aws", "configure", "export-credentials", "--profile", profile, "--format", "process"])
    attempts.append(["aws", "configure", "export-credentials", "--format", "process"])
    for cmd in attempts:
        try:
            out = subprocess.check_output(cmd, stderr=subprocess.DEVNULL, text=True, timeout=10)
            creds = json.loads(out)
            if creds.get("AccessKeyId") and creds.get("SecretAccessKey"):
                env["AWS_ACCESS_KEY_ID"] = creds["AccessKeyId"]
                env["AWS_SECRET_ACCESS_KEY"] = creds["SecretAccessKey"]
                if creds.get("SessionToken"):
                    env["AWS_SESSION_TOKEN"] = creds["SessionToken"]
                return env
        except Exception:
            continue
    return env


def run_duckdb_json(sql: str, env: dict[str, str]) -> list[dict]:
    p = subprocess.run(
        ["duckdb", "-json", "-c", sql],
        env=env,
        capture_output=True,
        text=True,
        timeout=90,
    )
    if p.returncode != 0:
        raise RuntimeError(p.stderr.strip() or f"duckdb exited {p.returncode}")
    raw = p.stdout.strip()
    if not raw:
        return []
    last_idx = raw.rfind("\n[")
    if last_idx != -1:
        raw = raw[last_idx + 1 :]
    elif not raw.startswith("["):
        idx = raw.find("[")
        if idx != -1:
            raw = raw[idx:]
    try:
        data = json.loads(raw)
        return data if isinstance(data, list) else []
    except json.JSONDecodeError:
        return []


def curl_probe(name: str, url: str, expect_substring: str | None = None) -> dict:
    t0 = time.perf_counter()
    status = 0
    error = None
    body = ""
    try:
        p = subprocess.run(
            [
                "curl", "--http2", "-sS", "-L", "--max-time", "10",
                "-A", "lbrl-stats-agent/1.0",
                "-w", "\n%{http_code}",
                url,
            ],
            capture_output=True,
            timeout=12,
        )
        if p.returncode != 0:
            error = (p.stderr.decode("utf-8", "replace").strip() or f"curl rc={p.returncode}")[:180]
        else:
            raw = p.stdout.decode("utf-8", "replace")
            head, _, tail = raw.rpartition("\n")
            status = int(tail.strip()) if tail.strip().isdigit() else 0
            body = head[:131072]
    except Exception as exc:
        error = str(exc)
    ms = round((time.perf_counter() - t0) * 1000, 1)
    issues: list[str] = []
    if status != 200:
        issues.append(f"HTTP {status or error}")
    elif expect_substring and expect_substring not in body:
        issues.append(f"missing {expect_substring}")
    return {
        "name": name,
        "url": url,
        "ok": len(issues) == 0,
        "status": status,
        "latency_ms": ms,
        "issues": issues,
    }


def check_source_health(source_id: str, api_key: str) -> dict | None:
    if not api_key or not source_id:
        return None
    url = f"https://sql.engineering/sources/{urllib.parse.quote(source_id)}"
    try:
        p = subprocess.run(
            [
                "curl", "--http2", "-sS", "--max-time", "10",
                "-H", f"Authorization: Bearer {api_key}",
                "-A", "lbrl-stats-agent/1.0",
                "-w", "\n%{http_code}",
                url,
            ],
            capture_output=True,
            text=True,
            timeout=12,
        )
        if p.returncode != 0:
            return {"error": (p.stderr.strip() or f"curl rc={p.returncode}")[:200]}
        body, _, tail = p.stdout.rpartition("\n")
        status = int(tail.strip()) if tail.strip().isdigit() else 0
        if status != 200:
            return {"error": f"HTTP {status}: {body.strip()[:140]}"}
        d = json.loads(body)
        usage = d.get("usage") or {}
        return {
            "id": d.get("id"),
            "publish_state": d.get("publish_state"),
            "compaction_state": d.get("compaction_state"),
            "events_received": d.get("events_received", 0),
            "events_committed": d.get("events_committed", 0),
            "buffered_rows": d.get("buffered_rows", 0),
            "s3_ops_24h": usage.get("s3_ops_24h", 0),
            "s3_ops_limit_per_day": usage.get("s3_ops_limit_per_day"),
            "last_aws_error": d.get("last_aws_error"),
        }
    except Exception as exc:
        return {"error": str(exc)[:200]}


def empty_analytics(note: str | None = None) -> dict:
    empty_win = {
        "events": 0,
        "sessions": 0,
        "visitors": 0,
        "returning_sessions": 0,
        "pageviews": 0,
        "reached_end_sessions": 0,
        "reached_end_rate": None,
        "median_active_s": None,
        "p75_active_s": None,
        "median_max_progress": None,
        "email_clicks": 0,
        "copy_email": 0,
        "x_clicks": 0,
        "writing_clicks": 0,
        "llms_clicks": 0,
        "contact_sessions": 0,
    }
    return {
        "table_initialized": False,
        "note": note,
        "last_24h": dict(empty_win),
        "last_7d": dict(empty_win),
        "prior_7d": dict(empty_win),
        "referrer_channels_7d": [],
        "top_referrers_7d": [],
        "section_funnel_7d": [],
        "top_writing_clicks_7d": [],
        "daily_trend_7d": [],
        "devices_7d": [],
    }


def _safe_rate(num: int, den: int) -> float | None:
    return round(num / den, 4) if den else None


def _format_window(row: dict) -> dict:
    sessions = int(row.get("sessions") or 0)
    reached = int(row.get("reached_end_sessions") or 0)
    return {
        "events": int(row.get("events") or 0),
        "sessions": sessions,
        "visitors": int(row.get("visitors") or 0),
        "returning_sessions": int(row.get("returning_sessions") or 0),
        "pageviews": int(row.get("pageviews") or 0),
        "reached_end_sessions": reached,
        "reached_end_rate": _safe_rate(reached, sessions),
        "median_active_s": round(float(row["median_active_s"]), 1) if row.get("median_active_s") is not None else None,
        "p75_active_s": round(float(row["p75_active_s"]), 1) if row.get("p75_active_s") is not None else None,
        "median_max_progress": round(float(row["median_max_progress"]), 1) if row.get("median_max_progress") is not None else None,
        "email_clicks": int(row.get("email_clicks") or 0),
        "copy_email": int(row.get("copy_email") or 0),
        "x_clicks": int(row.get("x_clicks") or 0),
        "writing_clicks": int(row.get("writing_clicks") or 0),
        "llms_clicks": int(row.get("llms_clicks") or 0),
        "contact_sessions": int(row.get("contact_sessions") or 0),
    }


def query_analytics(bucket_arn: str, table: str, region: str, profile: str | None = None) -> dict:
    env = export_aws_env(region, profile)
    sql = f"""
    INSTALL iceberg; LOAD iceberg;
    CREATE SECRET (TYPE s3, PROVIDER credential_chain, CHAIN 'env', REGION '{region}');
    ATTACH '{bucket_arn}' AS lbrl (TYPE iceberg, ENDPOINT_TYPE s3_tables, READ_ONLY);
    CREATE TEMP TABLE ev14 AS
    SELECT
      ts,
      json_extract_string(body::JSON, '$.sessionId') AS session_id,
      json_extract_string(body::JSON, '$.visitor.id') AS visitor_id,
      TRY_CAST(json_extract(body::JSON, '$.visitor.visitN') AS INTEGER) AS visit_n,
      json_extract_string(body::JSON, '$.type') AS ev_type,
      json_extract_string(body::JSON, '$.referrer') AS referrer,
      CASE
        WHEN COALESCE(NULLIF(json_extract_string(body::JSON, '$.referrer'), ''), '') = '' THEN 'direct'
        WHEN lower(json_extract_string(body::JSON, '$.referrer')) SIMILAR TO '.*(google\\.|bing\\.com|duckduckgo\\.com|search\\.brave\\.com|kagi\\.com|yandex\\.|ecosia\\.org|yahoo\\.com).*' THEN 'organic_search'
        WHEN lower(json_extract_string(body::JSON, '$.referrer')) SIMILAR TO '.*(chatgpt\\.com|chat\\.openai\\.com|perplexity\\.ai|claude\\.ai|you\\.com).*' THEN 'ai_search'
        WHEN lower(json_extract_string(body::JSON, '$.referrer')) SIMILAR TO '.*(news\\.ycombinator\\.com|x\\.com|twitter\\.com|t\\.co/|reddit\\.com|lobste\\.rs|github\\.com|linkedin\\.com|bsky\\.app).*' THEN 'social_dev'
        WHEN lower(json_extract_string(body::JSON, '$.referrer')) LIKE '%lbrl.engineering%' THEN 'internal'
        ELSE 'other'
      END AS ref_channel,
      json_extract_string(body::JSON, '$.sectionName') AS section_name,
      json_extract_string(body::JSON, '$.title') AS ev_title,
      json_extract_string(body::JSON, '$.url') AS ev_url,
      json_extract_string(body::JSON, '$.href') AS href,
      json_extract_string(body::JSON, '$.device.browser') AS browser,
      TRY_CAST(json_extract(body::JSON, '$.device.mobile') AS INTEGER) AS is_mobile,
      TRY_CAST(json_extract(body::JSON, '$.activeDuration') AS DOUBLE) AS active_duration,
      TRY_CAST(json_extract(body::JSON, '$.maxProgress') AS DOUBLE) AS max_progress,
      TRY_CAST(json_extract(body::JSON, '$.reachedEnd') AS INTEGER) AS reached_end
    FROM lbrl.{table}
    WHERE ts >= now() - INTERVAL 14 DAY;

    SELECT json_object(
      'windows', (
        SELECT coalesce(json_group_array(row_obj), '[]'::JSON) FROM (
          SELECT json_object(
            'win', win,
            'events', count(*),
            'sessions', count(DISTINCT session_id),
            'visitors', count(DISTINCT visitor_id),
            'returning_sessions', count(DISTINCT CASE WHEN visit_n > 1 THEN session_id END),
            'pageviews', count(*) FILTER (WHERE ev_type = 'start'),
            'reached_end_sessions', count(DISTINCT CASE WHEN ev_type = 'reached_end' OR reached_end = 1 THEN session_id END),
            'median_active_s', quantile_cont(active_duration, 0.5) FILTER (WHERE ev_type = 'end' AND active_duration >= 0),
            'p75_active_s', quantile_cont(active_duration, 0.75) FILTER (WHERE ev_type = 'end' AND active_duration >= 0),
            'median_max_progress', quantile_cont(max_progress, 0.5) FILTER (WHERE ev_type = 'end' AND max_progress >= 0),
            'email_clicks', count(*) FILTER (WHERE ev_type = 'email_click'),
            'copy_email', count(*) FILTER (WHERE ev_type = 'copy_email'),
            'x_clicks', count(*) FILTER (WHERE ev_type = 'x_click'),
            'writing_clicks', count(*) FILTER (WHERE ev_type = 'writing_click'),
            'llms_clicks', count(*) FILTER (WHERE ev_type = 'click' AND href LIKE '%/llms.txt%'),
            'contact_sessions', count(DISTINCT CASE WHEN ev_type IN ('email_click', 'copy_email', 'x_click') THEN session_id END)
          ) AS row_obj
          FROM (
            SELECT 'last_24h' AS win, * FROM ev14 WHERE ts >= now() - INTERVAL 1 DAY
            UNION ALL
            SELECT 'last_7d'  AS win, * FROM ev14 WHERE ts >= now() - INTERVAL 7 DAY
            UNION ALL
            SELECT 'prior_7d' AS win, * FROM ev14 WHERE ts < now() - INTERVAL 7 DAY AND ts >= now() - INTERVAL 14 DAY
          )
          GROUP BY win
        )
      ),
      'referrer_channels_7d', (
        SELECT coalesce(json_group_array(json_object('channel', ref_channel, 'sessions', sessions)), '[]'::JSON) FROM (
          SELECT ref_channel, count(DISTINCT session_id) AS sessions
          FROM ev14 WHERE ts >= now() - INTERVAL 7 DAY AND ev_type = 'start'
          GROUP BY 1 ORDER BY sessions DESC
        )
      ),
      'top_referrers_7d', (
        SELECT coalesce(json_group_array(json_object('referrer', referrer, 'channel', ref_channel, 'sessions', sessions)), '[]'::JSON) FROM (
          SELECT COALESCE(NULLIF(referrer, ''), '(direct)') AS referrer, ref_channel, count(DISTINCT session_id) AS sessions
          FROM ev14 WHERE ts >= now() - INTERVAL 7 DAY AND ev_type = 'start'
          GROUP BY 1, 2 ORDER BY sessions DESC LIMIT 10
        )
      ),
      'section_funnel_7d', (
        SELECT coalesce(json_group_array(json_object('section', section, 'sessions', sessions)), '[]'::JSON) FROM (
          SELECT section_name AS section, count(DISTINCT session_id) AS sessions
          FROM ev14 WHERE ts >= now() - INTERVAL 7 DAY AND ev_type = 'section_enter' AND section_name IS NOT NULL
          GROUP BY 1 ORDER BY sessions DESC
        )
      ),
      'top_writing_clicks_7d', (
        SELECT coalesce(json_group_array(json_object('title', title, 'url', url, 'clicks', clicks)), '[]'::JSON) FROM (
          SELECT COALESCE(NULLIF(ev_title, ''), ev_url) AS title, COALESCE(ev_url, '') AS url, count(*) AS clicks
          FROM ev14 WHERE ts >= now() - INTERVAL 7 DAY AND ev_type = 'writing_click'
          GROUP BY 1, 2 ORDER BY clicks DESC LIMIT 10
        )
      ),
      'daily_trend_7d', (
        SELECT coalesce(json_group_array(json_object('day', day, 'sessions', sessions, 'visitors', visitors, 'contact', contact)), '[]'::JSON) FROM (
          SELECT
            strftime(date_trunc('day', ts), '%Y-%m-%d') AS day,
            count(DISTINCT session_id) AS sessions,
            count(DISTINCT visitor_id) AS visitors,
            count(DISTINCT CASE WHEN ev_type IN ('email_click', 'copy_email', 'x_click') THEN session_id END) AS contact
          FROM ev14 WHERE ts >= now() - INTERVAL 7 DAY
          GROUP BY 1 ORDER BY 1 ASC
        )
      ),
      'devices_7d', (
        SELECT coalesce(json_group_array(json_object('browser', browser, 'mobile', mobile, 'sessions', sessions)), '[]'::JSON) FROM (
          SELECT COALESCE(NULLIF(browser, ''), 'unknown') AS browser, COALESCE(is_mobile, 0) AS mobile, count(DISTINCT session_id) AS sessions
          FROM ev14 WHERE ts >= now() - INTERVAL 7 DAY AND ev_type = 'start'
          GROUP BY 1, 2 ORDER BY sessions DESC LIMIT 8
        )
      )
    ) AS payload;
    """

    try:
        rows = run_duckdb_json(sql, env=env)
    except RuntimeError as exc:
        msg = str(exc)
        if any(k in msg.lower() for k in ("does not exist", "no metadata", "metadata location", "empty", "not found", "404")):
            return empty_analytics(note="No committed Iceberg snapshots yet (waiting for first visitor events).")
        return empty_analytics(note=f"DuckDB query error: {msg[:260]}")

    if not rows or "payload" not in rows[0]:
        return empty_analytics(note="No rows returned.")

    payload = rows[0]["payload"]
    if isinstance(payload, str):
        payload = json.loads(payload)

    res = empty_analytics()
    res["table_initialized"] = True
    res["note"] = None
    for w in payload.get("windows") or []:
        if isinstance(w, str):
            w = json.loads(w)
        name = w.get("win")
        if name in ("last_24h", "last_7d", "prior_7d"):
            res[name] = _format_window(w)

    for key in (
        "referrer_channels_7d", "top_referrers_7d", "section_funnel_7d",
        "top_writing_clicks_7d", "daily_trend_7d", "devices_7d",
    ):
        items = payload.get(key) or []
        res[key] = [json.loads(x) if isinstance(x, str) else x for x in items]

    return res


def evaluate_alerts(digest: dict) -> list[str]:
    alerts: list[str] = []
    for p in digest.get("probes") or []:
        if not p.get("ok"):
            alerts.append(f"probe_failed:{p['name']} ({', '.join(p.get('issues') or [])})")
    src = digest.get("source") or {}
    if src.get("error"):
        alerts.append(f"source_api_error:{src['error'][:80]}")
    elif src.get("publish_state") and src["publish_state"] != "active":
        alerts.append(f"source_state:{src['publish_state']}")
    if src.get("compaction_state") == "lagging":
        alerts.append("compaction_lagging")
    a = digest.get("analytics") or {}
    if a.get("table_initialized"):
        s24 = int((a.get("last_24h") or {}).get("sessions") or 0)
        s7 = int((a.get("last_7d") or {}).get("sessions") or 0)
        if s24 == 0 and s7 >= 5:
            alerts.append(f"zero_events_24h (7d={s7})")
    return alerts


def collect_digest(skip_s3: bool = False) -> dict:
    load_env_file()
    bucket_arn = os.environ.get("SQL_ENGINEERING_BUCKET_ARN", "")
    table = os.environ.get("SQL_ENGINEERING_TABLE", "analytics.events")
    region = os.environ.get("AWS_REGION", "eu-north-1")
    profile = os.environ.get("AWS_PROFILE", "s3tables")
    source_id = os.environ.get("SQL_ENGINEERING_SOURCE_ID", "lbrl-engineering")
    api_key = os.environ.get("SQL_ENGINEERING_API_KEY", "")
    write_key = os.environ.get("SQL_ENGINEERING_WRITE_KEY", "")

    probes = [
        curl_probe("home", "https://lbrl.engineering/", expect_substring=write_key or "sql.engineering/tracking.js"),
        curl_probe("llms", "https://lbrl.engineering/llms.txt", expect_substring="LBRL.engineering"),
        curl_probe("tracker", "https://sql.engineering/tracking.js"),
    ]
    source = check_source_health(source_id, api_key)
    if skip_s3 or not bucket_arn:
        analytics = empty_analytics(note="S3 query skipped or SQL_ENGINEERING_BUCKET_ARN unset.")
    else:
        analytics = query_analytics(bucket_arn, table, region, profile)

    digest = {
        "collected_utc": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "date": dt.datetime.now().strftime("%Y-%m-%d"),
        "site": "lbrl.engineering",
        "probes": probes,
        "source": source,
        "analytics": analytics,
    }
    digest["alerts"] = evaluate_alerts(digest)
    return digest


def format_report(digest: dict) -> str:
    def _fmt(v, suffix=""):
        return f"{v}{suffix}" if v is not None else "-"

    probes = digest.get("probes") or []
    ok_probes = sum(1 for p in probes if p.get("ok"))
    alerts = digest.get("alerts") or []
    status_line = "OK" if not alerts else f"ALERTS ({len(alerts)})"

    lines = [
        f"LBRL.engineering Daily Report — {digest.get('date', '?')} [{status_line}]",
        "",
        f"Site health: {ok_probes}/{len(probes)} probes OK"
        + (f" ({probes[0]['latency_ms']}ms home)" if probes else ""),
    ]
    for p in probes:
        if not p.get("ok"):
            lines.append(f"  ! {p['name']}: {', '.join(p.get('issues') or ['failed'])}")

    src = digest.get("source") or {}
    if src and not src.get("error"):
        lines.append(
            f"Ingest pipeline: {src.get('publish_state', '?')} / {src.get('compaction_state', '?')} "
            f"(received={src.get('events_received', 0)}, committed={src.get('events_committed', 0)}, "
            f"s3_ops_24h={src.get('s3_ops_24h', 0)})"
        )

    a = digest.get("analytics") or {}
    lines.append("")
    if not a.get("table_initialized"):
        lines.append(f"Analytics: {a.get('note') or 'no data yet'}")
    else:
        w24 = a["last_24h"]
        w7 = a["last_7d"]
        wp7 = a["prior_7d"]
        end_pct = f"{round(w7['reached_end_rate'] * 100, 1)}%" if w7.get("reached_end_rate") is not None else "-"
        lines.append(
            f"Last 24h: {w24['sessions']} sessions, {w24['visitors']} visitors, "
            f"{w24['pageviews']} pageviews, {w24['contact_sessions']} contact actions "
            f"(email={w24['email_clicks']}, copy={w24['copy_email']}, x={w24['x_clicks']}), writing_clicks={w24['writing_clicks']}"
        )
        lines.append(
            f"Last  7d: {w7['sessions']} sessions (prior 7d: {wp7['sessions']}), "
            f"{w7['visitors']} visitors ({w7['returning_sessions']} returning), "
            f"median active {_fmt(w7['median_active_s'], 's')}, scroll {_fmt(w7['median_max_progress'], '%')}, "
            f"reached end {end_pct}"
        )
        lines.append(
            f"Intent 7d: email_clicks={w7['email_clicks']}, copy_email={w7['copy_email']}, "
            f"x_clicks={w7['x_clicks']}, writing_clicks={w7['writing_clicks']}, llms_clicks={w7['llms_clicks']}"
        )
        if a.get("referrer_channels_7d"):
            ch = ", ".join(f"{c['channel']}={c['sessions']}" for c in a["referrer_channels_7d"])
            lines.append(f"Channels (7d): {ch}")
        if a.get("top_referrers_7d"):
            refs = ", ".join(f"{r['referrer']} ({r['sessions']})" for r in a["top_referrers_7d"][:5])
            lines.append(f"Referrers (7d): {refs}")
        if a.get("section_funnel_7d"):
            order = {"hero": 1, "what-we-do": 2, "what-we-believe": 3, "who": 4, "writing": 5, "contact": 6, "footer": 7}
            fun = sorted(a["section_funnel_7d"], key=lambda s: order.get(s["section"], 99))
            lines.append("Funnel (7d): " + " -> ".join(f"{s['section']}({s['sessions']})" for s in fun))
        if a.get("top_writing_clicks_7d"):
            lines.append("Top writing clicks (7d):")
            for w in a["top_writing_clicks_7d"][:5]:
                lines.append(f"  - {w['title']} ({w['clicks']})")

    if alerts:
        lines.append("")
        lines.append("Alerts:")
        for al in alerts:
            lines.append(f"  - {al}")

    return "\n".join(lines)


def send_telegram(text: str, token: str | None = None, chat_id: str | None = None) -> None:
    load_env_file()
    token = token or os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    chat_id = chat_id or os.environ.get("TELEGRAM_CHAT_ID", "").strip()
    if not token or not chat_id:
        raise RuntimeError(
            "TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID must be set in .env.local "
            "(run `./agent/run.sh --setup-telegram` to configure)."
        )
    url = f"https://api.telegram.org/bot{token}/sendMessage"
    # Telegram caps messages at 4096 chars; split cleanly if needed.
    chunks: list[str] = []
    remaining = text.strip()
    while len(remaining) > 3900:
        cut = remaining.rfind("\n", 0, 3900)
        if cut < 500:
            cut = 3900
        chunks.append(remaining[:cut])
        remaining = remaining[cut:].lstrip("\n")
    if remaining:
        chunks.append(remaining)

    for chunk in chunks:
        payload = json.dumps({
            "chat_id": chat_id,
            "text": chunk,
            "disable_web_page_preview": True,
        }).encode("utf-8")
        req = urllib.request.Request(
            url,
            data=payload,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=15) as resp:
                body = json.loads(resp.read().decode("utf-8"))
            if not body.get("ok"):
                raise RuntimeError(f"Telegram API error: {body}")
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", "replace")[:240]
            raise RuntimeError(f"Telegram HTTP {exc.code}: {detail}") from exc


def setup_telegram() -> int:
    load_env_file()
    token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    if not token:
        token = input("Paste your Telegram Bot Token (from @BotFather): ").strip()
    if not token:
        print("Aborted: empty token.", file=sys.stderr)
        return 1

    chat_id = os.environ.get("TELEGRAM_CHAT_ID", "").strip()
    if not chat_id:
        print("Send any message (e.g. /start) to your bot in Telegram, then press Enter...")
        input()
        url = f"https://api.telegram.org/bot{token}/getUpdates"
        with urllib.request.urlopen(url, timeout=15) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        updates = data.get("result") or []
        for u in reversed(updates):
            msg = u.get("message") or u.get("edited_message") or {}
            chat = msg.get("chat") or {}
            if chat.get("id") is not None:
                chat_id = str(chat["id"])
                break
        if not chat_id:
            chat_id = input("Could not auto-detect chat_id. Enter your Telegram chat_id manually: ").strip()
    if not chat_id:
        print("Aborted: empty chat_id.", file=sys.stderr)
        return 1

    upsert_env_file({"TELEGRAM_BOT_TOKEN": token, "TELEGRAM_CHAT_ID": chat_id})
    send_telegram("LBRL.engineering stats agent connected. Daily reports will arrive here at 09:00.", token, chat_id)
    print(f"Saved TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID ({chat_id}) to {ENV_LOCAL_PATH} and sent test ping.")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Daily analytics collector & Telegram reporter for lbrl.engineering.")
    ap.add_argument("--json", action="store_true", help="Print JSON digest to stdout")
    ap.add_argument("--out", help="Write JSON digest to file")
    ap.add_argument("--skip-s3", action="store_true", help="Skip DuckDB S3 Tables query")
    ap.add_argument("--send-file", help="Send the contents of a text file to Telegram")
    ap.add_argument("--send-stdin", action="store_true", help="Send stdin text to Telegram")
    ap.add_argument("--setup-telegram", action="store_true", help="Configure Telegram token & chat_id in .env.local")
    args = ap.parse_args(argv)

    if args.setup_telegram:
        return setup_telegram()
    if args.send_file:
        send_telegram(Path(args.send_file).read_text(encoding="utf-8"))
        return 0
    if args.send_stdin:
        send_telegram(sys.stdin.read())
        return 0

    digest = collect_digest(skip_s3=args.skip_s3)
    if args.out:
        Path(args.out).write_text(json.dumps(digest, indent=2), encoding="utf-8")
    if args.json:
        print(json.dumps(digest, indent=2))
    else:
        print(format_report(digest))
    return 0


if __name__ == "__main__":
    sys.exit(main())
