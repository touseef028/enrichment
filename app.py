#!/usr/bin/env python3
"""
Cold Email Enrichment Engine - web UI
Run: python app.py  ->  http://localhost:5050
"""

import os
import uuid
import json
import threading
from pathlib import Path
from flask import Flask, request, jsonify, send_file, Response, render_template_string

from enrichment import run_enrichment

app = Flask(__name__)
app.secret_key = os.urandom(24)

UPLOAD_DIR = Path("uploads")
OUTPUT_DIR = Path("outputs")
CHECKPOINT_DIR = Path("checkpoints")
for d in (UPLOAD_DIR, OUTPUT_DIR, CHECKPOINT_DIR):
    d.mkdir(exist_ok=True)

jobs = {}


HTML = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Enrichment Engine</title>
<style>
  *, *::before, *::after { box-sizing: border-box; margin: 0; padding: 0; }
  :root {
    --bg: #f7f7f5; --surface: #fff; --surface2: #f1f1ee;
    --border: rgba(0,0,0,.10); --border2: rgba(0,0,0,.18);
    --text: #1a1a18; --text2: #5f5e5a; --text3: #8a8983;
    --accent: #4f46e5; --accent-soft: #eef0fb;
    --ok: #0f6e56; --ok-bg: #e1f5ee; --ok-border: #5dcaa5;
    --err: #993c1d; --err-bg: #faece7; --err-border: #f0997b;
    --warn: #854f0b; --warn-bg: #faeeda;
    --r: 10px; --r-sm: 6px;
  }
  @media (prefers-color-scheme: dark) {
    :root {
      --bg: #1b1b19; --surface: #232321; --surface2: #2b2b29;
      --border: rgba(255,255,255,.10); --border2: rgba(255,255,255,.18);
      --text: #f0ede8; --text2: #b4b2a9; --text3: #888780;
      --accent: #a5a0f0; --accent-soft: #26215c;
      --ok: #9fe1cb; --ok-bg: #04342c; --ok-border: #0f6e56;
      --err: #f0997b; --err-bg: #4a1b0c; --err-border: #993c1d;
      --warn: #fac775; --warn-bg: #412402;
    }
  }
  body {
    font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif;
    background: var(--bg); color: var(--text); min-height: 100vh;
    font-size: 14px; line-height: 1.6;
  }
  .topbar {
    background: var(--surface); border-bottom: .5px solid var(--border);
    height: 56px; display: flex; align-items: center; gap: 10px; padding: 0 2rem;
  }
  .logo { font-size: 15px; font-weight: 600; letter-spacing: -.2px; }
  .logo b { color: var(--accent); font-weight: 600; }
  .pill {
    font-size: 11px; padding: 2px 9px; border-radius: 20px;
    background: var(--accent-soft); color: var(--accent);
  }
  .main {
    max-width: 1040px; margin: 0 auto; padding: 1.75rem 2rem;
    display: grid; grid-template-columns: 380px 1fr; gap: 1.5rem; align-items: start;
  }
  .panel {
    background: var(--surface); border: .5px solid var(--border);
    border-radius: var(--r); padding: 1.25rem; margin-bottom: 1rem;
  }
  .panel-title {
    font-size: 11px; font-weight: 600; text-transform: uppercase;
    letter-spacing: .07em; color: var(--text3); margin-bottom: 1rem;
  }
  .field { margin-bottom: 1rem; }
  .field:last-child { margin-bottom: 0; }
  label { display: block; font-size: 12px; font-weight: 500; color: var(--text2); margin-bottom: 5px; }
  label .opt { color: var(--text3); font-weight: 400; }
  input[type=text], input[type=password], textarea {
    width: 100%; padding: 8px 10px; border: .5px solid var(--border2);
    border-radius: var(--r-sm); background: var(--surface2); color: var(--text);
    font-size: 13px; outline: none; transition: border-color .15s; font-family: inherit;
  }
  input:focus, textarea:focus { border-color: var(--accent); }
  textarea { resize: vertical; min-height: 220px; line-height: 1.5;
    font-family: 'SF Mono','Fira Mono',monospace; font-size: 12px; }
  .hint { font-size: 11px; color: var(--text3); margin-top: 5px; }
  .drop {
    border: 1.5px dashed var(--border2); border-radius: var(--r);
    padding: 1.5rem 1rem; text-align: center; cursor: pointer;
    background: var(--surface2); position: relative; transition: all .15s;
  }
  .drop.over { border-color: var(--accent); background: var(--accent-soft); }
  .drop input[type=file] { position: absolute; inset: 0; opacity: 0; cursor: pointer; }
  .drop .ic { font-size: 24px; }
  .drop p { font-size: 12px; color: var(--text3); margin-top: 4px; }
  .drop .fn { font-size: 12px; font-weight: 500; color: var(--accent); margin-top: 6px; }
  .btn {
    width: 100%; padding: 11px; border: none; border-radius: var(--r-sm);
    font-size: 13px; font-weight: 600; cursor: pointer; transition: opacity .15s;
  }
  .btn-primary { background: var(--accent); color: #fff; }
  .btn-primary:hover { opacity: .9; }
  .btn-primary:disabled { opacity: .4; cursor: not-allowed; }
  .btn-ok { background: var(--ok); color: #fff; }
  .btn-ok:hover { opacity: .9; }
  .stats { display: grid; grid-template-columns: repeat(4,1fr); gap: 8px; margin-bottom: 1rem; }
  .stat { background: var(--surface2); border-radius: var(--r-sm); padding: 9px 11px; }
  .stat .l { font-size: 11px; color: var(--text3); font-weight: 500; }
  .stat .v { font-size: 19px; font-weight: 600; margin-top: 2px; }
  .bar-wrap { height: 6px; background: var(--surface2); border-radius: 3px; overflow: hidden; margin-bottom: 1rem; }
  .bar { height: 100%; width: 0%; background: var(--accent); border-radius: 3px; transition: width .3s; }
  .status { font-size: 12px; color: var(--text3); text-align: center; padding: 4px 0; min-height: 20px; }
  .sep { height: .5px; background: var(--border); margin: 1rem 0; }
  .log {
    height: 340px; overflow-y: auto; background: var(--surface2);
    border-radius: var(--r-sm); padding: 10px;
    font-family: 'SF Mono','Fira Mono',monospace; font-size: 11.5px;
  }
  .line { padding: 3px 0; border-bottom: .5px solid var(--border); display: flex; align-items: baseline; gap: 8px; }
  .line:last-child { border-bottom: none; }
  .idx { color: var(--text3); min-width: 42px; flex-shrink: 0; }
  .em { color: var(--text2); flex: 1; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .tag { font-size: 10px; padding: 1px 6px; border-radius: 10px; flex-shrink: 0; }
  .t-ok { background: var(--ok-bg); color: var(--ok); border: .5px solid var(--ok-border); }
  .t-cache { background: var(--warn-bg); color: var(--warn); }
  .t-err { background: var(--err-bg); color: var(--err); border: .5px solid var(--err-border); }
  ul.how { font-size: 12px; color: var(--text2); padding-left: 1rem; line-height: 1.9; }
  @media (max-width: 760px) { .main { grid-template-columns: 1fr; } }
</style>
</head>
<body>
<div class="topbar">
  <div class="logo">Enrichment <b>Engine</b></div>
  <div class="pill">Firecrawl + Claude</div>
</div>

<div class="main">
  <div>
    <div class="panel">
      <div class="panel-title">Keys & data</div>

      <div class="field">
        <label>Anthropic API key</label>
        <input type="password" id="anthropic-key" placeholder="sk-ant-api03-..." autocomplete="off">
      </div>

      <div class="field">
        <label>Firecrawl API key <span class="opt">(optional, enables live research)</span></label>
        <input type="password" id="firecrawl-key" placeholder="fc-..." autocomplete="off">
        <div class="hint">Leave blank to run prompt-only (no web research).</div>
      </div>

      <div class="field">
        <label>Contacts CSV</label>
        <div class="drop" id="drop">
          <input type="file" id="file" accept=".csv">
          <span class="ic">+</span>
          <p>Drag & drop or click to choose</p>
          <div class="fn" id="fn"></div>
        </div>
      </div>

      <div class="field">
        <label>Output filename</label>
        <input type="text" id="out-name" value="enriched.csv">
      </div>

      <button class="btn btn-primary" id="run" disabled>Run enrichment</button>
    </div>

    <div class="panel">
      <div class="panel-title">How it works</div>
      <ul class="how">
        <li>Keeps only MillionVerifier "ok" emails</li>
        <li>Firecrawl pulls live company data</li>
        <li>Claude writes your fields from your prompt</li>
        <li>Resumes from checkpoint if interrupted</li>
        <li>Outputs a ready-to-send CSV</li>
      </ul>
    </div>
  </div>

  <div>
    <div class="panel">
      <div class="panel-title">Your prompt</div>
      <div class="field">
        <textarea id="prompt" placeholder="Paste your prompt here. Use placeholders like {first_name}, {company}, {location}, {keywords}, {website} and {research}. Tell Claude to return ONLY a JSON object — its keys become your output columns. See prompt.example.txt."></textarea>
        <div class="hint">Placeholders: {first_name} {last_name} {title} {company} {location} {city} {state} {employees} {keywords} {website} {email} {linkedin} {research}. Must return a JSON object.</div>
      </div>
    </div>

    <div class="panel">
      <div class="panel-title">Progress</div>
      <div class="stats">
        <div class="stat"><div class="l">Contacts</div><div class="v" id="s-total">-</div></div>
        <div class="stat"><div class="l">Done</div><div class="v" id="s-done">0</div></div>
        <div class="stat"><div class="l">Errors</div><div class="v" id="s-err">0</div></div>
        <div class="stat"><div class="l">Est. cost</div><div class="v" id="s-cost">$0</div></div>
      </div>
      <div class="bar-wrap"><div class="bar" id="bar"></div></div>
      <div class="status" id="status">Add your keys, CSV and prompt, then run.</div>
      <div class="sep"></div>
      <div class="log" id="log"></div>
      <div style="margin-top:1rem; display:none;" id="dl-wrap">
        <button class="btn btn-ok" id="dl">Download enriched CSV</button>
      </div>
    </div>
  </div>
</div>

<script>
const $ = id => document.getElementById(id);
let file = null, apiCalls = 0, fcCalls = 0;

function refresh() {
  $('run').disabled = !(file && $('anthropic-key').value.trim().startsWith('sk-') && $('prompt').value.trim());
}
$('anthropic-key').addEventListener('input', refresh);
$('prompt').addEventListener('input', refresh);

const drop = $('drop');
drop.addEventListener('dragover', e => { e.preventDefault(); drop.classList.add('over'); });
drop.addEventListener('dragleave', () => drop.classList.remove('over'));
drop.addEventListener('drop', e => {
  e.preventDefault(); drop.classList.remove('over');
  const f = e.dataTransfer.files[0];
  if (f && f.name.endsWith('.csv')) setFile(f);
});
$('file').addEventListener('change', () => { if ($('file').files[0]) setFile($('file').files[0]); });

function setFile(f) {
  file = f;
  $('fn').textContent = f.name;
  $('out-name').value = f.name.replace(/\.csv$/i, '') + '_enriched.csv';
  refresh();
}

$('run').addEventListener('click', async () => {
  if (!file) return;
  const fd = new FormData();
  fd.append('file', file);
  fd.append('anthropic_key', $('anthropic-key').value.trim());
  fd.append('firecrawl_key', $('firecrawl-key').value.trim());
  fd.append('prompt', $('prompt').value);
  fd.append('output_name', $('out-name').value.trim() || 'enriched.csv');

  $('run').disabled = true; $('run').textContent = 'Starting...';
  $('log').innerHTML = ''; $('dl-wrap').style.display = 'none';
  $('s-total').textContent = '-'; $('s-done').textContent = '0';
  $('s-err').textContent = '0'; $('s-cost').textContent = '$0';
  $('bar').style.width = '0%'; apiCalls = 0; fcCalls = 0;

  try {
    const res = await fetch('/start', { method: 'POST', body: fd });
    const data = await res.json();
    if (!data.job_id) throw new Error(data.error || 'Failed to start');
    $('run').textContent = 'Running...';
    listen(data.job_id);
  } catch (e) {
    $('status').textContent = 'Error: ' + e.message;
    $('run').disabled = false; $('run').textContent = 'Run enrichment';
  }
});

function listen(jobId) {
  const es = new EventSource('/stream/' + jobId);
  let done = 0, errs = 0, total = 0;
  es.onmessage = e => {
    const ev = JSON.parse(e.data);
    if (ev.type === 'start') {
      total = ev.total; $('s-total').textContent = ev.total;
      if (ev.filter_active) {
        $('status').textContent = `Processing ${ev.total} verified contacts, ${ev.skipped} skipped (${ev.skipped_unverified} not "ok").`;
      } else {
        $('status').innerHTML = `<span style="color:var(--warn)">No MillionVerifier result column found, "ok" filter not applied.</span> Processing ${ev.total} contacts (${ev.skipped} skipped).`;
      }
    }
    if (ev.type === 'row') {
      done++;
      if (!ev.cached) { apiCalls++; fcCalls += (ev.fc_calls || 0); }
      $('s-done').textContent = done;
      $('s-cost').textContent = '$' + (apiCalls * 0.005 + fcCalls * 0.004).toFixed(3);
      $('bar').style.width = (total ? Math.round(done / total * 100) : 0) + '%';
      addLine(ev.index, ev.total, ev.email, ev.cached ? 'cache' : 'ok');
    }
    if (ev.type === 'error') {
      done++; errs++;
      $('s-done').textContent = done; $('s-err').textContent = errs;
      addLine(ev.index, ev.total, ev.email + '  ' + ev.message, 'err');
    }
    if (ev.type === 'done') {
      es.close();
      $('bar').style.width = '100%';
      if (typeof ev.est_cost === 'number') $('s-cost').textContent = '$' + ev.est_cost.toFixed(3);
      $('status').textContent = `Done. ${done} rows, ${errs} errors, ${ev.fc_calls || 0} Firecrawl calls.`;
      $('run').disabled = false; $('run').textContent = 'Run enrichment';
      $('dl-wrap').style.display = 'block';
      $('dl').onclick = () => { window.location.href = '/download/' + jobId; };
    }
  };
  es.onerror = () => {
    es.close();
    $('status').textContent = 'Stream disconnected.';
    $('run').disabled = false; $('run').textContent = 'Run enrichment';
  };
}

function addLine(idx, total, text, type) {
  const cls = type === 'cache' ? 't-cache' : type === 'err' ? 't-err' : 't-ok';
  const tag = type === 'cache' ? 'cached' : type === 'err' ? 'error' : 'done';
  const line = document.createElement('div');
  line.className = 'line';
  line.innerHTML = `<span class="idx">${idx}/${total}</span><span class="em">${text}</span><span class="tag ${cls}">${tag}</span>`;
  $('log').appendChild(line);
  $('log').scrollTop = $('log').scrollHeight;
}
</script>
</body>
</html>
"""


@app.route("/")
def index():
    return render_template_string(HTML)


@app.route("/start", methods=["POST"])
def start():
    anthropic_key = request.form.get("anthropic_key", "").strip()
    firecrawl_key = request.form.get("firecrawl_key", "").strip()
    prompt        = request.form.get("prompt", "")
    output_name   = request.form.get("output_name", "enriched.csv").strip()
    file          = request.files.get("file")

    if not file or not anthropic_key:
        return jsonify({"error": "Missing file or Anthropic API key"}), 400
    if not prompt.strip():
        return jsonify({"error": "Prompt is empty"}), 400

    job_id = str(uuid.uuid4())
    input_path = UPLOAD_DIR / f"{job_id}_input.csv"
    output_path = OUTPUT_DIR / f"{job_id}_{output_name}"
    checkpoint_path = CHECKPOINT_DIR / f"{job_id}_checkpoint.json"
    file.save(str(input_path))

    jobs[job_id] = {
        "events": [], "done": False,
        "output_path": str(output_path), "output_name": output_name,
        "lock": threading.Lock(),
    }

    def run():
        def cb(ev):
            with jobs[job_id]["lock"]:
                jobs[job_id]["events"].append(ev)
            if ev.get("type") == "done":
                jobs[job_id]["done"] = True
        try:
            run_enrichment(str(input_path), str(output_path), anthropic_key,
                           firecrawl_key, prompt, str(checkpoint_path), progress_cb=cb)
        except Exception as e:
            with jobs[job_id]["lock"]:
                jobs[job_id]["events"].append({"type": "done", "error": str(e),
                                               "fc_calls": 0})
            jobs[job_id]["done"] = True

    threading.Thread(target=run, daemon=True).start()
    return jsonify({"job_id": job_id})


@app.route("/stream/<job_id>")
def stream(job_id):
    if job_id not in jobs:
        return Response('data: {"type":"error","message":"Job not found"}\n\n',
                        content_type="text/event-stream")

    def generate():
        import time as t
        sent = 0
        job = jobs[job_id]
        while True:
            with job["lock"]:
                events = job["events"]
                new_events = events[sent:]
                is_done = job["done"]
            for ev in new_events:
                yield f"data: {json.dumps(ev)}\n\n"
                sent += 1
            if is_done and sent >= len(job["events"]):
                break
            t.sleep(0.2)

    return Response(generate(), content_type="text/event-stream",
                    headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@app.route("/download/<job_id>")
def download(job_id):
    if job_id not in jobs:
        return "Job not found", 404
    job = jobs[job_id]
    if not os.path.exists(job["output_path"]):
        return "Output file not ready", 404
    return send_file(job["output_path"], as_attachment=True,
                     download_name=job["output_name"])


if __name__ == "__main__":
    print("\n  Enrichment Engine")
    print("  Open http://localhost:5050 in your browser\n")
    app.run(host="0.0.0.0", port=5050, debug=False)
