#!/usr/bin/env python3
"""
Cold Email Enrichment Engine
Hybrid pipeline: Firecrawl pulls live company data from the web, then the
Claude API writes the personalised cold-email fields using YOUR prompt.

No prompt is hardcoded here. You supply the prompt (see prompt.example.txt).
"""

import anthropic
import csv
import json
import time
import os
import re
import requests

# ── Models / pacing ───────────────────────────────────────────────
MODEL = "claude-haiku-4-5-20251001"   # Claude does the writing
DELAY_BETWEEN_CALLS = 0.3             # seconds between contacts
MAX_KEYWORDS_LENGTH = 400

# ── MillionVerifier email-quality filter (ALLOWLIST) ──────────────
# Only rows whose verification result is in KEEP_RESULTS are enriched.
# Everything else (catch_all, unknown, invalid, disposable, bad, blank)
# is skipped so we never email an address likely to bounce.
KEEP_RESULTS = {"ok"}
RESULT_COLUMNS = ["result", "quality", "mv_result", "status",
                  "email_status", "verification_result"]

# ── Firecrawl research ────────────────────────────────────────────
FIRECRAWL_BASE = "https://api.firecrawl.dev/v1"
FIRECRAWL_SCRAPE = True          # scrape the company's website homepage
FIRECRAWL_SEARCH = True          # run a web search for the company
FIRECRAWL_SEARCH_LIMIT = 3
FIRECRAWL_TIMEOUT = 45
RESEARCH_CHAR_LIMIT = 4000       # trim each research source before sending

# ── Cost estimate (rough, tune to your own usage) ─────────────────
CLAUDE_COST_PER_ROW = 0.005
FIRECRAWL_COST_PER_CALL = 0.004

# Placeholders you can use in your prompt. {research} receives the live
# Firecrawl data; the rest come straight from your CSV.
PROMPT_PLACEHOLDERS = [
    "first_name", "last_name", "title", "company", "location",
    "city", "state", "employees", "keywords", "website",
    "email", "linkedin", "research",
]

BASE_FIELDS = ["email", "first_name", "last_name", "company", "phone",
               "website", "city", "employees", "linkedin"]


# ── Helpers ───────────────────────────────────────────────────────
def clean_value(v):
    if not v:
        return ""
    v = str(v).strip()
    if v in ("#ERROR!", "#N/A", "#VALUE!", "#REF!", "#DIV/0!", "#NAME?"):
        return ""
    return v


def trim_text(text, limit):
    if not text or len(text) <= limit:
        return text or ""
    return text[:limit].rstrip() + " ..."


def verification_result(row):
    """Return this row's MillionVerifier result value, lowercased ('' if none)."""
    lower_map = {k.strip().lower(): k for k in row.keys() if k}
    for candidate in RESULT_COLUMNS:
        if candidate in lower_map:
            value = (row.get(lower_map[candidate]) or "").strip().lower()
            if value:
                return value
    return ""


def has_result_column(rows):
    """True if the CSV header contains any known MillionVerifier result column."""
    if not rows:
        return False
    header = {k.strip().lower() for k in rows[0].keys() if k}
    return any(c in header for c in RESULT_COLUMNS)


def contact_vars(row, research=""):
    """Map raw CSV columns to the placeholder names usable in a prompt."""
    company = clean_value(row.get("Company Name for Emails", "")) \
        or clean_value(row.get("Company Name", ""))
    city = clean_value(row.get("City", ""))
    state = clean_value(row.get("State", ""))
    location = ", ".join(filter(None, [city, state])) or "United States"
    return {
        "first_name": clean_value(row.get("First Name", "")),
        "last_name":  clean_value(row.get("Last Name", "")),
        "title":      clean_value(row.get("Title", "")),
        "company":    company,
        "location":   location,
        "city":       city,
        "state":      state,
        "employees":  clean_value(row.get("# Employees", "")),
        "keywords":   trim_text(clean_value(row.get("Keywords", "")), MAX_KEYWORDS_LENGTH),
        "website":    clean_value(row.get("Website", "")),
        "email":      clean_value(row.get("Email", "")),
        "linkedin":   clean_value(row.get("Person Linkedin Url", "")),
        "research":   research,
    }


