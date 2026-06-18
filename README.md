# Enrichment Engine

A lightweight Clay alternative for cold-email enrichment. It takes a CSV of
contacts, pulls live company data with **Firecrawl**, and uses the **Claude API**
to write personalised cold-email fields from **your own prompt**.

The split is deliberate: Firecrawl is cheap at gathering data, Claude is the best
at writing. Letting Claude both research and write burns credits fast, so this
hybrid does the research with Firecrawl and hands the clean data to Claude purely
to write.

**Roughly: ~$2.45 per 200 contacts** on the hybrid setup, versus ~$6.13 per 200
when Claude did the research itself. Same output quality, a fraction of the cost,
and no per-seat platform fee.

---

## What it does

1. Filters your CSV to **MillionVerifier "ok" emails only** (skips catch-all,
   unknown, invalid, disposable, bad, blank) so you do not email likely bounces.
2. For each remaining contact, **Firecrawl** scrapes their website and runs a web
   search to gather live company context.
3. That research plus the contact fields are injected into **your prompt**, and
   **Claude** returns the fields you asked for as JSON.
4. Outputs a clean CSV. The JSON keys from your prompt become the output columns,
   so it drops straight into Smartlead, Instantly, or any sender.
5. Checkpoints as it goes. If it crashes or you stop it, rerun and it resumes.

---

## Setup

```bash
git clone <your-fork-url>
cd enrichment
./start.sh          # creates the venv, installs deps, opens the UI
```

Or manually:

```bash
python3 -m venv venv
venv/bin/pip install -r requirements.txt
venv/bin/python app.py
```

Then open http://localhost:5050

### API keys

- **Anthropic** (required) — https://console.anthropic.com  (key starts `sk-ant-`)
- **Firecrawl** (optional but recommended) — https://www.firecrawl.dev  (key starts `fc-`)

Leave the Firecrawl key blank to run prompt-only with no web research (cheapest,
but you lose the live company detail that makes the first line land).

You paste both keys into the UI each run. Nothing is stored on disk.

---

## Your CSV

Built around an Apollo export. The columns it reads (all optional except `Email`):

`Email`, `First Name`, `Last Name`, `Title`, `Company Name` (or
`Company Name for Emails`), `City`, `State`, `# Employees`, `Keywords`,
`Website`, `Work Direct Phone`, `Person Linkedin Url`.

**MillionVerifier:** run your list through MillionVerifier first and keep the
result column. The engine auto-detects a column named `result`, `quality`,
`status`, or similar and keeps only rows where it equals `ok`. If no such column
exists, it warns you in the UI and skips the filter (it will not silently drop
everyone).

---

## Writing your prompt

This is where you get creative. There is no prompt baked into the engine. You
paste your own in the UI. A full worked example is in
[`prompt.example.txt`](prompt.example.txt) — copy it and make it yours.

**Placeholders** you can drop anywhere in the prompt:

```
{first_name} {last_name} {title} {company} {location}
{city} {state} {employees} {keywords} {website}
{email} {linkedin} {research}
```

`{research}` is the live Firecrawl data (scraped website + search results). If you
do not include `{research}` in your prompt, the engine appends it at the end
automatically so it is always available.

**Two rules for the prompt:**

1. It must tell Claude to return **only a JSON object**.
2. The JSON keys become your output CSV columns. So if your prompt returns
   `{"subject_line": "...", "first_line": "...", "second_line": "..."}`, your CSV
   gets `subject_line`, `first_line`, `second_line` columns appended to the
   contact data. Want a different set of fields? Just change the JSON in your
   prompt.

Tips that work well:
- Use `{research}` for the personalised opener, that is where the "they actually
  looked at us" detail comes from.
- Ban em dashes and en dashes if you want it to read human.
- Give good and bad examples in the prompt, they matter more than rules.

---

## Output

A CSV with the base contact columns (`email`, `first_name`, `last_name`,
`company`, `phone`, `website`, `city`, `employees`, `linkedin`) plus every field
your prompt produced. Download it from the UI when the run finishes.

---

## Cost

Rough, tune to your own usage (constants live at the top of `enrichment.py`):

| Setup | Per 200 contacts |
|---|---|
| Claude does research + writing | ~$6.13 |
| Hybrid (Firecrawl + Claude)    | ~$2.45 |

The UI shows a running estimate as it processes.

---

## Tuning

Edit the config block at the top of `enrichment.py`:

- `MODEL` — which Claude model writes (default Haiku, cheap and good).
- `KEEP_RESULTS` — verification values to keep (default `{"ok"}`).
- `FIRECRAWL_SCRAPE` / `FIRECRAWL_SEARCH` — turn either research source off.
- `FIRECRAWL_SEARCH_LIMIT` — how many search results to pull.
- `RESEARCH_CHAR_LIMIT` — how much research text to send to Claude per source.

---

## Notes

- Single-user local tool. Do not expose it to the open internet as-is.
- `uploads/`, `outputs/`, and `checkpoints/` are gitignored, your data stays local.
- Keys are passed per request and never written to disk.