def render_prompt(template, variables):
    """Substitute {placeholder} tokens. Literal JSON braces are left untouched."""
    out = template
    for key in PROMPT_PLACEHOLDERS:
        out = out.replace("{" + key + "}", str(variables.get(key, "")))
    # If the prompt never references {research}, append it so it's always used.
    if "{research}" not in template and variables.get("research"):
        out = out.rstrip() + "\n\nRESEARCH DATA (pulled live from the web):\n" \
            + str(variables["research"])
    return out


# ── Firecrawl ─────────────────────────────────────────────────────
def _firecrawl_post(endpoint, key, payload):
    resp = requests.post(
        f"{FIRECRAWL_BASE}/{endpoint}",
        json=payload,
        headers={"Authorization": f"Bearer {key}"},
        timeout=FIRECRAWL_TIMEOUT,
    )
    resp.raise_for_status()
    return resp.json()


def firecrawl_scrape(key, url):
    if not url:
        return ""
    if not url.startswith("http"):
        url = "https://" + url
    try:
        data = _firecrawl_post("scrape", key, {
            "url": url,
            "formats": ["markdown"],
            "onlyMainContent": True,
        })
        return (data.get("data") or {}).get("markdown", "") or ""
    except Exception:
        return ""


def firecrawl_search(key, query, limit=FIRECRAWL_SEARCH_LIMIT):
    try:
        data = _firecrawl_post("search", key, {"query": query, "limit": limit})
        lines = []
        for item in (data.get("data") or []):
            title = item.get("title", "")
            desc = item.get("description", "") or item.get("snippet", "")
            link = item.get("url", "")
            if title or desc:
                lines.append(f"- {title}: {desc} ({link})")
        return "\n".join(lines)
    except Exception:
        return ""


def build_research(key, variables):
    """Pull live data for one contact. Returns (research_text, calls_made)."""
    parts, calls = [], 0
    company, website, location = variables["company"], variables["website"], variables["location"]

    if FIRECRAWL_SCRAPE and website:
        markdown = firecrawl_scrape(key, website)
        calls += 1
        if markdown:
            parts.append("COMPANY WEBSITE:\n" + trim_text(markdown, RESEARCH_CHAR_LIMIT))

    if FIRECRAWL_SEARCH and company:
        results = firecrawl_search(key, f"{company} {location}".strip())
        calls += 1
        if results:
            parts.append("WEB SEARCH RESULTS:\n" + trim_text(results, RESEARCH_CHAR_LIMIT))

    return "\n\n".join(parts), calls


# ── Generation ────────────────────────────────────────────────────
def extract_json(text):
    text = re.sub(r"^```(?:json)?\s*", "", text.strip(), flags=re.IGNORECASE)
    text = re.sub(r"\s*```$", "", text)
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        match = re.search(r"\{.*\}", text, re.DOTALL)
        if match:
            return json.loads(match.group())
        raise ValueError(f"Could not parse JSON from: {text[:200]}")


def generate_fields(client, firecrawl_key, row, prompt_template):
    """Research the contact (Firecrawl) then write the fields (Claude)."""
    variables = contact_vars(row)

    research, fc_calls = "", 0
    if firecrawl_key:
        research, fc_calls = build_research(firecrawl_key, variables)
    variables["research"] = research

    prompt = render_prompt(prompt_template, variables)

    response = client.messages.create(
        model=MODEL,
        max_tokens=1024,
        messages=[{"role": "user", "content": prompt}],
    )
    text = "".join(
        block.text for block in response.content
        if getattr(block, "type", None) == "text"
    ).strip()

    fields = extract_json(text)
    fields["_fc_calls"] = fc_calls
    return fields


def build_output_row(row, fields):
    """Base contact columns + whatever JSON fields the prompt produced."""
    out = {
        "email":      clean_value(row.get("Email", "")),
        "first_name": clean_value(row.get("First Name", "")),
        "last_name":  clean_value(row.get("Last Name", "")),
        "company":    clean_value(row.get("Company Name for Emails", ""))
                      or clean_value(row.get("Company Name", "")),
        "phone":      clean_value(row.get("Work Direct Phone", "")),
        "website":    clean_value(row.get("Website", "")),
        "city":       clean_value(row.get("City", "")),
        "employees":  clean_value(row.get("# Employees", "")),
        "linkedin":   clean_value(row.get("Person Linkedin Url", "")),
    }
    for key, value in fields.items():
        if not key.startswith("_"):
            out[key] = value
    return out


def run_enrichment(input_path, output_path, anthropic_key, firecrawl_key,
                   prompt_template, checkpoint_path, progress_cb=None):
    """Run the pipeline. progress_cb(event_dict) fires per update."""
    if not prompt_template or not prompt_template.strip():
        raise ValueError("Prompt is empty. Provide a prompt template.")

    client = anthropic.Anthropic(api_key=anthropic_key)

    checkpoint = {}
    if os.path.exists(checkpoint_path):
        with open(checkpoint_path, encoding="utf-8") as f:
            checkpoint = json.load(f)

    with open(input_path, newline="", encoding="utf-8-sig") as f:
        all_rows = list(csv.DictReader(f))

    # Allowlist on the MillionVerifier result column. If the file has no
    # verification column, we can't filter, so fall back to dropping only
    # blank/invalid emails and flag it.
    filter_active = has_result_column(all_rows)

    valid_rows, skipped, skipped_unverified = [], 0, 0
    for row in all_rows:
        if filter_active and verification_result(row) not in KEEP_RESULTS:
            skipped += 1
            skipped_unverified += 1
            continue
        email = clean_value(row.get("Email", ""))
        if not email or "@" not in email:
            skipped += 1
            continue
        valid_rows.append(row)

    total = len(valid_rows)
    if progress_cb:
        progress_cb({
            "type": "start",
            "total": total,
            "skipped": skipped,
            "filter_active": filter_active,
            "skipped_unverified": skipped_unverified,
        })

    results, errors = [], 0
    api_calls, fc_total = 0, 0

    for i, row in enumerate(valid_rows):
        email = clean_value(row.get("Email", ""))

        if email in checkpoint:
            results.append(checkpoint[email])
            if progress_cb:
                progress_cb({
                    "type": "row", "index": i + 1, "total": total,
                    "email": email, "cached": True,
                })
            continue

        try:
            fields = generate_fields(client, firecrawl_key, row, prompt_template)
            api_calls += 1
            fc_total += fields.get("_fc_calls", 0)
            output_row = build_output_row(row, fields)
            results.append(output_row)
            checkpoint[email] = output_row
            with open(checkpoint_path, "w", encoding="utf-8") as f:
                json.dump(checkpoint, f, indent=2)
            if progress_cb:
                progress_cb({
                    "type": "row", "index": i + 1, "total": total,
                    "email": email, "cached": False,
                    "fc_calls": fields.get("_fc_calls", 0),
                })
        except Exception as e:
            errors += 1
            results.append(build_output_row(row, {}))
            if progress_cb:
                progress_cb({
                    "type": "error", "index": i + 1, "total": total,
                    "email": email, "message": str(e),
                })

        time.sleep(DELAY_BETWEEN_CALLS)

    # Output columns: base contact fields + every generated field seen.
    generated_keys = []
    for r in results:
        for k in r:
            if k not in BASE_FIELDS and k not in generated_keys:
                generated_keys.append(k)
    fieldnames = BASE_FIELDS + generated_keys

    with open(output_path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames,
                                extrasaction="ignore", restval="")
        writer.writeheader()
        writer.writerows(results)

    est_cost = api_calls * CLAUDE_COST_PER_ROW + fc_total * FIRECRAWL_COST_PER_CALL
    summary = {
        "total": total,
        "skipped": skipped,
        "errors": errors,
        "api_calls": api_calls,
        "fc_calls": fc_total,
        "output": output_path,
        "est_cost": round(est_cost, 4),
    }
    if progress_cb:
        progress_cb({"type": "done", **summary})
    return summary
