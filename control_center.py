"""Setup & Radar Control Center (v2.21): STARTUP.html next to DASHBOARD.html, and the small local API behind it.

  python briefing.py --gui [PORT]   local server on http://127.0.0.1:18766 (another free port if that one is taken);
                                    opens STARTUP.html in the default browser. Ctrl+C stops it.
  Start_Radar_GUI.cmd / .command    the same by double-click (Starter Edition)
  radar_sync_server.py              serves the same /api/* on the Minisforum radar (X-Radar-Token, like /mark)

STARTUP.html is rewritten together with DASHBOARD.html (html_renderer.write_all). It shows a setup checklist (paper
store, pillars, IEEE key / claude CLI / contact e-mail as yes-no flags only), edits the research settings of
config.json (pillars, keywords, negative keywords, VIP authors, anchors, sharing, arXiv), shows the shared corpus
repo and its peers, and runs four fixed actions. Opened as a plain file it still shows all of that, saves the edited
config.json as a download and lists the commands to run; served by --gui or the sync server it runs them itself.

API (JSON):
  GET  /api/config        → {"ok", "editable", "status", "job"}: the editable settings and the read-only status
  POST /api/config        ← {"config": {...}}: validated, then only the changed keys are written into config.json
                            (unknown keys and the file's own layout are kept; the previous file goes to
                            _system/config.backup.json)
  POST /api/verify_venue  ← {"catalog": short} | {"query", "type", "short", "regex"} | {"suggest": name}: a venue
                            checked live against Crossref + OpenAlex (venues.verify) for the confirmation modal
  POST /api/set_env_key   ← {"name": "IEEE_API_KEY", "value"?: str, "clear"?: bool} (v3.3.3): write-only; the key
                            goes to the Windows user environment (HKCU\\Environment) or the git-ignored .env next to
                            briefing.py, and this process; never to config.json; answers {"ok", "has_ieee_key"} only
  POST /api/cancel_job    ← {"force"?: bool}: ⏹ Stop / Unlock (v3.3.2): ends this server's job (its briefing.py process
                            tree); with force also a run this page didn't start; a lock left by a dead run is cleared
  POST /api/run           ← {"action": "rescore_and_seed" | "pull_data_repo" | "sync_data_repo" | "daily",
                             "config"?: {...}, "clone_url"?, "clone_dir"?}: saves the config, then runs briefing.py
                            in a background worker (one job at a time)
  GET  /api/check_updates[?force=1] → {"code": {...}, "repos": [...]}: is the code repo behind its GitHub main, and
                            do the primary data repo / read_repos have commits this clone lacks (v3.2.0; git ls-remote
                            with a 4 s timeout, cached 15 min in memory and in the store's meta table); v3.5.1 adds
                            "claude_health" (never cached): the 🟡 'AI login expired' state and queued fallback drafts
  POST /api/check_claude  → = /api/run {"action": "check_claude"} (v3.5.1 🔄 Re-test Sign-In & Upgrade Drafts)
  POST /api/plan_keywords ← {"pillars": [{"name", "seeds"}], "anchors": [...]} → the 0-token keyword & weight plan
                            (keyword_planner.py, read only; STARTUP.html 🪄 Auto-Plan shows it in a preview)
  GET  /api/job?since=N   → {"id", "running", "action", "rc", "lines": [...], "next"}: the job's output from line N
  GET  /api/active?since=B → {"active", "id", "what", "lines", "next"}: a run this server didn't start (07:00 task,
                            Friday sync, a terminal) from .run.log byte B (run_lock.py)
POST /api/run never overlaps a run: while one holds .run.lock (run_lock.py) it answers 409 {"error": "already_running",
"already_running": true, "job" | "active": …}, and the page streams that run instead.

Secrets never leave the machine: the status holds only booleans (has_ieee_key, has_claude), never a key's value.
The --gui server listens on 127.0.0.1 only and checks the Host header (no DNS rebinding). It needs a key made at
each launch: the launch link (/?k=<key>) stores it in an HttpOnly, SameSite=Strict cookie, and every /api call
must also carry the header X-Radar-GUI. It sends no CORS headers (except on /ping, which returns no data), so
another website can neither read its pages nor send it a request with that header.
"""

from __future__ import annotations

import http.cookies
import json
import shlex
import time
import os
import re
import secrets
import shutil
import sqlite3
import subprocess
import sys
import threading
import urllib.parse
import webbrowser
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HERE = Path(__file__).resolve().parent
CONFIG = HERE / "config.json"
STARTER = (HERE / "config_file.py").exists()  # Starter Edition (public repo); else the Minisforum radar
# the public repo was renamed jdong-p/ic-paper-radar → jdong-p/engineer-paper-radar (2026-11-14); the
# Starter Edition carries the new name, the Minisforum radar stays "IC Paper Radar"
NAME = "Engineer Paper Radar" if STARTER else "IC Paper Radar"
REPO_URL = "https://github.com/jdong-p/engineer-paper-radar"
PAGE = "STARTUP.html"
GUI_PORT = 18766
DATA_URL = "https://github.com/jdong-p/ic-paper-radar-data.git"
MAX_PILLARS = 9
REFINE_MAX, REFINE_KEEP = 20, 50  # v3.8.3: ✨ AI Refine queue: at most 20 waiting; the last 50 results for the page
REFINE_WAIT, REFINE_POLL = 2 * 3600, 15  # s: wait for the 07:00 run / a terminal run to end, polling every 15 s

# editable field → its path in config.json ("data_repo" and "arxiv" are objects of such fields)
PATHS = {"pillars": ["pillars"], "pillar_short": ["pillar_short"], "positive_keywords": ["positive_keywords"],
         "negative_keywords": ["negative_keywords"], "negative_override": ["negative_override"],
         "key1_themes": ["beyond_ieee", "key1_themes"], "min_score": ["min_score"], "vip_authors": ["vip_authors"],
         "vip_boost": ["vip_boost"], "anchors": ["anchors"], "contact_email": ["contact_email"],
         "data_repo_dir": ["paths", "data_repo_dir"], "domain_preset": ["domain_preset"], "deployment": ["deployment"],
         "sync_hosts": ["sync_server", "hosts"], "schedule": ["schedule"], "topic": ["topic"],
         "catch_up_since": ["catch_up", "since"], "venues": ["venues"],  # v3.3.0: Step 1 → 📚 Watched Venues
         "flagship_venues": ["catch_up", "flagship_venues"], "claude_enabled": ["claude", "enabled"],
         "claude_mode": ["claude", "mode"]}  # v3.4.0: 🔑 Optional boosters → Claude AI (drafter.py)
CLAUDE_MODES = ("draft", "hybrid", "full")
TOPIC_KEYS = {"min_year": (0, 2100), "recent_from_year": (1950, 2100), "n_classic": (1, 20), "n_recent": (1, 20)}  # v3.2.3
DATA_REPO_KEYS = ("peer_id", "share_curation", "share_tags", "share_notes", "adopt_external", "remote_url", "read_repos",
                  "git_name", "git_email")
# v3.2.0: the two Friday slots (config.json "schedule"); the day is locked to Friday for now
SCHEDULE_DEFAULTS = {"auto_update_local": True, "update_time": "07:00", "auto_upload_repo": True, "upload_time": "12:00"}
TIME_RX = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")
UPDATE_TTL = 15 * 60   # s: GET /api/check_updates answers from its cache for this long
GIT_TIMEOUT = 4        # s: one git ls-remote; a slow or offline network never holds the page
DEPLOYMENTS = ("local", "mesh_lan")  # 🏢 enterprise is only an easter egg in STARTUP.html
HOST_RX = re.compile(r"^[A-Za-z0-9][A-Za-z0-9.-]{0,99}$")
ARXIV_KEYS = ("enabled", "share", "queries", "categories", "must_all", "exclude_any")
AI4IC_INTS = {"board_size": (1, 60), "per_track_size": (1, 10), "max_per_track": (1, 10), "min_score": (1, 40),
              "min_track_score": (0, 20), "pool_days": (30, 1095), "vip_boost": (0, 10)}  # v3.5.0 (v3.6.0: vip_boost; v3.8.0: per_track_size; v3.8.1: max_per_track, min_score, min_track_score)
STARTER_ONLY = {"arxiv"}  # the Minisforum radar edits pillars too (v3.3.1: all of them, P1–P4 included)


def fixed_pillars():
    """How many leading pillars can't be renamed / moved / removed: 0 everywhere since v3.3.1 (the Minisforum radar
    fixed P1–P4 before; retire.remap_papers now keeps their cached en-v3 digests valid through any renumbering)."""
    return 0


def pillar_list(cfg):
    """The saved pillar names in order (config.json, or the radar's 4 original pillars)."""
    import catalog
    if STARTER:
        return [str(x) for x in cfg.get("pillars") or []]
    return catalog.pillar_names()

DOI_RX = re.compile(r"^10\.\d{4,9}/[^\s\"<>]+$")
EMAIL_RX = re.compile(r"^[^@\s\"<>]+@[^@\s\"<>]+\.[A-Za-z]{2,}$")
ARXIV_CAT_RX = re.compile(r"^[a-z-]+(\.[A-Za-z-]+)?$")
MARKER_RX = re.compile(r"^_pillar(\d+)")
# a clone URL without user info (no token can end up in .git/config); the repo name must be the data repo's
CLONE_RX = re.compile(r"^(https://[A-Za-z0-9.-]+(:\d+)?/|git@[A-Za-z0-9.-]+:)[\w.-]+/[\w.-]+?(\.git)?/?$")
NO_WINDOW = 0x08000000 if sys.platform == "win32" else 0  # CREATE_NO_WINDOW: no console flashes under pythonw


# ---------- config.json: read, validate, write only what changed ----------

def raw_config():
    """config.json exactly as stored (Starter Edition: created from config.example.json first if missing)."""
    if STARTER:
        import config_file
        config_file.ensure()
    return json.loads(CONFIG.read_text(encoding="utf-8"))


def load_cfg():
    import fetcher
    return fetcher.load_config()


def deployment(cfg):
    """local | mesh_lan: config.json "deployment", else mesh_lan when sync_server.hosts has a non-loopback host."""
    d = cfg.get("deployment")
    if d in DEPLOYMENTS:
        return d
    hosts = (cfg.get("sync_server") or {}).get("hosts") or []
    return "mesh_lan" if any(not str(h).startswith("127.") and h != "localhost" for h in hosts) else "local"


def _lan_ip(h):
    """A private-LAN or Tailscale IP address (the shared-address range of RFC 6598, where Tailscale puts its
    nodes): the only extra addresses --gui may bind."""
    import ipaddress
    try:
        ip = ipaddress.ip_address(str(h))
    except ValueError:
        return False
    cgnat = ipaddress.IPv4Network((0x64400000, 10))  # RFC 6598 shared address space (Tailscale)
    return not ip.is_loopback and (ip.is_private or (ip.version == 4 and ip in cgnat))


def _read_entries(cfg):
    import data_repo
    return data_repo.read_repo_entries(cfg)


def share_tags_on(cfg):
    """v3.2.0 data_repo.share_tags (older name: share_curation; default true): publish peers/<peer_id>.json."""
    dr = cfg.get("data_repo") or {}
    return dr.get("share_tags", dr.get("share_curation", True)) is not False


def topic_cfg(cfg):
    """v3.2.3: the topic-dive year bounds and pick counts STARTUP.html edits (min_year 0 = all years)."""
    t = cfg.get("topic") or {}
    out = {"min_year": 0, "recent_from_year": 2023, "n_classic": 6, "n_recent": 8}
    for k, (lo, hi) in TOPIC_KEYS.items():
        try:
            v = int(t.get(k, out[k]) or 0)
        except (TypeError, ValueError):
            continue
        if k == "min_year" and v <= 1900:
            v = 0
        if v == 0 and k == "min_year" or lo <= v <= hi:
            out[k] = v
    return out


def catch_up_date(v):
    """'2025' or '2025-01-01' (or 2025) → '2025-01-01'; another valid date stays as it is; else ValueError."""
    t = str(v).strip()
    if re.fullmatch(r"(19[5-9]\d|20\d\d|2100)", t):
        return t + "-01-01"
    try:
        d = datetime.strptime(t, "%Y-%m-%d")
    except ValueError:
        raise ValueError("catch_up.since: a year like 2025 or a date like 2025-01-01")
    if not 1950 <= d.year <= 2100:
        raise ValueError("catch_up.since: a year between 1950 and 2100")
    return d.strftime("%Y-%m-%d")


def schedule_cfg(cfg):
    """config.json "schedule" over SCHEDULE_DEFAULTS (bad times fall back to the default)."""
    s = cfg.get("schedule") or {}
    out = dict(SCHEDULE_DEFAULTS)
    for k in ("auto_update_local", "auto_upload_repo"):
        out[k] = s.get(k, True) is not False
    for k in ("update_time", "upload_time"):
        if isinstance(s.get(k), str) and TIME_RX.match(s[k].strip()):
            out[k] = s[k].strip()
    return out


def editable(cfg):
    """The fields STARTUP.html edits, from the effective config (Starter: config.json over the template)."""
    import catalog
    import presets
    dr, ax = cfg.get("data_repo") or {}, cfg.get("arxiv") or {}
    ks = sorted(k for k in catalog.PILLARS if k)
    out = {"pillars": list(cfg.get("pillars") or []) if STARTER else catalog.pillar_names(),
           "pillar_short": (list(cfg.get("pillar_short") or []) if STARTER
                            else [getattr(catalog, "PILLAR_SHORT", {}).get(k, "") for k in ks]),
           "positive_keywords": [[k, v] for k, v in (cfg.get("positive_keywords") or {}).items()],
           "negative_keywords": list(cfg.get("negative_keywords") or []),
           "negative_override": cfg.get("negative_override") or "",
           "key1_themes": list((cfg.get("beyond_ieee") or {}).get("key1_themes") or []),
           "min_score": cfg.get("min_score", 5), "vip_authors": list(cfg.get("vip_authors") or []),
           "vip_boost": cfg.get("vip_boost", 3), "anchors": list(cfg.get("anchors") or []),
           "contact_email": cfg.get("contact_email") or "",
           "data_repo": {"peer_id": dr.get("peer_id") or "", "share_tags": share_tags_on(cfg),
                         "share_notes": dr.get("share_notes", True) is not False,
                         "adopt_external": dr.get("adopt_external", True) is not False,
                         "remote_url": dr.get("remote_url") or "",
                         "git_name": dr.get("git_name") or "", "git_email": dr.get("git_email") or "",
                         # v3.0.4: the repos as chips, and per repo its merge options (folded back by collect())
                         "read_repos": [e["spec"] for e in _read_entries(cfg)],
                         "read_opts": {e["spec"]: {"merge_corpus": e["merge"], "force_merge": e["force"]}
                                       for e in _read_entries(cfg) if e["merge"] or e["force"]}},
           "data_repo_dir": (cfg.get("paths") or {}).get("data_repo_dir") or "",
           "domain_preset": presets.key(cfg), "deployment": deployment(cfg),
           "sync_hosts": list((cfg.get("sync_server") or {}).get("hosts") or []),
           "schedule": schedule_cfg(cfg),
           "topic": topic_cfg(cfg), "catch_up_since": str((cfg.get("catch_up") or {}).get("since") or "2025-01-01"),
           "venues": json.loads(json.dumps([v for v in cfg.get("venues") or [] if isinstance(v, dict)])),
           "flagship_venues": list((cfg.get("catch_up") or {}).get("flagship_venues") or []),
           "claude_mode": claude_mode_cfg(cfg)}  # v3.4.0: the one Claude setting (claude.enabled is its mirror)
    if STARTER:
        out["arxiv"] = {k: ax.get(k, False if k in ("enabled", "share") else []) for k in ARXIV_KEYS}
    out["ai4ic"] = ai4ic_cfg(cfg)  # v3.5.0 🤖 AI4IC board (v3.5.3: in the Starter Edition too)
    return out


def ai4ic_cfg(cfg):
    """v3.5.0: the STARTUP.html-editable part of config.json "ai4ic" (venue regexes and gate lists stay in the file)."""
    import ai4ic
    a = cfg.get("ai4ic") or {}
    return {"enabled": bool(a.get("enabled")), "exclude_digital": a.get("exclude_digital", True) is not False,
            # v3.8.1: a ceiling per track (legacy per_track_size / board_size read by ai4ic.quota) + the two floors
            "max_per_track": ai4ic.quota(cfg)[0], "min_score": ai4ic.floors(cfg)[0], "min_track_score": ai4ic.floors(cfg)[1],
            "pool_days": int(a.get("pool_days", 365)),
            "takeaway_target": str(a.get("takeaway_target") or ""),
            "categories": list((a.get("arxiv") or {}).get("categories") or []),
            # v3.6.0: the Engineering Focus Tracks, custom keywords, VIP authors and anchors
            "tracks": ai4ic.tracks_of(cfg),
            "custom_keywords": [[str(k), w] for k, w in (x for x in a.get("custom_keywords") or []
                                                          if isinstance(x, (list, tuple)) and len(x) == 2)],
            "vip_authors": [str(x) for x in a.get("vip_authors") or []], "vip_boost": a.get("vip_boost", 3),
            "anchors": [str(x) for x in a.get("anchors") or []]}


def _ai4ic_tracks(v):
    """v3.6.0: ai4ic.tracks from the page. v3.8.1: {key: {enabled, keywords: {keyword: 1…5}}} (keywords may also come as
    [[keyword, weight], …]; a legacy {weight 0–10, keywords: [...]} track is converted: weight 0 = off, each keyword
    at its seed weight, else 3). A keyword belongs to one track."""
    import ai4ic
    items = [(x.get("k"), x) for x in v if isinstance(x, dict)] if isinstance(v, list) else \
        list(v.items()) if isinstance(v, dict) else None
    if items is None:
        raise ValueError("ai4ic.tracks: expected an object")
    out, owner = {}, {}
    for k, t in items:
        if k not in ai4ic.TRACKS or not isinstance(t, dict):
            raise ValueError(f"ai4ic.tracks: unknown track {str(k)[:20]!r} (one of {', '.join(ai4ic.TRACKS)})")
        on = t.get("enabled")
        if on is None and "weight" in t:  # a legacy track
            w = t["weight"]
            if isinstance(w, bool) or not isinstance(w, (int, float)) or not 0 <= w <= 10:
                raise ValueError(f"ai4ic.tracks.{k}.weight: a number from 0 (off) to 10")
            on = w > 0
        if on is None:
            on = True
        if not isinstance(on, bool):
            raise ValueError(f"ai4ic.tracks.{k}.enabled: true or false")
        kv = t.get("keywords", ai4ic.TRACKS[k][2])
        pairs = list(kv.items()) if isinstance(kv, dict) else [tuple(x) if isinstance(x, (list, tuple)) else (x, None)
                                                              for x in kv] if isinstance(kv, list) else None
        if pairs is None or len(pairs) > 60:
            raise ValueError(f"ai4ic.tracks.{k}.keywords: at most 60 keywords with weights 1 to 5")
        for x in pairs:
            if len(x) != 2:
                raise ValueError(f"ai4ic.tracks.{k}.keywords: each entry is [keyword, weight]")
            name, w = x
            if w is not None and (isinstance(w, bool) or not isinstance(w, (int, float)) or int(w) != w or not 1 <= w <= 5):
                raise ValueError(f"ai4ic.tracks.{k}.keywords: the weight of {str(name)[:40]!r} is a whole number from 1 to 5")
        names = _texts([x[0] for x in pairs], f"ai4ic.tracks.{k}.keywords", maxn=60, maxlen=80)
        if len(names) != len(pairs):
            raise ValueError(f"ai4ic.tracks.{k}.keywords: an empty keyword")
        kws = {}
        for kw, w in ai4ic._kw_pairs([[n, w] for n, (_, w) in zip(names, pairs)]):
            f = ai4ic._fold(kw)
            if f in owner:
                raise ValueError(f"ai4ic.tracks: {kw!r} is in {owner[f]} and {k}: a keyword belongs to one track")
            owner[f] = k
            kws[kw] = w
        out[k] = {"enabled": on, "keywords": kws}
    return out


def _ai4ic_custom(v):
    """v3.6.0: ai4ic.custom_keywords [[keyword, weight −20…20], …] (≤ 100, no duplicates)."""
    if not isinstance(v, list) or len(v) > 100:
        raise ValueError("ai4ic.custom_keywords: a list of at most 100 [keyword, weight] pairs")
    out, seen = [], set()
    for x in v:
        if not (isinstance(x, (list, tuple)) and len(x) == 2):
            raise ValueError("ai4ic.custom_keywords: each entry is [keyword, weight]")
        k, w = (_texts([x[0]], "ai4ic.custom_keywords", maxn=1, maxlen=80) or [""])[0], x[1]
        if isinstance(w, bool) or not isinstance(w, (int, float)) or not -20 <= w <= 20:
            raise ValueError(f"ai4ic.custom_keywords: the weight of {k!r} is a number from −20 to 20")
        if k.lower() in seen:
            raise ValueError(f"ai4ic.custom_keywords: {k!r} twice")
        seen.add(k.lower())
        out.append([k, int(w) if int(w) == w else w])
    return out


def _ai4ic_anchors(v):
    """v3.6.0: ai4ic.anchors: DOIs or arXiv ids (2401.12345, arXiv:…, arxiv.org/abs/…) → normalized DOIs."""
    import ai4ic
    out = []
    for x in _texts(v, "ai4ic.anchors", maxn=50, maxlen=200):
        d = ai4ic.norm_id(x)
        if not d:
            raise ValueError(f"ai4ic.anchors: {x[:40]!r} is not a DOI (10.xxxx/…) or an arXiv id (2401.12345)")
        if d not in out:
            out.append(d)
    return out


def _texts(v, what, maxn=2000, maxlen=300, dedupe=True, allow_empty=False):
    if not isinstance(v, list) or len(v) > maxn:
        raise ValueError(f"{what}: expected a list of at most {maxn} texts")
    out = []
    for x in v:
        if not isinstance(x, str) or "\n" in x or "\r" in x or len(x.strip()) > maxlen:
            raise ValueError(f"{what}: {str(x)[:40]!r} is not a one-line text of at most {maxlen} characters")
        x = x.strip()
        if not x and not allow_empty:
            continue
        if not dedupe or x not in out:
            out.append(x)
    return out


def _num(v, what, lo, hi):
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not lo <= v <= hi:
        raise ValueError(f"{what}: expected a number from {lo} to {hi}")
    return int(v) if float(v).is_integer() else float(v)


def _bool(v, what):
    if not isinstance(v, bool):
        raise ValueError(f"{what}: expected true or false")
    return v


def _fail(msg):
    raise ValueError(msg)


def _regex(s, what):
    try:
        re.compile(s)
    except re.error as e:
        raise ValueError(f"{what}: not a valid regular expression ({e})")
    return s


def _keywords(v):
    """[[key, weight], …] in the order shown (pillar headings _pillarN_… included) → an ordered dict."""
    if not isinstance(v, list) or len(v) > 3000:
        raise ValueError("positive_keywords: expected a list of [keyword, weight] pairs")
    out = {}
    for item in v:
        if not (isinstance(item, list) and len(item) == 2 and isinstance(item[0], str)):
            raise ValueError("positive_keywords: every entry must be [keyword, weight]")
        k = item[0].strip()
        if not k or len(k) > 300 or "\n" in k:
            raise ValueError(f"positive_keywords: {k[:40]!r} is empty, too long or has a line break")
        if k in out:
            raise ValueError(f"positive_keywords: {k!r} appears twice (a keyword belongs to one pillar)")
        w = _num(item[1], f"positive_keywords[{k!r}] weight", -50, 50)
        if k.startswith("re:"):
            label, sep, rx = k[3:].partition("::")
            if not (sep and label.strip() and rx):
                raise ValueError(f"positive_keywords: {k!r} must look like re:<label>::<regex>")
            _regex(rx, f"positive_keywords[{label}]")
        out[k] = 0 if MARKER_RX.match(k) else w
    return out


def validate(upd, cfg):
    """STARTUP.html's fields → [(config path, value)], or ValueError listing every problem."""
    if not isinstance(upd, dict):
        raise ValueError("config must be a JSON object")
    errs, out = [], []

    def put(path, fn):
        try:
            out.append((path, fn()))
        except ValueError as e:
            errs.append(str(e))

    import catalog
    n_pillars = (len(upd["pillars"]) if isinstance(upd.get("pillars"), list)
                 else len(cfg.get("pillars") or []) if STARTER else len([k for k in catalog.PILLARS if k]))
    for k, v in upd.items():
        if k in STARTER_ONLY and not STARTER:
            errs.append(f"{k}: a Starter Edition setting, not used on this radar")
        elif k == "pillars":
            def pillars(v=v):
                names = _texts(v, "pillars", maxn=MAX_PILLARS, maxlen=120, dedupe=False)
                if len(set(n.lower() for n in names)) < len(names):
                    raise ValueError("pillars: two pillars have the same name")
                old = pillar_list(cfg)
                if old and not names:
                    raise ValueError("pillars: keep at least one pillar")
                if len(names) < len(old):  # v3.3.1: a saved pillar leaves through 🏺 Retire or 🗑 Delete only
                    raise ValueError("pillars: a saved pillar can't be removed by saving; use 🏺 Retire (keeps its papers "
                                     "as an antique) or 🗑 Delete in Step 3")
                return names
            put(PATHS[k], pillars)
        elif k == "pillar_short":
            def short(v=v):
                s = _texts(v, "pillar_short", maxn=MAX_PILLARS, maxlen=24, dedupe=False, allow_empty=True)
                if len(s) > n_pillars:
                    raise ValueError("pillar_short: more labels than pillars")
                while s and not s[-1]:
                    s.pop()
                return s
            put(PATHS[k], short)
        elif k == "positive_keywords":
            put(PATHS[k], lambda v=v: _keywords(v))
        elif k in ("negative_keywords", "key1_themes", "vip_authors"):
            put(PATHS[k], lambda v=v, k=k: _texts(v, k, maxlen=200))
        elif k == "negative_override":
            put(PATHS[k], lambda v=v: _regex(v.strip(), "negative_override") if isinstance(v, str) and "\n" not in v
                else _fail("negative_override: expected a one-line regular expression"))
        elif k in ("min_score", "vip_boost"):
            put(PATHS[k], lambda v=v, k=k: _num(v, k, 0, 1000 if k == "min_score" else 50))
        elif k == "anchors":
            def anchors(v=v):
                dois = _texts(v, "anchors", maxn=500, maxlen=200)
                bad = [d for d in dois if not DOI_RX.match(d)]
                if bad:
                    raise ValueError(f"anchors: not a DOI: {', '.join(bad[:3])}")
                return dois
            put(PATHS[k], anchors)
        elif k == "contact_email":
            put(PATHS[k], lambda v=v: v.strip() if isinstance(v, str) and (not v.strip() or EMAIL_RX.match(v.strip()))
                else _fail("contact_email: not an e-mail address"))
        elif k == "data_repo_dir":
            put(PATHS[k], lambda v=v: v.strip() if isinstance(v, str) and len(v) < 500 and not re.search(r"[\r\n\0]", v)
                else _fail("data_repo_dir: expected a folder path"))
        elif k == "catch_up_since":
            put(PATHS[k], lambda v=v: catch_up_date(v))
        elif k == "topic":  # v3.2.3: only the year bounds and pick counts; the rest of "topic" stays as it is
            if not isinstance(v, dict):
                errs.append("topic: expected an object")
                continue
            for kk, vv in v.items():
                if kk not in TOPIC_KEYS:
                    errs.append(f"topic.{kk}: not editable here")
                    continue
                lo, hi = TOPIC_KEYS[kk]

                def num(vv=vv, kk=kk, lo=lo, hi=hi):
                    if vv in (None, "") and kk == "min_year":
                        return 0
                    if isinstance(vv, bool) or not isinstance(vv, (int, float, str)):
                        return _fail(f"topic.{kk}: expected a number")
                    try:
                        n = int(str(vv).strip())
                    except ValueError:
                        return _fail(f"topic.{kk}: expected a whole number")
                    if kk == "min_year" and n <= 1900:
                        return 0
                    return n if lo <= n <= hi else _fail(f"topic.{kk}: {lo}–{hi}")
                put(["topic", kk], num)
            t = dict(topic_cfg(cfg), **{kk: vv for kk, vv in v.items() if kk in ("min_year", "recent_from_year")})
            try:
                if int(t.get("min_year") or 0) > 1900 and int(t["min_year"]) > int(t["recent_from_year"]):
                    errs.append("topic.min_year must not be after the classic / recent split year")
            except (TypeError, ValueError):
                pass
        elif k == "claude_mode":  # v3.4.0: claude.enabled is written as its mirror, so the two never contradict
            if v in CLAUDE_MODES:
                out += [(PATHS[k], v), (PATHS["claude_enabled"], v != "draft")]
            else:
                errs.append(f"claude_mode: one of {', '.join(CLAUDE_MODES)}")
        elif k == "schedule":
            if not isinstance(v, dict):
                errs.append("schedule: expected an object")
                continue
            for kk, vv in v.items():
                if kk in ("auto_update_local", "auto_upload_repo"):
                    put(["schedule", kk], lambda vv=vv, kk=kk: _bool(vv, f"schedule.{kk}"))
                elif kk in ("update_time", "upload_time"):
                    put(["schedule", kk], lambda vv=vv, kk=kk: vv.strip() if isinstance(vv, str) and TIME_RX.match(vv.strip())
                        else _fail(f"schedule.{kk}: a time like 07:00 (24 h)"))
                else:
                    errs.append(f"schedule.{kk}: not editable here")
        elif k == "data_repo":
            if not isinstance(v, dict):
                errs.append("data_repo: expected an object")
                continue
            for kk, vv in v.items():
                if kk == "remote_url":
                    def remote(vv=vv):
                        import data_repo
                        if not isinstance(vv, str) or not vv.strip():
                            return ""
                        data_repo.repo_url(vv)  # ValueError for anything but owner/name, a clean URL or a folder
                        return vv.strip()
                    put(["data_repo", kk], remote)
                elif kk == "read_repos":
                    def reads(vv=vv):
                        import data_repo
                        if not isinstance(vv, list) or len(vv) > 20:
                            return _fail("data_repo.read_repos: expected a list of at most 20 repos")
                        out = []
                        for x in vv:  # "owner/name" (isolated) or {"repo", "merge_corpus", "force_merge"} (v3.0.4)
                            obj = isinstance(x, dict)
                            s = x.get("repo") if obj else x
                            if not isinstance(s, str) or not s.strip() or len(s) > 400 or re.search(r"[\r\n\0]", s) \
                                    or (obj and not set(x) <= {"repo", "merge_corpus", "force_merge"}):
                                return _fail("data_repo.read_repos: each entry is owner/name, a URL or a folder, or "
                                             '{"repo": …, "merge_corpus": true|false}')
                            data_repo.repo_url(s.strip())
                            m = obj and _bool(x.get("merge_corpus", False), "data_repo.read_repos.merge_corpus")
                            f = obj and _bool(x.get("force_merge", False), "data_repo.read_repos.force_merge")
                            out.append({"repo": s.strip(), "merge_corpus": True, **({"force_merge": True} if f else {})}
                                       if m else s.strip())
                        return out
                    put(["data_repo", kk], reads)
                elif kk == "peer_id":
                    import store as store_mod
                    put(["data_repo", kk], lambda vv=vv: vv.strip() if isinstance(vv, str) and (
                        not vv.strip() or store_mod.PEER_ID_RX.match(vv.strip())) else _fail(
                            "data_repo.peer_id: letters, digits, '.', '_' or '-' (≤ 39), starting with a letter or digit"))
                elif kk == "git_name":  # v3.4.3: the name on the data-repo commits
                    put(["data_repo", kk], lambda vv=vv: vv.strip() if isinstance(vv, str) and len(vv.strip()) <= 80
                        and not re.search(r"[<>\r\n\0]", vv) else _fail("data_repo.git_name: up to 80 characters, no < >"))
                elif kk == "git_email":  # v3.4.3: the e-mail on the data-repo commits (GitHub links commits by it)
                    def gmail(vv=vv):
                        import data_repo
                        if not isinstance(vv, str):
                            return _fail("data_repo.git_email: expected text")
                        if vv.strip() and not data_repo.EMAIL_RX.match(vv.strip()):
                            return _fail("data_repo.git_email: an e-mail address like 12345+you@users.noreply.github.com")
                        return vv.strip()
                    put(["data_repo", kk], gmail)
                elif kk in DATA_REPO_KEYS:
                    put(["data_repo", kk], lambda vv=vv, kk=kk: _bool(vv, f"data_repo.{kk}"))
                else:
                    errs.append(f"data_repo.{kk}: not editable here")
        elif k == "arxiv":
            if not isinstance(v, dict):
                errs.append("arxiv: expected an object")
                continue
            for kk, vv in v.items():
                if kk in ("enabled", "share"):
                    put(["arxiv", kk], lambda vv=vv, kk=kk: _bool(vv, f"arxiv.{kk}"))
                elif kk in ("queries", "exclude_any"):
                    put(["arxiv", kk], lambda vv=vv, kk=kk: _texts(vv, f"arxiv.{kk}", maxn=50, maxlen=500))
                elif kk == "categories":
                    def cats(vv=vv):
                        c = _texts(vv, "arxiv.categories", maxn=40, maxlen=30)
                        bad = [x for x in c if not ARXIV_CAT_RX.match(x)]
                        if bad:
                            raise ValueError(f"arxiv.categories: not an arXiv category: {', '.join(bad[:3])}")
                        return c
                    put(["arxiv", kk], cats)
                elif kk == "must_all":
                    def groups(vv=vv):
                        if not isinstance(vv, list) or len(vv) > 10:
                            raise ValueError("arxiv.must_all: expected up to 10 groups of terms")
                        g = [_texts(x, "arxiv.must_all group", maxn=100, maxlen=100) for x in vv]
                        return [x for x in g if x]
                    put(["arxiv", kk], groups)
                else:
                    errs.append(f"arxiv.{kk}: not editable here")
        elif k == "ai4ic":  # v3.5.0 🤖 AI4IC board (v3.5.3: in the Starter Edition too)
            if not isinstance(v, dict):
                errs.append("ai4ic: expected an object")
                continue
            for kk, vv in v.items():
                if kk in ("enabled", "exclude_digital"):
                    put(["ai4ic", kk], lambda vv=vv, kk=kk: _bool(vv, f"ai4ic.{kk}"))
                elif kk in AI4IC_INTS:
                    lo, hi = AI4IC_INTS[kk]
                    put(["ai4ic", kk], lambda vv=vv, kk=kk, lo=lo, hi=hi: int(vv) if isinstance(vv, (int, float))
                        and not isinstance(vv, bool) and lo <= int(vv) <= hi and int(vv) == vv
                        else _fail(f"ai4ic.{kk}: a whole number from {lo} to {hi}"))
                elif kk == "takeaway_target":
                    put(["ai4ic", kk], lambda vv=vv: vv.strip() if isinstance(vv, str) and len(vv.strip()) <= 600
                        and not re.search(r"[\0\r]", vv) else _fail("ai4ic.takeaway_target: text up to 600 characters"))
                elif kk == "categories":
                    def ai_cats(vv=vv):
                        c = _texts(vv, "ai4ic.categories", maxn=20, maxlen=30)
                        bad = [x for x in c if not ARXIV_CAT_RX.match(x)]
                        if bad:
                            raise ValueError(f"ai4ic.categories: not an arXiv category: {', '.join(bad[:3])}")
                        return c
                    put(["ai4ic", "arxiv", "categories"], ai_cats)
                elif kk == "tracks":  # v3.6.0 Engineering Focus Tracks
                    put(["ai4ic", kk], lambda vv=vv: _ai4ic_tracks(vv))
                elif kk == "custom_keywords":
                    put(["ai4ic", kk], lambda vv=vv: _ai4ic_custom(vv))
                elif kk == "vip_authors":
                    put(["ai4ic", kk], lambda vv=vv: _texts(vv, "ai4ic.vip_authors", maxn=100, maxlen=80))
                elif kk == "anchors":
                    put(["ai4ic", kk], lambda vv=vv: _ai4ic_anchors(vv))
                else:
                    errs.append(f"ai4ic.{kk}: not editable here")
        elif k == "venues":  # v3.3.0: the whole list, every entry through venues.check_venue (regex guard included)
            import venues as venue_rules
            put(PATHS[k], lambda v=v: venue_rules.check_venues(v, cfg.get("venues")))
        elif k == "flagship_venues":
            import venues as venue_rules
            vlist = upd["venues"] if isinstance(upd.get("venues"), list) else cfg.get("venues")
            put(PATHS[k], lambda v=v, vlist=vlist: venue_rules.check_flagships(v, vlist))
        elif k == "claude_enabled":  # legacy v3.3.3 page: false = 🧮 Draft, true = back to the default mode
            if "claude_mode" in upd:
                continue
            try:
                on = _bool(v, "claude_enabled")
            except ValueError as e:
                errs.append(str(e))
                continue
            import drafter
            cur = drafter.effective_mode(cfg)
            m = "draft" if not on else (cur if cur != "draft" else drafter.DEFAULTS["mode"])
            out += [(PATHS["claude_mode"], m), (PATHS[k], on)]
        elif k == "domain_preset":
            import presets
            put(PATHS[k], lambda v=v: v if v in presets.PRESETS else _fail(
                f"domain_preset: one of {', '.join(presets.PRESETS)}"))
        elif k == "apply_preset":  # {"key": …, "replace_venues": bool} → domain_preset + evidence cues (+ venues)
            import presets
            try:
                out.extend(presets.apply_changes((v or {}).get("key"), cfg, bool((v or {}).get("replace_venues"))))
            except (ValueError, AttributeError) as e:
                errs.append(f"apply_preset: {e}")
        elif k == "deployment":
            put(PATHS[k], lambda v=v: v if v in DEPLOYMENTS else _fail(
                "deployment: local or mesh_lan (🏢 enterprise needs coffee, not a config key)"))
        elif k == "sync_hosts":
            def hosts(v=v):
                h = _texts(v, "sync_server.hosts", maxn=10, maxlen=100)
                bad = [x for x in h if not HOST_RX.match(x)]
                if bad:
                    raise ValueError(f"sync_server.hosts: not a host name or IP address: {', '.join(bad[:3])}")
                return h
            put(PATHS[k], hosts)
        else:
            errs.append(f"{k}: not an editable setting")
    if isinstance(upd.get("venues"), list) and "flagship_venues" not in upd:  # a removed venue is no flagship
        shorts = {x.get("short") for x in upd["venues"] if isinstance(x, dict)}
        fl = list((cfg.get("catch_up") or {}).get("flagship_venues") or [])
        if any(f not in shorts for f in fl):
            out.append((PATHS["flagship_venues"], [f for f in fl if f in shorts]))
    if errs:
        raise ValueError("; ".join(errs))
    return out


MISSING = object()


def _get(obj, path):
    for k in path:
        if not isinstance(obj, dict) or k not in obj:
            return MISSING
        obj = obj[k]
    return obj


def _set(obj, path, value):
    for k in path[:-1]:
        obj = obj.setdefault(k, {})
    obj[path[-1]] = value


def _same(a, b):
    """Equal including the order of dict keys (moving a keyword to another pillar heading is a change)."""
    return a is not MISSING and json.dumps(a, ensure_ascii=False) == json.dumps(b, ensure_ascii=False)


def _dump_style(raw, text):
    """(indent, ensure_ascii) when the file is exactly json.dumps output (a fresh Starter config.json), else None."""
    t = text.replace("\r\n", "\n")
    for indent in (4, 2):
        for ea in (True, False):
            s = json.dumps(raw, indent=indent, ensure_ascii=ea)
            if t in (s, s + "\n"):
                return indent, ea
    return None


_WS = re.compile(r"\s*")


def _members(text, start):
    """The members of the JSON object whose '{' is at `start`: [(key, key_start, value_start, value_end)], close."""
    dec, out = json.JSONDecoder(), []
    i = _WS.match(text, start + 1).end()
    if text[i] == "}":
        return out, i
    while True:
        ks = i
        key, i = dec.raw_decode(text, i)
        i = _WS.match(text, i).end()
        if text[i] != ":":
            raise ValueError("config.json: unexpected layout")
        vs = _WS.match(text, i + 1).end()
        _, ve = dec.raw_decode(text, vs)
        out.append((key, ks, vs, ve))
        i = _WS.match(text, ve).end()
        if text[i] == ",":
            i = _WS.match(text, i + 1).end()
            continue
        if text[i] != "}":
            raise ValueError("config.json: unexpected layout")
        return out, i


def _items(text, start):
    """The values of the JSON array whose '[' is at `start`: [(value, value_start, value_end)]."""
    dec, out = json.JSONDecoder(), []
    i = _WS.match(text, start + 1).end()
    if text[i] == "]":
        return out
    while True:
        s0 = i
        val, i = dec.raw_decode(text, i)
        out.append((val, s0, i))
        i = _WS.match(text, i).end()
        if text[i] != ",":
            return out
        i = _WS.match(text, i + 1).end()


def _fmt_items(text, vs, value, indent):
    """v3.3.0: a list of objects (venues) with every item that didn't change kept exactly as it was written, so a
    hand-aligned layout survives adding or removing one venue; new items go on one line each."""
    old = _items(text, vs)
    keep = {}
    for val, s0, e in old:
        keep.setdefault(json.dumps(val, ensure_ascii=False), text[s0:e])
    inner = " " * _col(text, old[0][1]) if old and text.rfind("\n", 0, old[0][1]) > vs else indent + "  "
    parts = [keep.get(json.dumps(x, ensure_ascii=False)) or json.dumps(x, ensure_ascii=False) for x in value]
    return "[\n" + ",\n".join(inner + x for x in parts) + "\n" + indent + "]"


def _col(text, pos):
    return pos - (text.rfind("\n", 0, pos) + 1)


def _lines(tokens, width):
    """tokens joined by ', ' into lines of at most `width` characters."""
    lines, cur = [], ""
    for t in tokens:
        if cur and len(cur) + 2 + len(t) > width:
            lines.append(cur)
            cur = ""
        cur = f"{cur}, {t}" if cur else t
    return lines + [cur] if cur else lines


def _fmt(value, indent, col, width=118):
    """A JSON value laid out like the hand-written config.json: short values on one line, long lists wrapped,
    positive_keywords as one paragraph per pillar heading (_pillarN_… on its own line)."""
    dumps = lambda x: json.dumps(x, ensure_ascii=False)
    one, inner = dumps(value), indent + "  "
    avail = max(width - len(inner), 40)
    if isinstance(value, dict) and value:
        marked = any(MARKER_RX.match(k) for k in value)
        if col + len(one) <= width and not marked:
            return one
        paras, cur = [], []
        for k, v in value.items():
            if MARKER_RX.match(k) and cur:
                paras.append(cur)
                cur = []
            cur.append((k, f"{dumps(k)}: {dumps(v)}"))
        paras.append(cur)
        out = []
        for n, para in enumerate(paras):
            head = [para[0][1]] if MARKER_RX.match(para[0][0]) else []
            out += ([""] if n else []) + head + _lines([t for _, t in para[len(head):]], avail)
        last = max(i for i, ln in enumerate(out) if ln)
        body = "\n".join(inner + ln + ("," if i != last else "") if ln else "" for i, ln in enumerate(out))
        return "{\n" + body + "\n" + indent + "}"
    if isinstance(value, list) and value and col + len(one) > width:
        body = ",\n".join(inner + ln for ln in _lines([dumps(x) for x in value], avail))
        return "[\n" + body + "\n" + indent + "]"
    return one


def _paragraphs(items):
    """[(key, value)] split at the pillar headings: each _pillarN_… key starts a new paragraph."""
    out = []
    for k, v in items:
        if MARKER_RX.match(k) or not out:
            out.append([])
        out[-1].append((k, v))
    return out


def _fmt_paragraphs(text, vs, value, indent):
    """positive_keywords with every paragraph (pillar heading + its keywords) that didn't change kept exactly as
    it was written, so adding one keyword shows up as a change to that pillar only."""
    members, _ = _members(text, vs)
    old = {}
    for para in _paragraphs([(k, (ks, s, e)) for k, ks, s, e in members]):
        sig = json.dumps([(k, json.loads(text[s:e])) for k, (_, s, e) in para], ensure_ascii=False)
        old.setdefault(sig, text[para[0][1][0]:para[-1][1][2]])
    inner = indent + "  "
    blocks = []
    for para in _paragraphs(list(value.items())):
        sig = json.dumps(para, ensure_ascii=False)
        if sig in old:
            blocks.append(old[sig])
            continue
        toks = [f"{json.dumps(k, ensure_ascii=False)}: {json.dumps(v, ensure_ascii=False)}" for k, v in para]
        head = toks[:1] if MARKER_RX.match(para[0][0]) else []
        lines = head + _lines(toks[len(head):], max(118 - len(inner), 40))
        blocks.append((",\n" + inner).join(lines))
    return "{\n" + inner + (",\n\n" + inner).join(blocks) + "\n" + indent + "}"


def patch_text(text, path, value):
    """config.json text with the value at `path` replaced (or the member added), everything else byte for byte."""
    m = re.search(r"\{", text)
    start = m.start()
    for depth, key in enumerate(path):
        members, close = _members(text, start)
        hit = next((x for x in members if x[0] == key), None)
        if hit is None:
            sub = value
            for k in reversed(path[depth + 1:]):
                sub = {k: sub}
            if members:
                ks, ve = members[-1][1], members[-1][3]
                indent = " " * _col(text, ks)
                if text.rfind("\n", 0, ks) < start:  # all members on the '{' line: next one on a new line
                    indent = " " * (_col(text, start) + 2)
                ins = f",\n{indent}{json.dumps(key, ensure_ascii=False)}: {_fmt(sub, indent, len(indent) + len(key) + 4)}"
                return text[:ve] + ins + text[ve:]
            indent = " " * (_col(text, start) + 2)
            ins = f"\n{indent}{json.dumps(key, ensure_ascii=False)}: {_fmt(sub, indent, len(indent) + len(key) + 4)}\n" \
                  + " " * _col(text, start)
            return text[:start + 1] + ins + text[close:]
        _, ks, vs, ve = hit
        if depth == len(path) - 1:
            indent = " " * _col(text, ks)
            if isinstance(value, dict) and value and text[vs] == "{" and any(MARKER_RX.match(k) for k in value):
                return text[:vs] + _fmt_paragraphs(text, vs, value, indent) + text[ve:]
            if isinstance(value, list) and value and all(isinstance(x, dict) for x in value) and text[vs] == "[":
                return text[:vs] + _fmt_items(text, vs, value, indent) + text[ve:]
            return text[:vs] + _fmt(value, indent, _col(text, vs)) + text[ve:]
        if text[vs] != "{":
            raise ValueError(f"config.json: {'.'.join(path[:depth + 1])} is not an object")
        start = vs


def write_config(changes, cfg=None):
    """Write [(path, value)] into config.json; returns the dotted paths that really changed. Only those values are
    rewritten (a json.dumps-formatted file is re-dumped in its own style), so unknown keys, comments-as-keys and a
    hand-made layout survive. The previous file goes to _system/config.backup.json."""
    with open(CONFIG, encoding="utf-8", newline="") as fh:
        text = fh.read()
    raw = json.loads(text)
    todo = [(p, v) for p, v in changes if not _same(_get(raw, p), v)]
    if not todo:
        return []
    for p, v in todo:  # v3.3.0: a venue list is checked again here, whoever asked for the write
        if p == ["venues"]:
            import venues as venue_rules
            venue_rules.check_venues(v, raw.get("venues"))
    crlf = "\r\n" in text
    style = _dump_style(raw, text)
    if style:
        for p, v in todo:
            _set(raw, p, v)
        new = json.dumps(raw, indent=style[0], ensure_ascii=style[1]) + "\n"
    else:
        new = text.replace("\r\n", "\n")
        for p, v in todo:
            new = patch_text(new, p, v)
    check = json.loads(new)
    if any(not _same(_get(check, p), v) for p, v in todo):
        raise RuntimeError("config.json not written: the edited file did not read back the same")
    if crlf:
        new = new.replace("\r\n", "\n").replace("\n", "\r\n")
    try:
        import curation
        with open(curation.system_dir(cfg or load_cfg()) / "config.backup.json", "w", encoding="utf-8", newline="") as fh:
            fh.write(text)
    except Exception:
        pass
    tmp = CONFIG.with_name("config.json.tmp")
    with open(tmp, "w", encoding="utf-8", newline="") as fh:
        fh.write(new)
    os.replace(tmp, CONFIG)
    return [".".join(p) for p, _ in todo]


# ---------- read-only status (booleans only for secrets) ----------

def _ro(path):
    """Read-only, and patient while a run or a click writes (the store is never created or locked by the page)."""
    return sqlite3.connect(f"file:{urllib.parse.quote(Path(path).as_posix(), safe='/:')}?mode=ro", uri=True, timeout=10)


def store_status(cfg):
    sp = HERE / cfg["paths"]["store_file"]
    out = {"file": sp.name, "exists": sp.exists(), "papers": 0, "by_status": {}, "candidates": 0, "external": 0,
           "selected": 0, "cited": 0, "notes": 0, "anchors": {}}
    if not sp.exists():
        return out
    c = _ro(sp)
    try:
        if not c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='papers'").fetchone():
            return out
        by = dict(c.execute("SELECT COALESCE(status,'?'), COUNT(*) FROM papers GROUP BY status").fetchall())
        cols = {r[1] for r in c.execute("PRAGMA table_info(papers)")}
        out.update(papers=sum(by.values()), by_status=by, candidates=by.get("candidate", 0),
                   external=by.get("external", 0) + by.get("external_ro", 0))
        one = lambda sql: c.execute(sql).fetchone()[0]
        if "user_mark" in cols:
            out["selected"] = one("SELECT COUNT(*) FROM papers WHERE user_mark='selected'")
        if "cited" in cols:
            out["cited"] = one("SELECT COUNT(*) FROM papers WHERE cited=1")
        if "user_note" in cols:
            out["notes"] = one("SELECT COUNT(*) FROM papers WHERE TRIM(COALESCE(user_note,''))<>''")
        if {"user_mark", "cited", "pin"} <= cols:  # the taste model's training examples (scorer.py)
            import scorer
            na = f"AND {scorer.NOT_AI}" if "grp" in cols else ""  # v3.6.0: AI4IC marks train their own model
            out["taste_pos"] = one(f"SELECT COUNT(*) FROM papers WHERE ({scorer.POS_SQL}) {na}")
            out["taste_neg"] = one(f"SELECT COUNT(*) FROM papers WHERE ({scorer.NEG_SQL}) {na}")
            out["taste_implicit"] = one(f"SELECT COUNT(*) FROM papers WHERE ({scorer.IMPLICIT_SQL}) {na}")
            if "grp" in cols:  # v3.6.0 🤖 AI4IC: board, pins, pool and its own taste examples
                ai = scorer.AI
                out["ai4ic"] = {"board": one(f"SELECT COUNT(*) FROM papers WHERE {ai} AND status IN ('candidate','reported') "
                                             "AND COALESCE(user_mark,'normal')='normal' AND COALESCE(cited,0)=0"),
                                "pinned": one(f"SELECT COUNT(*) FROM papers WHERE {ai} AND pin IS NOT NULL"),
                                "pool": one(f"SELECT COUNT(*) FROM papers WHERE {ai} AND status='pool'"),
                                "taste_pos": one(f"SELECT COUNT(*) FROM papers WHERE ({scorer.POS_SQL}) AND {ai}"),
                                "taste_neg": one(f"SELECT COUNT(*) FROM papers WHERE ({scorer.NEG_SQL}) AND {ai}"),
                                "taste_implicit": one(f"SELECT COUNT(*) FROM papers WHERE ({scorer.IMPLICIT_SQL}) AND {ai}"),
                                "anchors": {}}
                import ai4ic
                try:  # v3.8.1: Step 6's live board preview (each paper's keyword matches; the page adds the weights)
                    out["ai4ic"]["preview"] = ai4ic.preview(cfg, [dict(zip(("title", "abstract", "score"), r))
                                                                  for r in c.execute(ai4ic.PREVIEW_SQL)])
                except Exception:
                    out["ai4ic"]["preview"] = {}
                ads = ai4ic.anchors_of(cfg)
                if ads:
                    q = f"SELECT doi, title, venue, published, pin FROM papers WHERE lower(doi) IN ({','.join('?' * len(ads))})"
                    for d, t, v, pub, pn in c.execute(q, ads):
                        out["ai4ic"]["anchors"][str(d).lower()] = {"title": t, "venue": v, "year": (pub or "")[:4], "pin": pn}
        out["fts"] = bool(c.execute("SELECT 1 FROM sqlite_master WHERE name='papers_fts'").fetchone())
        dois = [str(d).lower() for d in cfg.get("anchors") or []]
        if dois:
            pin = "pin" if "pin" in cols else "NULL"
            q = f"SELECT doi, title, venue, published, {pin} FROM papers WHERE lower(doi) IN ({','.join('?' * len(dois))})"
            for d, t, v, pub, p in c.execute(q, dois):
                out["anchors"][str(d).lower()] = {"title": t, "venue": v, "year": (pub or "")[:4], "pin": p}
    finally:
        c.close()
    return out


def data_repo_status(cfg):
    import data_repo
    import store as store_mod
    repo = data_repo.repo_dir(cfg)
    out = {"dir": str(repo), "custom_dir": bool((cfg.get("paths") or {}).get("data_repo_dir")), "connected": False,
           "reason": "", "papers": 0, "missing_here": None, "commit": None, "peers": [], "me": "",
           "default_dir": str(HERE.parent / data_repo.REMOTE_MARK)}
    try:
        why = data_repo.check_clone(repo, cfg)
    except RuntimeError as e:
        why = str(e)
    out["reason"], out["connected"] = why or "", not why
    root = Path(cfg["paths"]["onedrive_root"])
    seen = {}
    if not why:
        out["me"] = data_repo.peer_id(cfg, repo)
        r = data_repo._git(repo, "log", "-1", "--format=%h%x09%cI%x09%s", check=False)
        parts = r.stdout.strip().split("\t", 2)
        if len(parts) == 3:
            out["commit"] = {"hash": parts[0], "date": parts[1], "subject": parts[2][:160]}
        db = repo / data_repo.DB_NAME
        if db.exists():
            out["papers"] = data_repo._count(db)
            sp = HERE / cfg["paths"]["store_file"]
            if sp.exists():
                c = _ro(sp)
                try:
                    c.execute("ATTACH DATABASE ? AS s",
                              (f"file:{urllib.parse.quote(db.as_posix(), safe='/:')}?mode=ro",))
                    out["missing_here"] = c.execute("SELECT COUNT(*) FROM s.papers WHERE lower(doi) NOT IN "
                                                    "(SELECT lower(doi) FROM main.papers)").fetchone()[0]
                except sqlite3.Error:
                    pass
                finally:
                    c.close()
        for f in sorted((repo / data_repo.PEERS_DIR).glob("*.json")):
            if not store_mod.PEER_ID_RX.match(f.stem):
                continue
            try:
                ov = json.loads(f.read_text(encoding="utf-8"))
                rows = ov.get("rows") or {}
                seen[f.stem] = {"id": f.stem, "rows": len(rows), "updated": str(ov.get("updated") or "")[:19],
                                "pillars": [str(x)[:80] for x in (ov.get("pillars") or [])][:MAX_PILLARS],
                                "me": f.stem == out["me"],
                                "selected": sum(1 for r in rows.values() if r.get("user_mark") == "selected"),
                                "cited": sum(1 for r in rows.values() if r.get("cited"))}
            except (OSError, ValueError, AttributeError):
                continue
    else:
        out["me"] = data_repo.peer_id(cfg, None)
    try:  # v3.4.3: who the sync commits are signed as
        out["identity"] = data_repo.git_identity(cfg, None if why else repo)
    except Exception:
        out["identity"] = None
    for f in sorted((root / "Peers").glob("DASHBOARD_*.html")) if (root / "Peers").exists() else []:
        pid = f.stem[len("DASHBOARD_"):]
        seen.setdefault(pid, {"id": pid, "rows": None, "updated": "", "pillars": [], "me": False})
    for p in seen.values():
        page = root / "Peers" / f"DASHBOARD_{p['id']}.html"
        p["href"] = f"Peers/DASHBOARD_{p['id']}.html" if page.exists() else None
    out["peers"] = sorted(seen.values(), key=lambda p: (not p["me"], p["id"].lower()))
    dcfg = cfg.get("data_repo") or {}
    out["remote_url"] = dcfg.get("remote_url") or (_origin_of(repo) if not why else "")
    out["read_repos"] = []
    store_path = HERE / cfg["paths"]["store_file"]
    for e in data_repo.read_repo_entries(cfg):  # v3.0.4: Domain Similarity Check and mode per repo (no network)
        spec = e["spec"]
        try:
            d = data_repo.read_repo_dir(cfg, spec)
            ready = (d / data_repo.DB_NAME).exists()
            sim = data_repo.similarity(cfg, d, store_path) if ready else None
            out["read_repos"].append({"spec": spec, "label": data_repo.repo_label(spec), "dir": str(d), "ready": ready,
                                      "papers": data_repo._count(d / data_repo.DB_NAME), "merge": e["merge"],
                                      "force": e["force"], "sim": sim,
                                      "mode": data_repo.repo_mode(e, sim) if ready else "isolated"})
        except Exception as err:
            out["read_repos"].append({"spec": spec, "label": spec, "dir": "", "ready": False, "papers": 0,
                                      "error": str(err), "merge": e["merge"], "force": e["force"], "sim": None,
                                      "mode": "isolated"})
    return out


def _origin_of(repo):
    import data_repo
    return data_repo._git(repo, "remote", "get-url", "origin", check=False).stdout.strip()


def claude_enabled(cfg):
    """config.json claude.enabled (v3.3.3; since v3.4.0 the mirror of claude.mode != draft): false = 🧮 Draft (every run behaves as --no-claude) even with the
    Claude CLI installed; true / missing = 🤖 Auto (Claude when the CLI is there)."""
    return (cfg.get("claude") or {}).get("enabled", True) is not False


def claude_on(cfg):
    """The CLI is there, Claude is not switched off (v3.3.3 claude.enabled) and the mode is not 🧮 Draft (v3.4.0):
    otherwise plan() adds --no-claude, which briefing.py treats as Draft."""
    return has_claude(cfg) and claude_enabled(cfg) and claude_mode_cfg(cfg) != "draft"


# ---------- v3.3.3: 🔑 Set / Update Key (write-only) ----------
ENV_KEYS = ("IEEE_API_KEY",)
ENV_VALUE_RX = re.compile(r"^[A-Za-z0-9._-]{8,200}$")


def key_store():
    """Where a key set from the page is kept: the Windows user environment (what `setx` / the PowerShell command
    write, read by every new process and scheduled task), else .env next to briefing.py (fetcher.load_local_env).
    PAPER_RADAR_KEY_STORE=dotenv forces .env."""
    if os.environ.get("PAPER_RADAR_KEY_STORE") == "dotenv" or os.name != "nt":
        return "dotenv"
    return "user_env"


def _dotenv_set(name, value):
    """Change only the NAME=… line of .env (add it, or drop it when value is None); every other line stays byte for byte."""
    p = HERE / ".env"
    lines = p.read_bytes().decode("utf-8").splitlines(keepends=True) if p.exists() else []  # bytes: CRLF kept
    out, done = [], False
    for ln in lines:
        if re.match(rf"^\s*(export\s+)?{re.escape(name)}\s*=", ln):
            if value is not None and not done:
                out.append(f"{name}={value}" + ("\r\n" if ln.endswith("\r\n") else "\n" if ln.endswith("\n") else ""))
            done = True
            continue
        out.append(ln)
    if value is not None and not done:
        if out and not out[-1].endswith("\n"):
            out[-1] += "\n"
        out.append(f"{name}={value}\n")
    if not out and not p.exists():
        return
    tmp = p.with_name(".env.tmp")
    tmp.write_text("".join(out), encoding="utf-8", newline="")
    try:
        os.chmod(tmp, 0o600)
    except OSError:
        pass
    os.replace(tmp, p)


def _user_env_set(name, value):
    """HKCU\\Environment\\NAME (None removes it), then the 'environment changed' broadcast for new programs."""
    import winreg
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment", 0, winreg.KEY_SET_VALUE) as k:
        if value is None:
            try:
                winreg.DeleteValue(k, name)
            except FileNotFoundError:
                pass
        else:
            winreg.SetValueEx(k, name, 0, winreg.REG_SZ, value)
    try:
        import ctypes
        res = ctypes.c_ulong()
        ctypes.windll.user32.SendMessageTimeoutW(0xFFFF, 0x001A, 0, "Environment", 0x0002, 2000, ctypes.byref(res))
    except Exception:
        pass


def set_env_key(req):
    """POST /api/set_env_key: store or clear one key. The value is never returned, logged or put in config.json."""
    name = req.get("name") or "IEEE_API_KEY"
    if name not in ENV_KEYS:
        raise ValueError(f"set_env_key: only {', '.join(ENV_KEYS)}")
    clear = req.get("clear") is True
    value = None
    if not clear:
        value = req.get("value")
        value = value.strip() if isinstance(value, str) else ""
        if not ENV_VALUE_RX.match(value):
            raise ValueError("that doesn't look like an API key (8–200 letters, digits, '.', '_' or '-'): nothing was saved")
    where = key_store()
    if where == "user_env":
        _user_env_set(name, value)
        if clear:
            _dotenv_set(name, None)  # a cleared key leaves no copy behind
    else:
        _dotenv_set(name, value)
    if clear:
        os.environ.pop(name, None)
    else:
        os.environ[name] = value
    return {"ok": True, "name": name, "set": not clear,
            "stored_in": "your Windows user environment (HKCU\\Environment)" if where == "user_env" else ".env next to briefing.py",
            "has_ieee_key": bool(os.environ.get("IEEE_API_KEY", "").strip())}


def has_claude(cfg):
    return shutil.which((cfg.get("claude") or {}).get("command") or "claude") is not None


def claude_mode_cfg(cfg):
    """config.json claude.mode (v3.4.0): draft | hybrid | full, resolved by drafter.effective_mode (the legacy
    claude.enabled = false is draft)."""
    import drafter
    return drafter.effective_mode(cfg)


def claude_health_status(cfg):
    """v3.5.1: the 🟡 'AI login expired' view from meta['claude_health'] (read only): state, since, queued fallback
    drafts, mode and one boolean (CLAUDE_CODE_OAUTH_TOKEN set in the radar server's environment). No token is read."""
    import claude_health
    h, n = None, 0
    sp = HERE / cfg["paths"]["store_file"]
    if sp.exists():
        try:
            c = _ro(sp)
            try:
                r = c.execute("SELECT value FROM meta WHERE key='claude_health'").fetchone()
                h = json.loads(r[0]) if r and r[0] else None
                n = c.execute(claude_health.FALLBACK_SQL).fetchone()[0]
            finally:
                c.close()
        except (sqlite3.Error, ValueError):
            pass
    return claude_health.view(h, claude_mode_cfg(cfg), n, has_claude(cfg))


def digest_status(cfg):
    """The 🔑 Claude AI line: mode, and the last 7 days of meta['digest_ledger'] (drafts final at 0 tokens, audited
    papers, full digests, estimated tokens). Read only."""
    from datetime import date, timedelta
    out = {"mode": claude_mode_cfg(cfg), "days": 0, "draft": 0, "audit": 0, "full": 0, "tok_audit": 0, "tok_full": 0}
    sp = HERE / cfg["paths"]["store_file"]
    if not sp.exists():
        return out
    try:
        c = _ro(sp)
        try:
            r = c.execute("SELECT value FROM meta WHERE key='digest_ledger'").fetchone()
        finally:
            c.close()
        led = json.loads(r[0]) if r and r[0] else {}
    except (sqlite3.Error, ValueError):
        return out
    since = (date.today() - timedelta(days=6)).isoformat()
    for day, d in led.items():
        if day >= since:
            out["days"] += 1
            for k in ("draft", "audit", "full"):
                out[k] += d.get(k, 0)
            out["tok_audit"] += d.get("audit_tok_in", 0) + d.get("audit_tok_out", 0)
            out["tok_full"] += d.get("full_tok_in", 0) + d.get("full_tok_out", 0)
    return out


def status(cfg):
    import fetcher
    try:
        st = store_status(cfg)
    except sqlite3.Error as e:
        st = {"file": cfg["paths"]["store_file"], "exists": True, "papers": 0, "by_status": {}, "candidates": 0,
              "external": 0, "selected": 0, "cited": 0, "notes": 0, "anchors": {}, "error": str(e)}
    pk = cfg.get("positive_keywords") or {}
    n_kw = sum(1 for k, w in pk.items() if not k.startswith("_") and w)
    ready = fetcher.pillars_ready(cfg) if hasattr(fetcher, "pillars_ready") else bool(n_kw)
    try:
        dr = data_repo_status(cfg)
    except Exception as e:  # never let the status page fail on the optional repo
        dr = {"dir": "", "connected": False, "reason": f"status not available: {e}", "papers": 0, "peers": [],
              "me": "", "commit": None, "missing_here": None, "custom_dir": False, "default_dir": ""}
    import catalog
    return {"edition": "starter" if STARTER else "radar", "generated": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "store": st, "pillars": {"count": len([k for k in catalog.PILLARS if k]), "ready": bool(ready),
                                     "keywords": n_kw, "papers": _pillar_papers(cfg)},
            "env": {"has_ieee_key": bool(os.environ.get("IEEE_API_KEY", "").strip()), "has_claude": has_claude(cfg), "claude_enabled": claude_enabled(cfg),
                    "claude_command": (cfg.get("claude") or {}).get("command") or "claude",
                    "plan_model": str((cfg.get("claude") or {}).get("plan_model") or "sonnet"),  # v3.4.4: ✨ topic planner
                    "digests": digest_status(cfg),  # v3.4.0: 🧮 / 🔍 / 🤖 mode and the last 7 days
                    "claude_health": claude_health_status(cfg),  # v3.5.1: 🟡 sign-in expired + fallback drafts
                    "has_git": shutil.which("git") is not None,
                    "contact_email_set": bool(EMAIL_RX.match((cfg.get("contact_email") or "").strip()))},
            "data_repo": dr,
            "topics": _topic_status(cfg),
            "taste": _taste_status(cfg, st),
            "deploy": deploy_status(cfg),
            "schedule": {"tasks": [{k: t[k] for k in ("slot", "name", "enabled", "time", "daily")} for t in schedule_tasks(cfg)],
                         "os": "windows" if os.name == "nt" else "cron"},
            "sharing": {"selected": st["selected"], "cited": st["cited"], "notes": st["notes"],
                        "share_curation": share_tags_on(cfg), "share_tags": share_tags_on(cfg),
                        "share_notes": (cfg.get("data_repo") or {}).get("share_notes", True) is not False}}


def _topic_status(cfg):
    """v3.0.6, STARTUP.html → 🔎 Topic Deep-Dive: meta['topics'] (newest first, with report links relative to the page)
    and the latest Local Recall pages. Read only."""
    root, td = Path(cfg["paths"]["onedrive_root"]), Path(cfg["paths"]["topic_dir"])
    try:
        rel = Path(os.path.relpath(td, root)).as_posix()
    except ValueError:
        rel = td.name
    out = {"dir": rel, "dives": [], "recalls": [], "antique_pillars": []}
    sp = HERE / cfg["paths"]["store_file"]
    topics, ant = {}, {}
    if sp.exists():
        c = _ro(sp)
        try:
            r = c.execute("SELECT value FROM meta WHERE key='topics'").fetchone()
            topics = json.loads(r[0]) if r and r[0] else {}
            r = c.execute("SELECT value FROM meta WHERE key='retired_pillars'").fetchone()  # v3.0.8: 🏺 antique pillars
            ant = json.loads(r[0]) if r and r[0] else {}
        except (sqlite3.Error, ValueError):
            topics = {}
        finally:
            c.close()
    out["antique_pillars"] = [{"key": k, **v} for k, v in sorted(ant.items(), key=lambda kv: kv[1].get("retired_at", ""))]
    for slug, t in sorted(topics.items(), key=lambda kv: str(kv[1].get("date") or ""), reverse=True):
        dois, nc = t.get("dois") or [], int(t.get("n_classic") or 0)
        f = td / f"{t.get('date')}_{slug}.html"
        out["dives"].append({"slug": slug, "query": t.get("query") or slug, "date": t.get("date") or "", "n_classic": nc,
                             "title": t.get("title") or "", "prompt": t.get("prompt") or "", "spec": t.get("spec"),
                             "years": t.get("years") or {},  # v3.4.2: ✏️ Edit / Re-run
                             "n_recent": max(len(dois) - nc, 0), "classics": dois[:nc][:6], "retired": bool(t.get("retired")),
                             "href": f"{rel}/{f.name}" if f.exists() else ""})
    if td.is_dir():
        fs = sorted(td.glob("*_recall_*.html"), key=lambda f: f.stat().st_mtime, reverse=True)[:5]
        out["recalls"] = [{"name": f.stem, "href": f"{rel}/{f.name}"} for f in fs]
    return out


def _taste_status(cfg, st):
    """What scorer.prepare trains on: explicit marks, plus passed-over papers while archives are below `need`."""
    import scorer
    t = scorer.settings(cfg)
    pos, neg, need = st.get("taste_pos", 0), st.get("taste_neg", 0), t["taste_min_examples"]
    imp = min(st.get("taste_implicit", 0), max(0, t["taste_max_negatives"] - neg)) if neg < need and pos >= need else 0
    return {"pos": pos, "neg": neg, "implicit": imp, "weight": t["taste_implicit_weight"], "need": need,
            "enabled": t["taste"], "active": bool(t["taste"] and pos >= need and neg + imp >= need)}


def deploy_status(cfg):
    """The 💻 / 🌐 deployment card: mode, hosts, the phone/LAN link files and Task Scheduler commands to copy."""
    import curation
    root, sysd = Path(cfg["paths"]["onedrive_root"]), Path(cfg["paths"].get("system_dir") or Path(cfg["paths"]["onedrive_root"]) / "_system")
    sc = cfg.get("sync_server") or {}
    py = Path(sys.executable)
    pyw = py.with_name("pythonw.exe") if py.with_name("pythonw.exe").exists() else py
    pyc = py.with_name("python.exe") if py.with_name("python.exe").exists() else py
    b = HERE / "briefing.py"
    if STARTER:
        q = '\\"'  # schtasks /TR needs the inner quotes escaped as \"
        tasks = [f'schtasks /Create /TN IC_Paper_Radar_GUI /TR "{q}{pyw}{q} {q}{b}{q} --gui --no-browser" /SC ONLOGON /IT /F',
                 f'schtasks /Create /TN IC_Paper_Radar_Daily /TR "{q}{pyc}{q} {q}{b}{q}" /SC DAILY /ST 07:00 /IT /F',
                 "schtasks /Query /TN IC_Paper_Radar_GUI /V /FO LIST"]
    else:
        tasks = ["schtasks /Query /TN PaperRadar_SyncServer /V /FO LIST",
                 "schtasks /End /TN PaperRadar_SyncServer & schtasks /Run /TN PaperRadar_SyncServer",
                 "schtasks /Query /TN PaperRadar_Daily /V /FO LIST",
                 "schtasks /Query /TN PaperRadar_FridayNoonSync /V /FO LIST"]
    return {"mode": deployment(cfg), "hosts": list(sc.get("hosts") or []), "port": sc.get("port", 18765),
            "gui_port": GUI_PORT, "lan_ok": [h for h in sc.get("hosts") or [] if _lan_ip(h)],
            "phone_link": "Open_on_iPhone.txt" if (root / "Open_on_iPhone.txt").exists() else None,
            "gui_link": str(sysd / "gui_link.txt") if (sysd / "gui_link.txt").exists() else None,
            "server": "radar_sync_server.py (:18765, PaperRadar_SyncServer)" if not STARTER else "python briefing.py --gui",
            "tasks": tasks}


# ---------- the actions, one at a time, in a background worker ----------

ACTIONS = {"rescore_and_seed": "▶ Run & Update Dashboard", "pull_data_repo": "📥 Read / Pull Shared Repos",
           "sync_data_repo": "🔄 Full Sync (Pull + Push)", "daily": "🌐 Fetch New Papers Now",
           "init_data_repo": "✨ Create / Init My Private Repo",
           "topic_recall": "⚡ Instant Local Recall (0 API)", "topic_dive": "🔎 Run Full Topic Dive (6 Classics + 8 SOTA)",
           "drop_topic": "🗑 Delete Topic Dive", "add_pillar": "✅ Create Pillar & Seed Papers",
           "retire_topic": "🏺 Retire Topic Dive", "unretire_topic": "↺ Restore Topic Dive", "retire_pillar": "🏺 Retire Pillar",
           "unretire_pillar": "↺ Restore Pillar", "delete_pillar": "🗑 Delete Pillar", "drop_antique_pillar": "🗑 Drop Antique Tag",
           "self_update": "⬆️ Update Radar Now", "clone_data_repo": "📦 Clone Shared Repo",
           "apply_schedule": "⏰ Save & Apply Friday Schedule", "refine": "✨ AI Refine (queue)",
           "check_claude": "🔄 Re-test Sign-In & Upgrade Drafts",
           "ai4ic_refresh": "🔄 Save & Refresh AI4IC Board"}
TOPIC_ACTIONS = ("topic_recall", "topic_dive")
SLUG_RX = re.compile(r"^[a-z0-9][a-z0-9-]{0,59}$")


def plan(action, cfg, opts=None):
    """briefing.py argument lists for an action (run in order; a failed step doesn't stop the next one).
    Run & Update first adopts the merged ('external') papers that score ≥ min_score with the keywords just saved
    (data_repo.adopt_external), so a collaborator who read the shared corpus before setting pillars gets them."""
    adopt = [["--adopt-external"]] if (cfg.get("data_repo") or {}).get("adopt_external", True) is not False else []
    o = opts or {}
    q = str(o.get("query") or "<your research question>")  # --topic=… / --recall=…: a query can't pose as a flag
    years = ([f"--min-year={int(o['min_year'])}"] if o.get("min_year") is not None else []) \
        + ([f"--split-year={int(o['split_year'])}"] if o.get("split_year") is not None else [])  # v3.2.3
    tsp = ([f"--topic-title={o['title']}"] if o.get("title") else []) \
        + (["--topic-spec=" + json.dumps(o["spec"], ensure_ascii=False)] if o.get("spec") else [])  # v3.4.2
    return {"topic_recall": [["--recall=" + q] + years[:1] + tsp],
            "topic_dive": [["--topic=" + q] + years + tsp + ([f"--replace-topic={o['replace']}"] if o.get("replace") else [])  # v3.4.4
                           + ([] if claude_on(cfg) and not o.get("zero") else ["--no-claude"])],
            "drop_topic": [["--drop-topic=" + str(o.get("slug") or "<slug>")]],
            "retire_topic": [["--retire-topic=" + str(o.get("slug") or "<slug>")]],  # v3.0.8: 🏺 Retire as Antique
            "unretire_topic": [["--unretire-topic=" + str(o.get("slug") or "<slug>")]],
            "retire_pillar": [["--retire-pillar", str(o.get("pillar") or "N")]],
            # v3.3.1: ↺ Restore puts the pillar back, re-scores and refills its candidates (0 tokens)
            "unretire_pillar": [["--unretire-pillar=" + str(o.get("key") or "<key>"), "--rescore", "--seed-pillars", "5",
                                 "--no-claude"]],
            "delete_pillar": [["--delete-pillar", str(o.get("pillar") or "N")]],
            "drop_antique_pillar": [["--drop-antique-pillar=" + str(o.get("key") or "<key>")]],
            # v3.0.7 ＋ Add New Pillar: re-score with the new keywords, file its anchors under it, seed ≥ 10 candidates
            "add_pillar": [["--rescore", "--seed-pillars", "5", "--no-claude"]
                           + (["--pillar", str(o.get("pillar") or "N"), "--pin-anchors", *o["anchors"]] if o.get("anchors") else [])],"rescore_and_seed": [(["--adopt-external"] if adopt else []) + ["--rescore", "--seed-pillars", "5", "--no-claude"]],  # v3.3.2: one process
            "pull_data_repo": [["--pull-data-repo"]],
            "self_update": [["--self-update"]], "clone_data_repo": [["--clone-data-repo"]],
            "apply_schedule": [["--apply-schedule"]],
            "sync_data_repo": [["--sync"], ["--sync-data-repo"]],
            "init_data_repo": [["--init-data-repo", str((opts or {}).get("spec") or "<owner/name>")]],
            "refine": [["--refine=" + str(o.get("doi") or "<doi>")]],  # v3.4.0: DASHBOARD.html ✨ AI Refine
            "check_claude": [["--check-claude"]],  # v3.5.1: STARTUP.html 🔄 Re-test Sign-In & Upgrade Drafts
            "ai4ic_refresh": [["--ai4ic-refresh"]],  # v3.6.0: STARTUP.html Step 6 → 🔄 Save & Refresh AI4IC Board
            "daily": [[] if claude_on(cfg) else ["--no-claude"]]}[action]


def python_exe():
    exe = Path(sys.executable)
    if exe.name.lower() == "pythonw.exe" and exe.with_name("python.exe").exists():
        return str(exe.with_name("python.exe"))  # the sync server runs under pythonw: children need a stdout
    return str(exe)


def python_hint():
    if STARTER:
        return "python3" if sys.platform == "darwin" else "python"
    try:
        import env_guard
        return f'"{env_guard.MINISFORUM_PYTHON}"'
    except Exception:
        return "python"


def commands(cfg):
    """The same actions as command lines, for the static page (copy & paste)."""
    py = python_hint()
    return {a: [f"{py} briefing.py {' '.join(_shell_arg(x) for x in args)}".rstrip() for args in plan(a, cfg)] for a in ACTIONS}


def _shell_arg(x):
    """--topic=sub-100nW sensor → --topic "sub-100nW sensor" (for the copy & paste commands)."""
    k, eq, v = x.partition("=")
    if eq and k.startswith("--") and (" " in v or "<" in v):
        return f'{k} "{v}"'
    return x


class Jobs:
    """One background job at a time; its output lines are kept for GET /api/job."""

    def __init__(self):
        self.lock = threading.Lock()
        self.n = 0
        self.child = None  # pid of the briefing.py this worker is running now
        self.cancelled = False  # v3.3.2: ⏹ Stop / Unlock ends the job (no further steps of its plan)
        self.st = {"id": 0, "action": None, "running": False, "rc": None, "lines": [], "base": 0,
                   "started": None, "finished": None}
        # v3.8.3: ✨ AI Refine queue: DASHBOARD.html clicks wait here and run one after another in one refine job
        self.rq = []  # DOIs waiting
        self.rcur = None  # the DOI being refined now
        self.rdone = {}  # doi → {"ok": bool, "t": iso, "why": str}, the last REFINE_KEEP results
        self.rwait = False  # a thread waits for another job / an external run to end, then starts the queue
        self.on_idle = None  # v3.8.4: callback(action) when the last job ends (radar_sync_server: the final rebuild)

    def view(self, since=0):
        with self.lock:
            st = self.st
            i = max(int(since) - st["base"], 0)
            return {**{k: st[k] for k in ("id", "action", "running", "rc", "started", "finished")}, **{
                "label": ACTIONS.get(st["action"] or "", ""), "lines": st["lines"][i:],
                "next": st["base"] + len(st["lines"]),
                "refine": {"queue": list(self.rq), "current": self.rcur, "done": dict(self.rdone)}}}

    def queue_refine(self, doi):
        """v3.8.3: add one DOI to the ✨ AI Refine queue → its place (1 = refining now or next …). A DOI already
        waiting or running keeps its place. Starts the queue now, or as soon as the running job / run ends."""
        with self.lock:
            if doi == self.rcur:
                return 1
            if doi not in self.rq:
                if len(self.rq) >= REFINE_MAX:
                    raise ValueError(f"✨ AI Refine queue is full ({REFINE_MAX} papers waiting): try again later")
                self.rq.append(doi)
                self.rdone.pop(doi, None)
            pos = self.rq.index(doi) + (1 if self.rcur else 0) + 1
        self._kick()
        return pos

    def _refine_result(self, doi, ok, why=""):
        with self.lock:
            self.rdone[doi] = {"ok": ok, "t": datetime.now().isoformat(timespec="seconds"), "why": why}
            while len(self.rdone) > REFINE_KEEP:
                del self.rdone[next(iter(self.rdone))]

    def _kick(self):
        """Start the refine job if DOIs wait and the radar is free; else (once) wait for it in a thread."""
        with self.lock:
            if not self.rq or self.st["running"] or self.rwait:
                return
        if external_run(self):
            with self.lock:
                self.rwait = True
            threading.Thread(target=self._wait_free, daemon=True).start()
            return
        try:
            self.start("refine", {})
        except RuntimeError:  # another job started in between: its end kicks the queue again
            pass

    def _wait_free(self):
        """The 07:00 run / a terminal holds .run.lock: poll until it ends (≤ REFINE_WAIT s), then start the queue."""
        t0 = time.time()
        try:
            while time.time() - t0 < REFINE_WAIT:
                time.sleep(REFINE_POLL)
                if not self.view()["running"] and not external_run(self):
                    break
            else:
                with self.lock:
                    left, self.rq = self.rq, []
                for d in left:
                    self._refine_result(d, False, "the radar stayed busy (another run): click again later")
                return
        finally:
            with self.lock:
                self.rwait = False
        self._kick()

    def log(self, line):
        with self.lock:
            self.st["lines"].append(str(line).rstrip("\r\n")[:4000])
            if len(self.st["lines"]) > 4000:
                del self.st["lines"][:1000]
                self.st["base"] += 1000

    def start(self, action, opts=None):
        if action not in ACTIONS:
            raise ValueError(f"unknown action {action!r}")
        with self.lock:
            if self.st["running"]:
                raise RuntimeError(f"busy: {ACTIONS[self.st['action']]} is still running")
            self.n += 1
            self.cancelled = False
            self.st = {"id": self.n, "action": action, "running": True, "rc": None, "lines": [], "base": 0,
                       "started": datetime.now().isoformat(timespec="seconds"), "finished": None}
        threading.Thread(target=self._run, args=(action, opts or {}), daemon=True).start()
        return self.view()

    def cancel(self):
        """⏹ Stop / Unlock (v3.3.2): end the running job's briefing.py with its child processes. Its .run.lock then
        names a dead process, which run_lock.holder() clears. True when there was a job to stop."""
        with self.lock:
            running = self.st["running"]
        if not running:
            return False
        self.cancelled = True
        with self.lock:  # v3.8.3: ⏹ Stop also empties the ✨ AI Refine queue
            left, self.rq = self.rq, []
        for d in left:
            self._refine_result(d, False, "stopped (Stop / Unlock)")
        pid = self.child
        if pid:
            kill_tree(pid)
        self.log("⏹ Stopped (Stop / Unlock): the radar lock is released; nothing half-written stays in the store "
                 "(SQLite keeps only committed changes)")
        return True

    def _proc(self, cmd, show):
        self.log(f"$ {show}")
        env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUNBUFFERED="1", GIT_TERMINAL_PROMPT="0")
        p = subprocess.Popen(cmd, cwd=HERE, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                             text=True, encoding="utf-8", errors="replace", env=env, creationflags=NO_WINDOW)
        self.child = p.pid
        try:
            for line in p.stdout:
                self.log(line)
            return p.wait()
        finally:
            self.child = None

    def _clone(self, opts):
        import data_repo
        url = str(opts.get("clone_url") or "").strip()
        if not CLONE_RX.match(url):
            raise ValueError("not a clone URL (https://… or git@…, no user name or token)")
        cfg = load_cfg()
        d = str(opts.get("clone_dir") or "").strip()
        target = Path(d).expanduser() if d else data_repo.repo_dir(cfg)
        if not target.is_absolute():
            target = HERE / target
        target = target.resolve()
        if target.exists() and any(target.iterdir()):
            why = data_repo.check_clone(target, cfg)
            if why:
                raise ValueError(f"{target} exists and is not a clone of {data_repo.REMOTE_MARK}: choose another folder")
            self.log(f"Already cloned: {target}")
        else:
            rc = self._proc(["git", "clone", "--", url, str(target)], f"git clone {url} {target}")
            if rc:
                self.log("git clone failed: check the URL and that your GitHub account can read the repo "
                         "(on Windows, Git Credential Manager asks you to sign in once)")
                return rc
        why = data_repo.check_clone(target, dict(cfg, data_repo=dict(cfg.get("data_repo") or {}, remote_url=url)))
        if why:
            self.log(f"[WARN] {why}: is this an IC Paper Radar data repo?")
        changes = [(["data_repo", "remote_url"], url)]
        if target != data_repo.repo_dir(cfg).resolve():
            changes.append((["paths", "data_repo_dir"], str(target)))
        changed = write_config(changes, cfg)
        if changed:
            self.log(f"config.json: {', '.join(changed)}")
        return 0

    def _run(self, action, opts):
        rc = 0
        try:
            if action == "pull_data_repo" and opts.get("clone_url"):
                rc = self._clone(opts)
            if action == "refine":  # v3.8.3: drain the ✨ AI Refine queue, one briefing.py --refine per paper
                if opts.get("doi"):
                    with self.lock:
                        if opts["doi"] not in self.rq:
                            self.rq.insert(0, opts["doi"])
                while not self.cancelled:
                    with self.lock:
                        if not self.rq:
                            break
                        self.rcur = doi = self.rq.pop(0)
                    try:
                        r = self._proc([python_exe(), "-u", str(HERE / "briefing.py"), "--refine=" + doi],
                                       f"python briefing.py --refine={doi}")
                    except Exception as e:
                        self.log(f"[ERROR] {e}")
                        r = 1
                    finally:
                        with self.lock:
                            self.rcur = None
                    self.log(f"(exit {r})")
                    self._refine_result(doi, r == 0, "" if r == 0 else
                                        "stopped" if self.cancelled else "no digest in Claude's answer: try again")
                    rc = r or rc
            elif not rc:
                for args in plan(action, load_cfg(), opts):
                    if self.cancelled:
                        break
                    r = self._proc([python_exe(), "-u", str(HERE / "briefing.py"), *args],
                                   f"python briefing.py {' '.join(args)}".rstrip())
                    rc = r or rc  # like run_data_repo_sync.cmd: the last failure's code, else 0
                    self.log(f"(exit {r})")
        except Exception as e:
            self.log(f"[ERROR] {e}")
            rc = 1
        finally:
            if action in ("self_update", "pull_data_repo", "sync_data_repo", "clone_data_repo", "init_data_repo"):
                forget_updates()
            if action == "self_update" and not rc:
                try:  # v3.2.0: this server's own code is new too (the same module objects, re-executed)
                    import importlib
                    for m in ("data_repo", "html_renderer", __name__):
                        if m in sys.modules:
                            importlib.reload(sys.modules[m])
                    self.log("Server code reloaded: the page shows the new version.")
                except Exception as e:
                    self.log(f"[WARN] the new server code loads at the next start of the Control Center: {e}")
            with self.lock:
                self.st.update(running=False, rc=rc, finished=datetime.now().isoformat(timespec="seconds"))
            try:
                write_startup(load_cfg(), log=lambda m: None)  # the status on the static page, after the job
            except Exception:
                pass
            self._kick()  # v3.8.3: ✨ AI Refine clicks queued during this job start now
            if self.on_idle and not self.view()["running"]:  # v3.8.4: nothing queued behind it
                try:
                    self.on_idle(action)
                except Exception:
                    pass


def kill_tree(pid):
    """End a process and its children (v3.3.2: ⏹ Stop / Unlock)."""
    try:
        if os.name == "nt":
            subprocess.run(["taskkill", "/PID", str(int(pid)), "/T", "/F"], capture_output=True, timeout=20,
                           creationflags=NO_WINDOW)
        else:
            import signal
            os.kill(int(pid), signal.SIGTERM)
    except Exception:
        pass


def cancel_job(jobs, force=False):
    """POST /api/cancel_job: this server's job; with force also a run holding .run.lock that this server didn't
    start (scheduled task, terminal). Returns the state the page needs to unlock its buttons."""
    import run_lock
    stopped = jobs.cancel()
    ext = None if stopped else external_run(jobs)
    killed = False
    if ext and force and ext.get("pid"):
        kill_tree(ext["pid"])
        killed = True
    for _ in range(20):  # the killed process is gone within a second or two; then its lock is stale
        if not (jobs.view()["running"] or run_lock.holder()):
            break
        time.sleep(0.25)
    return {"ok": True, "stopped": stopped, "killed_external": killed, "job": jobs.view(), "active": external_run(jobs)}


def clone_needed(cfg):
    """v3.2.0: data_repo.remote_url is set but there is no clone at paths.data_repo_dir (or the default folder)."""
    import data_repo
    url = ((cfg.get("data_repo") or {}).get("remote_url") or "").strip()
    return bool(url) and not (data_repo.repo_dir(cfg) / ".git").exists()


def _save(req):
    cfg = load_cfg()
    changes = validate(req.get("config") or {}, cfg) if req.get("config") else []
    old = pillar_list(cfg)
    changed = write_config(changes, cfg) if changes else []
    new = next((v for pth, v in changes if pth == PATHS["pillars"]), None)
    if "pillars" in changed and new is not None and old and new[:len(old)] != old:
        _remap_saved(cfg, old, new)  # v3.3.1: a reorder / rename moves each pillar's papers with it
    if changed:
        cfg = load_cfg()
        try:
            write_startup(cfg, log=lambda m: None)
        except Exception:
            pass
    return cfg, changed


def _remap_saved(cfg, old, new):
    """retire.save_remap on the store (explicit papers.pillar values and digest-filed papers follow their pillar)."""
    import retire
    import store as store_mod
    sp = HERE / cfg["paths"]["store_file"]
    if not sp.exists():
        return
    st = store_mod.Store(sp)
    try:
        retire.save_remap(st, old, new, log=lambda m: None)
    finally:
        st.db.close()


def _pillar_papers(cfg):
    """{pillar number: papers filed under it that aren't plain corpus (candidate, reported, ✅, ⭐, 🏷️, 📌)}."""
    import catalog
    sp = HERE / cfg["paths"]["store_file"]
    out = {}
    if not sp.exists():
        return out
    kwmap = catalog._kw_pillars(cfg)
    c = _ro(sp)
    try:
        cols = {r[1] for r in c.execute("PRAGMA table_info(papers)")}
        if not {"pillar", "retired_pillar", "digest", "hits"} <= cols:
            return out
        q = ("SELECT pillar, retired_pillar, digest, digest_ver, hits FROM papers WHERE COALESCE(grp,'ieee') NOT IN ('beyond','ai4ic') "
             "AND retired_pillar IS NULL AND (status IN ('candidate','reported','pinned') OR COALESCE(user_mark,'normal') "
             "!= 'normal' OR COALESCE(cited,0)=1 OR COALESCE(user_note,'') != '' OR pin IS NOT NULL)")
        for pl, rp, dg, dv, hits in c.execute(q):
            try:
                hl = json.loads(hits) if hits else []
            except ValueError:
                hl = []
            k = catalog.pillar_of({"pillar": pl, "retired_pillar": rp, "digest": dg, "digest_ver": dv, "hits": hl}, kwmap)
            if k:
                out[k] = out.get(k, 0) + 1
    except sqlite3.Error:
        pass
    finally:
        c.close()
    return out


def external_run(jobs):
    """The run holding .run.lock when it isn't this server's own job: {id, what, pid, args, started}, else None."""
    import run_lock
    if jobs.view()["running"]:
        return None
    h = run_lock.holder()
    if not h or (jobs.child and h.get("pid") == jobs.child):
        return None
    return {"id": f"{h.get('pid')}-{h.get('started')}", "what": run_lock.describe(h), "pid": h.get("pid"),
            "args": h.get("args") or [], "started": h.get("started")}


def search_store(cfg, q, limit=30):
    """GET /api/search?q=…: the store's FTS5 index (bm25, title ×5 …, store.FTS_WEIGHTS), read only; LIKE
    without it. Returns (mode, rows)."""
    import store as store_mod
    sp = HERE / cfg["paths"]["store_file"]
    q = (q or "").strip()[:200]
    if not sp.exists() or not q:
        return "none", []
    c = _ro(sp)
    c.row_factory = sqlite3.Row
    cols = "p.doi, p.title, p.venue, p.published, p.status, p.user_mark, p.cited, p.score, p.user_note"
    try:
        if store_mod.fts5_available() and c.execute("SELECT 1 FROM sqlite_master WHERE name='papers_fts'").fetchone():
            fq = store_mod.fts_query(q, prefix=True)
            if not fq:
                return "fts5", []
            w = ", ".join(str(x) for x in store_mod.FTS_WEIGHTS)
            rows = c.execute(f"SELECT {cols}, snippet(papers_fts, 2, '[', ']', '…', 14) AS snip FROM papers_fts "
                             "JOIN papers p ON p.rowid = papers_fts.rowid WHERE papers_fts MATCH ? "
                             f"ORDER BY bm25(papers_fts, {w}) LIMIT ?", (fq, int(limit))).fetchall()
            return "fts5", [dict(r) for r in rows]
        words = re.findall(r"[^\W_]+", q)[:8]
        cond = " AND ".join("(p.title LIKE ? OR p.abstract LIKE ?)" for _ in words) or "0"
        rows = c.execute(f"SELECT {cols}, '' AS snip FROM papers p WHERE {cond} ORDER BY p.published DESC LIMIT ?",
                         (*[f"%{x}%" for x in words for _ in range(2)], int(limit))).fetchall()
        return "like", [dict(r) for r in rows]
    except sqlite3.Error as e:
        return f"error: {e}", []
    finally:
        c.close()


def api_get(path, query, jobs):
    """(http code, JSON object) for GET /api/config, /api/job, /api/active and /api/search."""
    if path == "/api/search":
        mode, rows = search_store(load_cfg(), (query.get("q") or [""])[0])
        return 200, {"ok": True, "mode": mode, "results": rows}
    if path == "/api/topic_parse":  # v3.0.7: how topic.py splits a question into concept groups (read only)
        import topic
        cfg = load_cfg()
        groups, limit = topic.parse_query(str((query.get("q") or [""])[0])[:300], cfg)
        show = [[t.split("::")[0][3:] if t.startswith("re:") else t for t in g[:4]] for g in groups]
        return 200, {"ok": True, "groups": show, "limit_nw": limit, "hits": topic.group_hits(groups, cfg)}  # v3.4.1
    if path == "/api/check_updates":  # v3.2.0: 🚀 new radar version / 🔔 shared repo update banners
        cfg = load_cfg()
        return 200, {"ok": True, **check_updates(cfg, force=(query.get("force") or [""])[0] == "1"),
                     "pr_watch": pr_watch_status(cfg), "claude_health": claude_health_status(cfg)}  # v3.5.1: never cached
    if path == "/api/config":
        cfg = load_cfg()
        return 200, {"ok": True, "editable": editable(cfg), "status": status(cfg), "job": jobs.view(10 ** 9),
                     "active": external_run(jobs)}
    if path == "/api/job":
        try:
            since = int((query.get("since") or ["0"])[0])
        except ValueError:
            since = 0
        return 200, {"ok": True, **jobs.view(since)}
    if path == "/api/active":
        import run_lock
        try:
            since = int((query.get("since") or ["0"])[0])
        except ValueError:
            since = 0
        ext = external_run(jobs)
        lines, nxt = run_lock.read_log(since, finished=not ext)
        return 200, {"ok": True, "active": bool(ext), "id": ext and ext["id"], "what": ext["what"] if ext else "",
                     "lines": lines, "next": nxt}
    return 404, {"ok": False, "error": "not found"}


def api_post(path, req, jobs):
    """(http code, JSON object) for POST /api/config and /api/run."""
    if not isinstance(req, dict):
        return 400, {"ok": False, "error": "expected a JSON object"}
    try:
        if path == "/api/plan_keywords":  # v3.0.5: 🪄 the 0-token keyword & weight planner (read only)
            import keyword_planner
            return keyword_planner.api(load_cfg(), req)
        if path == "/api/topic_plan":  # v3.4.2: 🪄 Plan Concepts (0 tokens) / ✨ AI Extract (haiku) / recount
            import topic
            cfg = load_cfg()
            if req.get("spec") is not None:
                spec = topic.clean_spec(req["spec"])
            else:
                prompt = str(req.get("prompt") or "")[:2000]
                seeds = [str(d) for d in (req.get("seeds") or [])][:10] if isinstance(req.get("seeds"), list) else []
                if not prompt.strip() and not str(req.get("title") or "").strip():
                    return 400, {"ok": False, "error": "write a scope paragraph (or a title) first"}
                if req.get("ai"):
                    if not has_claude(cfg):
                        return 400, {"ok": False, "error": "✨ AI planning needs the Claude CLI (none found on this machine): tick 0-Token Fast Mode"}
                    try:
                        spec = topic.ai_extract(prompt or str(req.get("title")), cfg, req.get("title") or "", seeds)
                    except RuntimeError as e:
                        return 502, {"ok": False, "error": str(e)}
                else:
                    spec = topic.plan_spec(prompt or str(req.get("title")), cfg, req.get("title") or "", seeds)
            return 200, {"ok": True, "spec": spec, "info": topic.spec_info(spec, cfg)}
        if path == "/api/set_env_key":  # v3.3.3: write-only key setter (the value never comes back)
            return 200, set_env_key(req)
        if path == "/api/cancel_job":  # v3.3.2: ⏹ Stop / Unlock
            return 200, cancel_job(jobs, bool(req.get("force")))
        if path == "/api/verify_venue":  # v3.3.0: Step 1 → 📚 Watched Venues (Crossref + OpenAlex, read only)
            import venues as venue_rules
            cfg = load_cfg()
            try:
                return 200, venue_rules.verify(req, cfg, cfg.get("venues"))
            except RuntimeError as e:
                return 502, {"ok": False, "error": f"{e}: try again in a minute"}
        if path == "/api/config":
            cfg, changed = _save(req)
            return 200, {"ok": True, "changed": changed, "editable": editable(cfg), "status": status(cfg),
                         "clone_needed": clone_needed(cfg)}
        if path == "/api/check_claude":  # v3.5.1: = /api/run {"action": "check_claude"} (no other input)
            path, req = "/api/run", {"action": "check_claude"}
        if path == "/api/run":
            action = req.get("action")
            if action not in ACTIONS:
                return 400, {"ok": False, "error": f"unknown action {action!r}"}
            if action == "refine":  # v3.4.0 ✨ AI Refine: the Claude CLI and one DOI (v3.8.3: queued, never "busy")
                doi = str(req.get("doi") or "").strip().lower()
                if not DOI_RX.match(doi):
                    return 400, {"ok": False, "error": "refine: a DOI like 10.1109/jssc.2026.1234567"}
                if not has_claude(load_cfg()):
                    return 400, {"ok": False, "error": "✨ AI Refine needs the Claude CLI (none found on this machine)"}
                pos = jobs.queue_refine(doi)
                return 200, {"ok": True, "queued": pos, "job": jobs.view(10 ** 9)}
            if jobs.view()["running"]:  # a double click, or a second tab
                return 409, {"ok": False, "error": "already_running", "already_running": True, "job": jobs.view()}
            ext = external_run(jobs)
            if ext:  # the 07:00 run, the Friday sync, a terminal or another Control Center window
                return 409, {"ok": False, "error": "already_running", "already_running": True, "active": ext}
            if action == "pull_data_repo" and req.get("clone_url"):
                import data_repo
                url = str(req["clone_url"]).strip()
                if not CLONE_RX.match(url):
                    return 400, {"ok": False, "error": "not a clone URL (https://… or git@…, without a user name or token)"}
            pend = (req.get("config") or {}).get("ai4ic") if isinstance(req.get("config"), dict) else None
            if action == "ai4ic_refresh" and not (pend.get("enabled") if isinstance(pend, dict) and "enabled" in pend
                                                  else (load_cfg().get("ai4ic") or {}).get("enabled")):  # v3.6.0
                return 400, {"ok": False, "error": "🔄 Refresh AI4IC Board: switch the 🤖 AI4IC board on first (Step 6)"}
            if action == "check_claude" and not has_claude(load_cfg()):
                return 400, {"ok": False, "error": "🔄 Re-test needs the Claude CLI (none found on this machine)"}
            if action in TOPIC_ACTIONS:  # v3.0.6: 🔎 Topic Deep-Dive & Local Recall
                qq = re.sub(r"\s+", " ", str(req.get("query") or "")).strip()
                if not 3 <= len(qq) <= 300 or not re.search(r"[^\W\d_]{2}", qq):
                    return 400, {"ok": False, "error": "type a topic or research question (3–300 characters)"}
                req["query"], req["zero"] = qq, bool(req.get("zero"))
                import topic
                if req.get("spec") is not None:  # v3.4.2: the planned dive (English terms only)
                    req["spec"] = topic.clean_spec(req["spec"])
                req["title"] = topic.clean_title(req.get("title")) or None
                rp = str(req.get("replace") or "")  # v3.4.4: ✏️ Edit / Re-run replaces that saved dive (its key)
                req["replace"] = rp if re.fullmatch(r"[a-z0-9][a-z0-9-]{0,99}", rp) else None
                if req.get("title") is None and str(req.get("title_raw") or "").strip():
                    return 400, {"ok": False, "error": "the topic title must be a short English label (letters, digits, - / &)"}
                for k, lo, hi in (("min_year", 0, 2100), ("split_year", 1950, 2100)):  # v3.2.3, this run only
                    y = req.get(k)
                    if y in (None, ""):
                        req[k] = None
                    elif isinstance(y, bool) or not isinstance(y, int) or not (lo <= y <= hi):
                        return 400, {"ok": False, "error": f"{k}: a year ({lo}–{hi})"}
            if action in ("retire_pillar", "delete_pillar"):  # an existing pillar (any, v3.3.1), not the last one
                import catalog
                load_cfg()
                n = req.get("pillar")
                if not isinstance(n, int) or isinstance(n, bool) or n not in catalog.PILLARS or not n:
                    return 400, {"ok": False, "error": f"{action}: no pillar {n}"}
                if len([k for k in catalog.PILLARS if k]) <= 1:
                    return 400, {"ok": False, "error": f"{action}: pillar {n} is the only pillar; add another first"}
                req.pop("config", None)  # nothing else unsaved with it: the pillars after it are renumbered
            if action in ("unretire_pillar", "drop_antique_pillar"):  # v3.3.1: a key from meta['retired_pillars']
                key = req.get("key")
                if not isinstance(key, str) or key not in {a["key"] for a in _topic_status(load_cfg())["antique_pillars"]}:
                    return 400, {"ok": False, "error": f"{action}: no retired pillar {str(key)[:60]!r}"}
                req.pop("config", None)
            if action in ("drop_topic", "retire_topic", "unretire_topic") and not SLUG_RX.match(str(req.get("slug") or "")):
                return 400, {"ok": False, "error": "unknown topic dive"}
            _, changed = _save(req)
            if action == "init_data_repo":
                import data_repo
                spec = str(req.get("spec") or "").strip()
                try:
                    data_repo.repo_url(spec)
                except ValueError as e:
                    return 400, {"ok": False, "error": str(e)}
            if action == "add_pillar":  # the new pillar must be in the config just saved
                import catalog
                load_cfg()
                n = req.get("pillar")
                if not isinstance(n, int) or isinstance(n, bool) or not (1 <= n <= MAX_PILLARS) or n not in catalog.PILLARS:
                    return 400, {"ok": False, "error": "add_pillar: that pillar is not in config.json"}
                an = req.get("anchors") or []
                if not isinstance(an, list) or len(an) > 10 or not all(isinstance(d, str) and DOI_RX.match(d) for d in an):
                    return 400, {"ok": False, "error": "add_pillar: anchors must be up to 10 DOIs"}
            job = jobs.start(action, {k: req.get(k) for k in ("clone_url", "clone_dir", "spec", "query", "zero", "slug",
                                                              "min_year", "split_year", "title", "spec", "replace",
                                                              "pillar", "anchors", "key", "doi")})
            return 200, {"ok": True, "changed": changed, "job": job}
    except ValueError as e:
        return 400, {"ok": False, "error": str(e)}
    except RuntimeError as e:
        return 409, {"ok": False, "error": str(e)}
    return 404, {"ok": False, "error": "not found"}


# ---------- v3.2.0: update checks, self-update, Friday schedule ----------
GIT_ENV = dict(GIT_TERMINAL_PROMPT="0", GCM_INTERACTIVE="never", GIT_ASKPASS="", SSH_ASKPASS="")
_UPD = {"t": 0.0, "res": None}
_UPD_LOCK = threading.Lock()


def _gitq(cwd, *args, timeout=GIT_TIMEOUT):
    """git in `cwd` that never prompts and never hangs: (returncode, stdout); (-1, '') on a timeout or no git."""
    try:
        r = subprocess.run(["git", "-C", str(cwd), *args], capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=timeout, env=dict(os.environ, **GIT_ENV), stdin=subprocess.DEVNULL,
                           creationflags=NO_WINDOW)
        return r.returncode, (r.stdout or "").strip()
    except (OSError, subprocess.SubprocessError):
        return -1, ""


def code_root():
    """The git work tree this radar's code lives in (the Starter folder, or the projects repo), else None (a ZIP)."""
    rc, out = _gitq(HERE, "rev-parse", "--show-toplevel", timeout=10)
    return Path(out) if rc == 0 and out else None


def _code_remote(top):
    rc, url = _gitq(top, "remote", "get-url", "origin", timeout=10)
    return url if rc == 0 and url else (REPO_URL + ".git" if STARTER else "")


def _remote_sha(cwd, remote, ref):
    rc, out = _gitq(cwd, "ls-remote", remote, ref)
    return out.split()[0] if rc == 0 and out else None


def _have_ancestor(cwd, sha):
    """True when commit `sha` is already in this clone's HEAD history (so the remote has nothing new)."""
    return (_gitq(cwd, "cat-file", "-e", sha + "^{commit}", timeout=10)[0] == 0
            and _gitq(cwd, "merge-base", "--is-ancestor", sha, "HEAD", timeout=10)[0] == 0)


def _check_code():
    top = code_root()
    if not top:
        return {"state": "zip" if STARTER else "unknown", "behind": 0, "remote": REPO_URL if STARTER else ""}
    remote = _code_remote(top)
    head = _gitq(top, "rev-parse", "HEAD", timeout=10)[1]
    sha = _remote_sha(top, remote, "refs/heads/main") if remote else None
    out = {"state": "current", "behind": 0, "remote": re.sub(r"\.git$", "", remote), "head": head[:7], "head_full": head}
    if not sha:
        return dict(out, state="offline")
    if sha == head or _have_ancestor(top, sha):
        return out
    n = 0
    if _gitq(top, "fetch", "--quiet", remote, "main", timeout=15)[0] == 0:
        rc, cnt = _gitq(top, "rev-list", "--count", "HEAD..FETCH_HEAD", timeout=10)
        n = int(cnt) if rc == 0 and cnt.isdigit() else 0
        if rc == 0 and n == 0:
            return out
    return dict(out, state="behind", behind=n)


def _check_repo(label, d, kind, ref):
    """One data repo clone: has its origin got commits this clone lacks?"""
    out = {"label": label, "kind": kind, "dir": str(d), "state": "current"}
    if not (d / ".git").exists():
        return dict(out, state="no_clone")
    head = _gitq(d, "rev-parse", "HEAD", timeout=10)[1]
    out["head_full"] = head
    sha = _remote_sha(d, "origin", ref)
    if not sha:
        return dict(out, state="offline")
    return out if sha == head or _have_ancestor(d, sha) else dict(out, state="behind")


def _check_all(cfg):
    import data_repo
    from concurrent.futures import ThreadPoolExecutor
    jobs = []
    url = ((cfg.get("data_repo") or {}).get("remote_url") or "").strip()
    prim = data_repo.repo_dir(cfg)
    if (prim / ".git").exists() or url:
        jobs.append((data_repo.primary_label(cfg), prim, "primary", "refs/heads/main"))
    for e in data_repo.read_repo_entries(cfg):
        try:
            d = data_repo.read_repo_dir(cfg, e["spec"])
        except Exception:
            continue
        if Path(e["spec"]).expanduser().exists():
            continue  # a local folder: nothing to ask a remote
        jobs.append((data_repo.repo_label(e["spec"]), d, "read", "HEAD"))
    with ThreadPoolExecutor(max_workers=6) as ex:
        code = ex.submit(_check_code)
        repos = [ex.submit(_check_repo, *j) for j in jobs]
        return {"code": code.result(), "repos": [f.result() for f in repos]}


def _meta_cache(cfg, value=None):
    """The last check in the store's meta table (key update_check), so a restarted server doesn't ask again."""
    sp = HERE / cfg["paths"]["store_file"]
    if not sp.exists():
        return None
    try:
        c = sqlite3.connect(sp, timeout=1)
        try:
            if value is None:
                r = c.execute("SELECT value FROM meta WHERE key='update_check'").fetchone()
                return json.loads(r[0]) if r else None
            c.execute("INSERT OR REPLACE INTO meta VALUES ('update_check', ?)", (json.dumps(value, ensure_ascii=False),))
            c.commit()
        finally:
            c.close()
    except (sqlite3.Error, ValueError):
        return None


PR_ATTENTION = ("needs_review", "already_fixed", "audit_failed", "merge_failed")


def pr_watch_status(cfg):
    """v3.2.2: open PRs that wait for the maintainer, from pr_watcher.py's state file (<output>/_system/
    pr_watch_state.json; only the Minisforum radar writes one). Read fresh on every call; [] without the file."""
    f = Path(cfg["paths"]["onedrive_root"]) / "_system" / "pr_watch_state.json"
    try:
        prs = (json.loads(f.read_text(encoding="utf-8")).get("prs") or {}).values()
    except (OSError, ValueError, AttributeError):
        return []
    return [{k: str(e.get(k) or "")[:200] for k in ("number", "title", "author", "url", "status")}
            for e in prs if isinstance(e, dict) and e.get("status") in PR_ATTENTION
            and str(e.get("url") or "").startswith("https://github.com/")]


def forget_updates():
    with _UPD_LOCK:
        _UPD.update(t=0.0, res=None)


def _heads_moved(res):
    """True when a clone's local HEAD is no longer the one the cached check saw (a pull, an update, a new clone
    by any process): the cache is then stale."""
    c = res.get("code") or {}
    if c.get("head_full"):
        top = code_root()
        if not top or _gitq(top, "rev-parse", "HEAD", timeout=10)[1] != c["head_full"]:
            return True
    for r in res.get("repos") or []:
        d = Path(r.get("dir") or "")
        if r.get("state") == "no_clone":
            if (d / ".git").exists():
                return True
        elif r.get("head_full") is not None and _gitq(d, "rev-parse", "HEAD", timeout=10)[1] != r["head_full"]:
            return True
    return False


def check_updates(cfg, force=False):
    """{"code": {state: current|behind|offline|zip|unknown, behind: N, remote}, "repos": [{label, kind, state}],
    "checked": iso, "cached": bool}. Cached UPDATE_TTL seconds (memory, then meta); force=True asks again."""
    now = time.time()
    with _UPD_LOCK:
        res, t = _UPD["res"], _UPD["t"]
    if not force and not res:
        m = _meta_cache(cfg)
        if isinstance(m, dict) and isinstance(m.get("t"), (int, float)) and isinstance(m.get("res"), dict):
            res, t = m["res"], m["t"]
    if not force and res and now - t < UPDATE_TTL and not _heads_moved(res):
        return dict(res, cached=True)
    res = dict(_check_all(cfg), checked=datetime.now().isoformat(timespec="seconds"))
    with _UPD_LOCK:
        _UPD.update(t=now, res=res)
    _meta_cache(cfg, {"t": now, "res": res})
    return dict(res, cached=False)


PROTECTED = ("config.json", "config.local.json", ".env", "output", "radar.log", ".run.lock", ".run.log", ".radar_token")


def self_update(cfg, log=print):
    """⬆️ Update Radar Now: `git pull --ff-only` in the code repo. A Starter folder that came from a ZIP (no .git)
    becomes a clone of the public repo: git init, fetch main, then only the repo's files are checked out
    (config.json, the paper store, output/ and other ignored files are never touched). Returns 0 / 1."""
    def run(*args, timeout=180):
        rc, out = _gitq(cwd, *args, timeout=timeout)
        for line in out.splitlines()[-20:]:
            log("  " + line)
        return rc
    top = code_root()
    if top:
        cwd, remote = top, _code_remote(top)
        if not remote:
            log("No origin remote: nothing to update from")
            return 1
        log(f"git pull --ff-only {re.sub(r'.git$', '', remote)} main in {top}")
        if run("pull", "--ff-only", remote, "main"):
            log("[ERROR] not updated: local changes or local commits are in the way (git status shows them). "
                "Nothing was changed.")
            return 1
        log("Updated to " + _gitq(top, "log", "-1", "--format=%h %s", timeout=10)[1])
        return 0
    if not STARTER:
        log("[ERROR] this radar's folder is not a git clone")
        return 1
    cwd = HERE
    store_name = Path(cfg["paths"]["store_file"]).name
    log(f"This folder has no .git (a ZIP copy): turning it into a clone of {REPO_URL}")
    if run("init", "-q") or run("remote", "add", "origin", REPO_URL + ".git") and \
            run("remote", "set-url", "origin", REPO_URL + ".git"):
        return 1
    if run("fetch", "-q", "origin", "main", timeout=600):
        log("[ERROR] could not fetch the public repo (offline?)")
        return 1
    rc, names = _gitq(cwd, "ls-tree", "-r", "--name-only", "FETCH_HEAD", timeout=30)
    keep = set(PROTECTED) | {store_name}
    files = [n for n in names.splitlines() if n and n.split("/")[0] not in keep and not n.endswith((".sqlite", ".db"))]
    if rc or not files:
        log("[ERROR] the fetched tree is empty")
        return 1
    run("symbolic-ref", "HEAD", "refs/heads/main")
    if run("reset", "-q", "FETCH_HEAD"):  # HEAD and index only: the working folder is untouched
        return 1
    for i in range(0, len(files), 40):
        if run("checkout", "FETCH_HEAD", "--", *files[i:i + 40]):
            return 1
    run("branch", "--set-upstream-to=origin/main", "main")
    log(f"Updated: {len(files)} code files from {REPO_URL} (config.json, {store_name} and output/ untouched); "
        "from now on ⬆️ Update Radar Now is a git pull")
    return 0


def schedule_tasks(cfg):
    """The OS tasks behind the two Friday slots. Minisforum radar: the existing PaperRadar_Daily (every day at
    update_time; on Fridays it pulls first and finalizes) and PaperRadar_FridayNoonSync (Fri, upload_time).
    Starter: IC_Paper_Radar_FridayUpdate (briefing.py --friday) and IC_Paper_Radar_FridayUpload
    (briefing.py --friday-upload), both weekly on Friday."""
    sc = schedule_cfg(cfg)
    b = str(HERE / "briefing.py")
    if STARTER:
        up = [b, "--friday"] + ([] if claude_on(cfg) else ["--no-claude"])
        t = [("update", "IC_Paper_Radar_FridayUpdate", False, python_exe(), up),
             ("upload", "IC_Paper_Radar_FridayUpload", False, python_exe(), [b, "--friday-upload"])]
    else:
        t = [("update", "PaperRadar_Daily", True, str(HERE / "run_radar.cmd"), []),
             ("upload", "PaperRadar_FridayNoonSync", False, str(HERE / "run_data_repo_sync.cmd"), [])]
    key = {"update": ("auto_update_local", "update_time"), "upload": ("auto_upload_repo", "upload_time")}
    return [{"slot": slot, "name": name, "daily": daily, "exe": exe, "args": args,
             "enabled": sc[key[slot][0]], "time": sc[key[slot][1]]} for slot, name, daily, exe, args in t]


def _ps_q(x):
    return "'" + str(x).replace("'", "''") + "'"


def _win_arg(x):
    return f'"{x}"' if re.search(r"\s", str(x)) else str(x)


def schtasks_script(tasks):
    """PowerShell that creates / updates / disables the tasks (StartWhenAvailable, runs on battery). Each task in
    its own try: one refused task (e.g. created as Administrator) is reported and the others still apply."""
    out = ["$ErrorActionPreference = 'Stop'", "$failed = $false"]
    for t in tasks:
        n = _ps_q(t["name"])
        trig = (f"New-ScheduledTaskTrigger -Daily -At {_ps_q(t['time'])}" if t["daily"]
                else f"New-ScheduledTaskTrigger -Weekly -DaysOfWeek Friday -At {_ps_q(t['time'])}")
        when = ("every day" if t["daily"] else "Fridays") + " at " + t["time"]
        if t["enabled"]:
            args = " ".join(_win_arg(a) for a in t["args"])
            act = (f"New-ScheduledTaskAction -Execute {_ps_q(t['exe'])} -WorkingDirectory {_ps_q(HERE)}"
                   + (f" -Argument {_ps_q(args)}" if args else ""))
            body = (f"$t = Get-ScheduledTask -TaskName {n} -ErrorAction SilentlyContinue\n"
                    f"$tr = {trig}\n"
                    "$st = New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries "
                    "-DontStopIfGoingOnBatteries -ExecutionTimeLimit (New-TimeSpan -Hours 6)\n"
                    f"if ($t) {{ Set-ScheduledTask -TaskName {n} -Trigger $tr -Settings $st | Out-Null; "
                    f"Enable-ScheduledTask -TaskName {n} | Out-Null; 'updated  {t['name']}: {when}' }}\n"
                    f"else {{ Register-ScheduledTask -TaskName {n} -Action ({act}) -Trigger $tr -Settings $st "
                    f"-Description 'Paper Radar Friday {t['slot']} (STARTUP.html Step 2)' | Out-Null; "
                    f"'created  {t['name']}: {when}' }}")
        else:
            body = (f"$t = Get-ScheduledTask -TaskName {n} -ErrorAction SilentlyContinue\n"
                    f"if ($t) {{ Disable-ScheduledTask -TaskName {n} | Out-Null; 'disabled {t['name']}' }} "
                    f"else {{ 'off      {t['name']} (not installed)' }}")
        out.append(f"try {{\n{body}\n}} catch {{ $failed = $true; 'FAILED   {t['name']}: ' + $_.Exception.Message.Trim() }}")
    out.append("if ($failed) { exit 3 }")
    return "\n".join(out)


CRON_MARK = "# paper-radar:"


def cron_text(tasks, current):
    """The new crontab: the radar's own lines (CRON_MARK) replaced, every other line kept."""
    keep = [ln for ln in (current or "").splitlines() if CRON_MARK not in ln]
    for t in tasks:
        if not t["enabled"]:
            continue
        hh, mm = t["time"].split(":")
        cmd = " ".join(shlex.quote(str(a)) for a in [t["exe"], *t["args"]])
        keep.append(f"{int(mm)} {int(hh)} * * {'*' if t['daily'] else 5} cd {shlex.quote(str(HERE))} && "
                    f"PATH=/opt/homebrew/bin:/usr/local/bin:$PATH {cmd} "
                    f">> radar.log 2>&1 {CRON_MARK}{t['slot']}")
    return "\n".join(keep).strip("\n") + "\n"


def apply_schedule(cfg, log=print):
    """⏰ Save & Apply Friday Schedule: the OS tasks to match config.json "schedule". Returns 0 / 1."""
    tasks = schedule_tasks(cfg)
    sc = schedule_cfg(cfg)
    if sc["auto_update_local"] and sc["auto_upload_repo"] and sc["upload_time"] <= sc["update_time"]:
        log(f"[WARN] upload {sc['upload_time']} is not after the local update {sc['update_time']}: "
            "the upload then carries last week's marks")
    if os.name == "nt":
        try:
            r = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
                                "-Command", schtasks_script(tasks)], capture_output=True, text=True,
                               encoding="utf-8", errors="replace", timeout=120, creationflags=NO_WINDOW)
        except (OSError, subprocess.SubprocessError) as e:
            log(f"[ERROR] PowerShell: {e}")
            return 1
        for line in (r.stdout or "").splitlines():
            if line.strip():
                log("  " + line.rstrip())
        if r.returncode:
            if "denied" in (r.stdout or "").lower():
                log("[ERROR] Windows refused to change a task that was created as Administrator. Run this once from "
                    f"an Administrator terminal in {HERE}:  {python_hint()} briefing.py --apply-schedule")
            else:
                log("[ERROR] " + ((r.stderr or "").strip()[-600:] or "a task was not applied (see above)"))
            return 1
    else:
        try:
            cur = subprocess.run(["crontab", "-l"], capture_output=True, text=True, timeout=20)
            new = cron_text(tasks, cur.stdout if cur.returncode == 0 else "")
            r = subprocess.run(["crontab", "-"], input=new, capture_output=True, text=True, timeout=20)
        except (OSError, subprocess.SubprocessError) as e:
            log(f"[ERROR] crontab: {e}")
            return 1
        if r.returncode:
            log("[ERROR] crontab: " + (r.stderr or "").strip()[-400:])
            return 1
        for t in tasks:
            log(f"  {'set ' if t['enabled'] else 'off '} {t['slot']}: " + (f"Fridays at {t['time']}" if t["enabled"] else "removed"))
        if sys.platform == "darwin":
            log("  macOS: the Mac must be awake at those times (cron skips a sleeping Mac's runs)")
    log("Friday schedule applied.")
    return 0


# ---------- STARTUP.html ----------

def _preset_changes(cfg):
    """{key: {"base": [[path, value]…], "venues": […] or None}} for applying a preset on the static page."""
    import presets
    out = {}
    for k in presets.PRESETS:
        try:
            v = presets.apply_changes(k, cfg, True)
        except ValueError:
            v = None
        out[k] = {"base": presets.apply_changes(k, cfg, False), "venues": v}
    return out


def page_data(cfg):
    import curation
    import presets
    import venues as venue_rules
    sync = curation.page_sync_config(cfg)
    return {"edition": "starter" if STARTER else "radar", "editable": editable(cfg), "status": status(cfg),
            "raw": raw_config(), "paths": PATHS, "here": str(HERE), "gui_port": GUI_PORT, "data_url": DATA_URL,
            "commands": commands(cfg), "actions": ACTIONS, "max_pillars": MAX_PILLARS, "fixed_pillars": fixed_pillars(),
            "presets": presets.summary(), "preset_changes": _preset_changes(cfg),
            "sync": sync if sync.get("hosts") else {}, "name": NAME, "report_day": cfg.get("report_day") or "Friday",
            "venue_catalog": venue_rules.catalog(),
            "venues": [{"short": v.get("short") or v.get("name") or "?", "name": v.get("name") or "",
                        "source": v.get("source") or ""} for v in cfg.get("venues") or [] if isinstance(v, dict)]}


def write_startup(cfg, log=print):
    """IC_Paper_Radar/STARTUP.html (Starter: output/STARTUP.html), next to DASHBOARD.html."""
    path = Path(cfg["paths"]["onedrive_root"]) / PAGE
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(PAGE + ".tmp")
    tmp.write_text(render(page_data(cfg)), encoding="utf-8")
    os.replace(tmp, path)
    log(f"Control center: {path}")
    return path


def render(data):
    import html_renderer
    blob = json.dumps(data, ensure_ascii=False).replace("</", "<\\/")
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1, maximum-scale=5">
<title>{NAME} — Setup &amp; Control Center</title><style>{html_renderer.CSS}{CSS}</style></head>
<body class="ccp"><header class="bar"><h1>⚙️ Setup &amp; Control Center <span class="muted small">v3.8.4</span></h1>
<span id="mode" class="btn pill" title="">⏳ Connecting…</span>
<span id="dirty" class="dirty" hidden>● unsaved changes</span>
<button class="btn sec" onclick="theme()" title="light/dark">◐</button></header>
<main class="cc">
<div id="updbanner"></div>
<section class="card cockpit" id="c-status"></section>
<section class="card" id="c-console" hidden></section>
<div class="stepbar"><h2>🧩 Setup in 6 steps</h2><span class="muted small">finished steps fold into one line; click a step to open it</span>
<button class="btn small" id="toggleall" onclick="toggleAll()">⊞ Expand All</button></div>
<details class="step-card" id="s1"><summary><span class="snum">1</span><span class="stitle">Step 1 · Basic Profile &amp; Discipline Preset <em>(Required)</em></span>
<span class="sbadge" id="s1b"></span><span class="sarrow">▸</span><span class="ssum" id="s1s"></span></summary>
<div class="sbody"><section id="c-profile"></section><section id="c-preset"></section><section id="c-venues"></section></div></details>
<details class="step-card" id="s2"><summary><span class="snum">2</span><span class="stitle">Step 2 · Private Shared Repo &amp; Team Sync <em>(Recommended for Teams)</em></span>
<span class="sbadge" id="s2b"></span><span class="sarrow">▸</span><span class="ssum" id="s2s"></span></summary>
<div class="sbody"><section id="c-repo"></section><section id="c-schedule"></section></div></details>
<details class="step-card" id="s3"><summary><span class="snum">3</span><span class="stitle">Step 3 · 📰 Weekly Report Setup (Pillars &amp; Keywords) <em>(Required)</em></span>
<span class="sbadge" id="s3b"></span><span class="sarrow">▸</span><span class="ssum" id="s3s"></span></summary>
<div class="sbody"><div class="xlinks"><span class="muted">Also shapes the weekly report:</span>
<a href="#c-venues" onclick="openTo('#c-venues'); return false;">📚 Watched Venues (Step 1 ↗)</a>
<a href="#c-schedule" onclick="openTo('#c-schedule'); return false;">⏰ Friday Report Schedule (Step 2 ↗)</a></div>
<section id="c-plan"></section><section id="c-people"></section>
<details class="fine" id="fine"><summary>🎛️ Fine-tune keywords &amp; weights per pillar</summary><section id="c-themes"></section></details>
<section id="s3act"></section></div></details>
<details class="step-card" id="s4"><summary><span class="snum">4</span><span class="stitle">Step 4 · Topic Deep-Dive &amp; Store Search <em>(Optional)</em></span>
<span class="sbadge" id="s4b"></span><span class="sarrow">▸</span><span class="ssum" id="s4s"></span></summary>
<div class="sbody"><section id="c-topic"></section><section id="c-search"></section></div></details>
<details class="step-card" id="s5"><summary><span class="snum">5</span><span class="stitle">Step 5 · Advanced Settings &amp; Boosters <em>(Optional)</em></span>
<span class="sbadge" id="s5b"></span><span class="sarrow">▸</span><span class="ssum" id="s5s"></span></summary>
<div class="sbody"><section id="c-advanced"></section><section id="c-deploy"></section></div></details>
<details class="step-card" id="s6"><summary><span class="snum">6</span><span class="stitle">Step 6 · 🤖 AI4IC Engineering Side-Board <em>(Optional)</em></span>
<span class="sbadge" id="s6b"></span><span class="sarrow">▸</span><span class="ssum" id="s6s"></span></summary>
<div class="sbody"><section id="c-ai4ic"></section></div></details>
<p class="muted foot">Generated <span id="gen"></span>. Secrets (IEEE key, tokens, <code>.env</code>) are never shown or
stored here: only whether they are set.</p>
<footer class="ccfoot"><a href="{REPO_URL}" target="_blank" rel="noopener">⭐ Star on GitHub</a> ·
<a href="{REPO_URL}/blob/main/README.md#call-for-co-maintainers" target="_blank" rel="noopener">🤝 Co-Maintain / Submit a Domain Preset (PR)</a> ·
<a href="#" onclick="citeModal(); return false;">📖 Cite Paper Radar</a></footer>
</main><div class="bottombar"><span id="dirty2" class="dirty" hidden>● unsaved changes</span>
<button class="btn" onclick="save()">💾 Save Config</button>
<button class="btn primary go" data-run="rescore_and_seed" onclick="run('rescore_and_seed')">▶ Run &amp; Update Dashboard</button></div>
<div id="modal" class="modal" hidden></div><div id="toast" class="toast" hidden></div>
<script id="cc-data" type="application/json">{blob}</script>
<script>{JS}</script></body></html>"""


CSS = r"""
.xlinks{display:flex;flex-wrap:wrap;gap:4px 14px;align-items:center;border:1px dashed var(--line);border-radius:10px;padding:6px 10px;margin:0 0 10px;font-size:13px}
.topictab tr.retired td:first-child b{color:var(--muted)}.topictab tr.retired{background:var(--chip)}
.offbar{display:flex;flex-wrap:wrap;gap:8px;align-items:center;border:1px dashed var(--warn);border-radius:10px;padding:6px 10px;margin:8px 0;font-size:13.5px}
.planrow .pact{display:flex;gap:4px;flex-wrap:wrap;align-items:center}.planrow .pmeta{font-size:12.5px;color:var(--muted);white-space:nowrap}
.antlist{border:1px solid var(--line);border-radius:10px;padding:6px 10px;margin:10px 0;background:var(--chip)}
.antlist .arow{display:flex;flex-wrap:wrap;gap:6px;align-items:center;padding:4px 0;border-top:1px solid var(--line)}.antlist .arow:first-of-type{border-top:0}
.sbadge.boost{color:var(--ok);border-color:var(--ok)}
.kv.boosters>span{display:flex;flex-wrap:wrap;gap:6px;align-items:center}.kv.boosters .keybox{display:inline-flex;flex-wrap:wrap;gap:4px}
.kv.boosters .keybox[hidden]{display:none}.kv.boosters .keybox .in{width:16em}.kv.boosters select.in{width:auto}.kv.boosters span>.muted,.kv.boosters span>details{flex-basis:100%}
.tform{display:grid;gap:4px;margin:6px 0}.tform .flabel{font-weight:600;margin-top:4px}.tscope{min-height:4.2em}
.tplan{border:1px solid var(--line);border-radius:10px;padding:8px 10px;margin:8px 0;background:var(--chip)}
.tplanrow{display:flex;flex-wrap:wrap;gap:6px;align-items:center;margin:6px 0}.tplabel{font-weight:600;min-width:8.5em}
.chip.core{border-color:var(--accent)}.chip.excl{text-decoration:line-through;text-decoration-color:var(--warn)}.chip.excl .t{text-decoration:inherit}
.chip.zero{border-color:var(--warn);color:var(--warn)}.in.w14{width:14em}.chip.locked{border-width:2px;font-weight:600}
.gid{flex:1 1 220px;min-width:0;max-width:420px;width:100%}
.tplanrow>*{min-width:0;max-width:100%}.tplan .chip .t{white-space:normal;overflow-wrap:anywhere}
@media (max-width:560px){.tplabel{min-width:0;flex-basis:100%}.in.w14{flex:1 1 100%;width:auto}#topicq,#ttitle,.ccp .tform .in,.ccp .tplan .in,.ccp .in.gid{font-size:16px}.gid{flex-basis:100%;max-width:none}}
.vgrid{display:grid;grid-template-columns:repeat(auto-fill,minmax(240px,1fr));gap:8px;margin:10px 0}
.vcard{border:1px solid var(--line);border-radius:10px;padding:8px 10px;background:var(--bg);display:flex;flex-direction:column;gap:4px;min-width:0}
.vcard.flag{border-color:var(--cite);box-shadow:inset 3px 0 0 var(--cite)}.vtop{display:flex;gap:6px;align-items:baseline;flex-wrap:wrap}
.vshort{font-size:16px}.vb{font-size:12px;border:1px solid var(--line);border-radius:6px;padding:0 6px;color:var(--muted);overflow-wrap:anywhere;max-width:100%}
.vb code{font-size:11px;margin-left:4px;white-space:normal;overflow-wrap:anywhere}.vname{color:var(--muted);overflow-wrap:anywhere}
.vact{display:flex;gap:6px;margin-top:auto;flex-wrap:wrap}.btn.vflag.on{background:var(--citebg);border-color:var(--cite);color:var(--fg);font-weight:600}
.vadd{border-top:1px dashed var(--line);margin-top:10px;padding-top:4px}.vcustom{display:flex;flex-direction:column;gap:6px;margin-top:12px;max-width:780px}
.vlist{margin:4px 0 8px;padding-left:20px}.vlist li{margin:3px 0;overflow-wrap:anywhere}.vlist.ok li::marker{color:var(--ok)}.vlist.exc li{color:var(--muted)}
.verr p{color:var(--warn);font-weight:600;margin:4px 0}.vwarn p{margin:3px 0}.vconf{margin-top:12px;gap:16px}
.vcatg h3{margin:10px 0 4px}.btn.vpick.on{opacity:.55}
main.cc{max-width:1180px}.cc .card{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:14px 16px;margin:14px 0}
.cc h2{font-size:16px;margin:0 0 10px;display:flex;gap:8px;align-items:center;flex-wrap:wrap}.cc h3{font-size:14px;margin:14px 0 6px}
.muted{color:var(--muted)}.ok{color:var(--ok)}.warn{color:var(--warn)}.small{font-size:12.5px}.foot{font-size:12.5px;text-align:center}
.dirty{color:var(--warn);font-size:13px;font-weight:600}.btn.small{padding:2px 8px;font-size:12.5px}.btn[disabled]{opacity:.5;cursor:default}
.btn.danger:hover{border-color:var(--warn);color:var(--warn)}
.grid2{display:grid;grid-template-columns:repeat(auto-fit,minmax(300px,1fr));gap:12px 18px}
.steps{list-style:none;margin:0;padding:0;display:grid;gap:6px}.steps li{display:flex;gap:8px;align-items:baseline}
.steps .ic{width:1.4em;text-align:center;flex:none}.steps .sub{color:var(--muted);font-size:13px}
.prog{height:9px;background:var(--chip);border-radius:99px;overflow:hidden;margin:6px 0 12px}.prog>i{display:block;height:100%;background:var(--ok);transition:width .3s}
.runbar{display:flex;flex-wrap:wrap;gap:8px}.runbar .btn{padding:8px 14px;font-size:14px}
pre.console{background:#0f1115;color:#d8dee9;border-radius:10px;padding:10px 12px;max-height:380px;overflow:auto;margin:0;
font:12.5px/1.45 ui-monospace,SFMono-Regular,Consolas,Menlo,monospace;white-space:pre-wrap;word-break:break-word}
.chips{display:flex;flex-wrap:wrap;gap:6px;align-items:center}
.chip{display:inline-flex;align-items:center;gap:2px;background:var(--chip);border:1px solid var(--line);border-radius:999px;padding:1px 3px 1px 10px;font-size:13px;max-width:100%}
.chip .t{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}.chip.rx .t{font-style:italic}
.chip button{border:0;background:none;color:var(--muted);cursor:pointer;padding:0 4px;font:inherit;font-size:12px;border-radius:99px}
.chip button:hover{color:var(--fg)}.chip button.w{background:var(--card);border:1px solid var(--line);min-width:24px;color:var(--fg);font-weight:600;margin-left:4px}
.chip button.w.neg{color:var(--warn)}.chip button.w.wc{color:#fff;border-color:transparent}.chip button.wc.w5{background:#c0392b}
.chip button.wc.w4{background:#d35400}.chip button.wc.w3{background:#a67c00}.chip button.wc.w2{background:#2e86c1}.chip button.wc.w1{background:#7f8c8d}
select.in.wsel2{width:auto;padding:2px 4px}.adder{display:inline-flex;gap:4px;align-items:center;flex-wrap:wrap}
.in{padding:4px 8px;border:1px solid var(--line);border-radius:8px;background:var(--bg);color:var(--fg);font:inherit;font-size:13px;min-width:0}
.in.w{width:62px}.in.wide{width:100%}.in.mono,textarea.in{font-family:ui-monospace,SFMono-Regular,Consolas,Menlo,monospace;font-size:12.5px}
textarea.in{width:100%;min-height:58px;resize:vertical}
.pillar{border:1px solid var(--line);border-radius:10px;padding:10px 12px;margin:10px 0}
.pillar .ph{display:flex;gap:6px;align-items:center;flex-wrap:wrap;margin-bottom:8px}.pillar .ph .num{font-weight:700;min-width:1.6em}
.pillar .ph .name{flex:1 1 260px}.pillar .ph .short{width:120px}
.kv{display:grid;grid-template-columns:max-content 1fr;gap:5px 14px;font-size:14px;align-items:baseline}.kv>b{font-weight:600}
.row{display:flex;gap:8px;align-items:center;flex-wrap:wrap;margin:6px 0}.row label{display:inline-flex;gap:6px;align-items:center}
table.mini{border-collapse:collapse;width:100%;background:none}table.mini td,table.mini th{padding:5px 6px;font-size:13.5px;border-bottom:1px solid var(--line)}
.tag{display:inline-block;font-size:11.5px;border:1px solid var(--line);border-radius:6px;padding:0 6px;color:var(--muted)}
.tip{cursor:help;border-bottom:1px dotted var(--muted)}
.toast{position:fixed;left:50%;bottom:18px;transform:translateX(-50%);background:var(--fg);color:var(--bg);padding:8px 14px;border-radius:10px;z-index:50;font-size:14px;max-width:90vw}
.cmd{display:flex;gap:6px;align-items:flex-start;margin:4px 0}.cmd code{flex:1;white-space:pre-wrap;word-break:break-all;padding:4px 8px;display:block}
.dgrid{display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:10px}
.dcard{display:flex;flex-direction:column;gap:4px;align-items:flex-start;text-align:left;border:1px solid var(--line);border-radius:12px;
padding:12px;background:var(--bg);color:var(--fg);font:inherit;cursor:pointer}.dcard:hover{border-color:var(--accent)}
.dcard.on{border:2px solid var(--accent);background:var(--card)}.dcard .di{font-size:24px}div.dcard{cursor:default}
.dmesh{margin-top:12px;border-top:1px dashed var(--line);padding-top:8px}
.bottombar{position:sticky;bottom:0;z-index:30;display:flex;gap:8px;justify-content:flex-end;align-items:center;padding:10px 16px;
background:var(--bg);border-top:1px solid var(--line)}
.wpill{display:inline-block;min-width:2.3em;text-align:center;border-radius:6px;padding:0 6px;font-weight:700;color:#fff}
.w5{background:#c0392b}.w4{background:#d35400}.w3{background:#a67c00}.w2{background:#2e86c1}.w1{background:#7f8c8d}
input.wsel{color:#fff;font-weight:700;border:0}.legendbox{border:1px solid var(--line);border-radius:10px;padding:4px 12px 2px;margin:6px 0 10px}
table.legend td{padding:3px 8px;vertical-align:top}.planrow input.pname{flex:0 1 300px}.planrow input.seeds{flex:1;min-width:220px}
.topictab td{padding:4px 6px;vertical-align:top}.nowrap{white-space:nowrap}.topicres{margin:6px 0;padding:6px 8px;border-left:3px solid var(--ok);background:var(--chip);border-radius:6px}
.mbox.wide{max-width:1000px}.planbody{max-height:64vh;overflow:auto}.plantab td{padding:3px 6px;vertical-align:top}
.modal{position:fixed;inset:0;background:rgba(0,0,0,.45);z-index:60;display:flex;align-items:center;justify-content:center;padding:16px}
.modal[hidden]{display:none}.mbox{background:var(--card);color:var(--fg);border-radius:14px;max-width:620px;width:100%;padding:18px 20px;
border:2px solid var(--warn);box-shadow:0 10px 40px rgba(0,0,0,.3)}
mark{background:var(--citebg);color:inherit;border-radius:3px;padding:0 1px}
.ccfoot{text-align:center;font-size:12.5px;color:var(--muted);padding:6px 0 18px}.ccfoot a{color:var(--muted)}.ccfoot a:hover{color:var(--accent)}
pre.bib{background:var(--chip);border-radius:8px;padding:10px;font-size:12.5px;white-space:pre-wrap;user-select:all}
@media (max-width:700px){.pillar .ph .short{width:90px}.kv{grid-template-columns:1fr}}
/* v3.1.0: larger type and a calmer layout */
body.ccp{font-size:16px;line-height:1.55}.ccp .small,.ccp .foot,.ccp .ccfoot{font-size:14px}.ccp .steps .sub{font-size:14.5px}
.ccp .cc h2{font-size:19px}.ccp .cc h3{font-size:16.5px;margin:16px 0 8px}.ccp .btn{font-size:15px;padding:8px 14px}
.ccp .btn.small{font-size:14px;padding:4px 10px}.ccp .in{font-size:15px;padding:7px 10px}.ccp .in.mono,.ccp textarea.in{font-size:14px}
.ccp .chip{font-size:14.5px;padding:2px 4px 2px 11px}.ccp .chip button{font-size:13.5px}.ccp table.mini td,.ccp table.mini th{font-size:14.5px;padding:6px 7px}
.ccp .kv{font-size:15.5px}.ccp .tag{font-size:13px}.ccp .dirty{font-size:14.5px}.ccp pre.console{font-size:13.5px}
.btn.go{background:#1e8e3e;border-color:#1e8e3e;color:#fff;font-weight:700}.btn.go:hover{filter:brightness(1.08)}
.cc .aitracks{display:grid;grid-template-columns:repeat(auto-fit,minmax(300px,1fr));gap:10px;margin:6px 0 10px}
.cc .aitrack{border:1px solid var(--line);border-radius:10px;padding:8px 10px}.cc .aitrack.off{opacity:.55}
.cc .aiprev{margin:2px 0 8px;font-size:14px}.cc .ailegend .wpill{font-size:12px;min-width:1.9em}.cc .aicap label{white-space:normal}
.cc input.in.bad{border-color:var(--warn);outline:1px solid var(--warn)}.cc .aiquota{font-weight:600}
.cc .cockpit{display:grid;grid-template-columns:minmax(0,1.7fr) minmax(250px,1fr);gap:16px 22px;border-width:2px;padding:16px 18px}
.pods{display:grid;gap:10px;align-content:start}.pod{border:1px solid var(--line);border-radius:12px;padding:10px 14px;background:var(--bg)}
.ccp .pod h3{margin:0 0 8px;font-size:16.5px;display:flex;gap:8px;align-items:center;flex-wrap:wrap}.pod.quiet{opacity:.92}
.pod .prog{margin:8px 0 4px}.pod p{margin:6px 0 0}
.spill{display:inline-flex;gap:6px;align-items:center;border-radius:999px;padding:5px 13px;font:inherit;font-size:15px;font-weight:600;
border:1.5px solid var(--line);background:var(--chip);color:var(--fg);cursor:default;text-align:left}
button.spill{cursor:pointer}button.spill:hover{border-color:var(--accent)}.spill.ok{border-color:var(--ok)}.spill.bad{border-color:var(--warn);color:var(--warn)}
.spill.opt{font-weight:500;font-size:14px;color:var(--muted);padding:3px 11px}.spill.opt.on{color:var(--fg)}
.count{font-size:15px;font-weight:700;border-radius:99px;padding:1px 11px;background:var(--ok);color:#fff}.count.bad{background:var(--warn)}
.qa{display:flex;flex-direction:column;gap:8px}.qah{font-weight:700;font-size:16.5px;display:flex;gap:8px;align-items:baseline;flex-wrap:wrap}
.ccp .qa .btn{width:100%;text-align:left;margin:0;font-size:15.5px;padding:10px 14px}.ccp .qa .btn.small{font-size:14px;padding:6px 12px}
.stepbar{display:flex;align-items:center;gap:10px 14px;flex-wrap:wrap;margin:24px 0 6px}.ccp .stepbar h2{margin:0;font-size:20px}.stepbar #toggleall{margin-left:auto}
.step-card{background:var(--card);border:1px solid var(--line);border-radius:12px;margin:12px 0;scroll-margin-top:72px}
.step-card>summary{list-style:none;cursor:pointer;display:flex;gap:8px 12px;align-items:center;flex-wrap:wrap;padding:14px 18px;border-radius:12px}
.step-card>summary::-webkit-details-marker{display:none}.step-card>summary:hover{background:var(--chip)}
.step-card[open]>summary{border-bottom:1px solid var(--line);border-radius:12px 12px 0 0}
.snum{display:inline-flex;width:32px;height:32px;border-radius:50%;align-items:center;justify-content:center;background:var(--accent);color:#fff;font-weight:700;font-size:16px;flex:none}
.step-card.done .snum{background:var(--ok)}.stitle{font-size:19px;font-weight:700}.stitle em{font-style:normal;font-weight:500;color:var(--muted);font-size:15px}
.sbadge{font-size:14px;font-weight:700;border-radius:99px;padding:2px 11px;border:1.5px solid var(--line);color:var(--muted)}
.sbadge.ok{color:var(--ok);border-color:var(--ok)}.sbadge.need{color:var(--warn);border-color:var(--warn)}
.sarrow{margin-left:auto;color:var(--muted);font-size:18px;transition:transform .2s}.step-card[open]>summary .sarrow{transform:rotate(90deg)}
.ssum{flex-basis:100%;padding-left:44px;color:var(--muted);font-size:15px}.step-card[open]>summary .ssum{display:none}
.sbody{padding:4px 18px 16px}.sbody>section{padding:12px 0 4px;border-top:1px dashed var(--line);scroll-margin-top:72px}
.sbody>section:first-child{border-top:0}.sbody>section:empty{display:none}.ccp .sbody h2{font-size:18px}
details.how{margin:6px 0 8px;font-size:14.5px}details.how>summary{cursor:pointer;color:var(--accent);font-weight:600;list-style:none;width:max-content;max-width:100%}
details.how>summary::-webkit-details-marker{display:none}details.how[open]{background:var(--chip);border-radius:10px;padding:8px 12px}
details.how[open]>summary{margin-bottom:6px}details.how.legendbox{border:0;padding:0}details.how.legendbox[open]{padding:8px 12px}
details.fine{border:1px solid var(--line);border-radius:12px;padding:0 14px;margin:12px 0;scroll-margin-top:72px}
details.fine>summary{cursor:pointer;padding:12px 0;font-weight:700;font-size:16.5px}details.fine[open]>summary{border-bottom:1px dashed var(--line)}
.emailbox{border:2px solid var(--warn);border-radius:12px;padding:12px 14px;margin:10px 0;background:var(--chip)}.emailbox.ok{border-color:var(--ok)}
.emailbox label{display:block;font-weight:700;font-size:16.5px;margin-bottom:6px}.ccp .emailbox .in{font-size:16px;width:min(100%,380px)}
/* v3.1.1: nothing may push the page wider than a phone (long C:\... paths, .sqlite names, commit lines) */
html,body.ccp{max-width:100%;overflow-x:hidden}.ccp *,.ccp *::before,.ccp *::after{box-sizing:border-box}
main.cc,.cc .card,.step-card,.sbody,.sbody>section,details.fine,.pods,.pod,.qa,.emailbox,.legendbox{max-width:100%;min-width:0}
.cc .card,.step-card,.sbody>section,details.fine{overflow-x:hidden}
.ccp .kv{grid-template-columns:max-content minmax(0,1fr)}.grid2{grid-template-columns:repeat(auto-fit,minmax(min(300px,100%),1fr))}
.row>*,.chips>*,.runbar>*,.kv>*,.grid2>*,.dgrid>*,.cockpit>*,.pods>*,.ph>*,.step-card>summary>*,.adder>*{min-width:0}
.ccp code,.ccp .mono,.ccp .tag,.ccp .kv>*,.ccp .ssum,.ccp .small,.ccp .spill,.ccp .dcard,.ccp table.mini td,.ccp table.mini th,.ccp .topicres{
overflow-wrap:anywhere;word-break:break-word}.ccp code,.ccp .tag,.ccp .spill{white-space:normal}
.ccp .in{max-width:100%}.ccp .row label{flex-wrap:wrap;max-width:100%}.ccp table.mini{table-layout:auto;max-width:100%}.ccp .nowrap{white-space:normal}
/* v3.2.3: compact year / count inputs */
.ccp .in.w4{width:7.5em}.ccp .in.w6{width:7.5em}.ccp .topicyears{gap:6px 14px}
/* v3.2.0: update banners, Friday schedule */
.updb{display:flex;flex-wrap:wrap;align-items:center;gap:8px 12px;margin:0 0 12px;padding:12px 16px;border-radius:12px;
border:2px solid var(--accent);background:var(--chip);font-size:16px}.updb.repo{border-color:#d4a72c}.updb b{font-weight:700}
.updb .muted{flex-basis:100%}.slot{display:grid;grid-template-columns:auto 1fr;gap:6px 12px;align-items:center;margin:10px 0;
padding:10px 12px;border:1px solid var(--line);border-radius:10px}.slot>.small{grid-column:1/-1}.slot input[type=time]{width:8.5em}
.daybadge{display:inline-block;padding:2px 10px;border-radius:999px;background:var(--chip);border:1px solid var(--line);font-size:14px}
/* v3.1.2: long text boxes wrap and grow (textarea.auto-grow); labels stack above them (.field) */
.ccp textarea.in.auto-grow{display:block;width:100%;max-width:100%;min-height:0;overflow-y:hidden;overflow-x:hidden;white-space:pre-wrap;
overflow-wrap:anywhere;word-break:break-word;resize:vertical;line-height:1.45}
.ccp textarea.in.auto-grow:not(.mono){font-family:inherit;font-size:15px}
.ccp .field{display:flex;flex-direction:column;align-items:stretch;gap:4px;width:100%;min-width:0;margin:8px 0}
.ccp .field>.flabel{font-size:14.5px;font-weight:600}.ccp .field>.flabel .muted{font-weight:400}
.ccp .field>input.in:not(.w){width:100%}.ccp .field>.row{margin:4px 0 0}
.ccp .adder.long{display:flex;width:100%;align-items:flex-start}.ccp .adder.long>textarea{flex:1 1 260px}
.ccp .planrow{align-items:flex-start}.ccp .planrow>textarea.pname{flex:1 1 240px}.ccp .planrow>textarea.seeds{flex:2 1 300px}
.ccp .ph>textarea.name{flex:1 1 240px;width:auto}.ccp .ph>input.short{flex:0 1 150px}
@media (max-width:560px){.ccp .planrow>textarea.pname,.ccp .planrow>textarea.seeds,.ccp .ph>textarea.name{flex-basis:100%}}
@media (max-width:860px){.cc .cockpit{grid-template-columns:1fr}.ssum{padding-left:0}.stitle{font-size:17px}}
@media (max-width:560px){.ccp .kv{grid-template-columns:minmax(0,1fr)}.ccp .kv>b{margin-top:4px}.ccp main.cc{padding-left:10px;padding-right:10px}
.cc .card,.sbody{padding-left:12px;padding-right:12px}.step-card>summary{padding:12px}}
"""

JS = r"""
const D = JSON.parse(document.getElementById('cc-data').textContent);
const STARTER = D.edition === 'starter';
const clone = x => JSON.parse(JSON.stringify(x));
const $ = (s, el) => (el || document).querySelector(s);
const fmt = n => (n == null ? '–' : Number(n).toLocaleString('en-US'));
let S = clone(D.editable), ST = D.status, API = null, KW = null, BASE = '', JOB = {id: null, next: 0, running: false}, ACT = null;

function h(tag, attrs, ...kids) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v === false || v == null) continue;
    if (k.startsWith('on')) e.addEventListener(k.slice(2), v);
    else if (k === 'class') e.className = v;
    else if (k === 'html') e.innerHTML = v;
    else if (k === 'value') e.value = v;
    else if (k === 'checked') e.checked = !!v;
    else e.setAttribute(k, v === true ? '' : v);
  }
  for (const c of kids.flat(9)) if (c != null && c !== false) e.append(c.nodeType ? c : document.createTextNode(String(c)));
  return e;
}
function fill(el, ...kids) {  // replaceChildren, but nested arrays flattened and null/false skipped (like h)
  el.replaceChildren(...kids.flat(9).filter(c => c != null && c !== false).map(c => c.nodeType ? c : document.createTextNode(String(c))));
  return el;
}
// v3.1.2: an auto-growing, wrapping text box. o.enter = Enter (no Shift) runs it; o.single = text that replaces newlines.
function ta(attrs, o) {
  o = o || {};
  const e = h('textarea', Object.assign({rows: 1, spellcheck: 'false'}, attrs, {class: ((attrs && attrs.class) || 'in') + ' auto-grow'}));
  if (o.single != null) e.addEventListener('input', () => { if (/[\r\n]/.test(e.value)) { const p = e.selectionStart; e.value = e.value.replace(/\r?\n/g, o.single); e.selectionStart = e.selectionEnd = Math.min(p, e.value.length); } }, true);
  if (o.enter || o.single != null) e.addEventListener('keydown', ev => {
    if (ev.key === 'Enter' && !ev.shiftKey && !ev.isComposing) { ev.preventDefault(); if (o.enter) o.enter(); } });
  return e;
}
function grow(el) {
  if (!el.getClientRects().length) return;  // hidden (closed step): sized when it opens
  el.style.height = 'auto'; el.style.height = (el.scrollHeight + 2) + 'px';
}
let GROW_Q = 0;
function growAll() { GROW_Q = 0; document.querySelectorAll('textarea.auto-grow').forEach(grow); }
function growSoon() { if (!GROW_Q) GROW_Q = setTimeout(growAll, 30); }  // a timer, not rAF: rAF pauses in background tabs
document.addEventListener('input', e => { if (e.target.matches && e.target.matches('textarea.auto-grow')) grow(e.target); });
document.addEventListener('toggle', growSoon, true);
window.addEventListener('resize', growSoon);
new MutationObserver(growSoon).observe(document.documentElement, {childList: true, subtree: true});
function theme() {
  const r = document.documentElement;
  const dark = r.dataset.theme ? r.dataset.theme === 'dark' : matchMedia('(prefers-color-scheme: dark)').matches;
  r.dataset.theme = dark ? 'light' : 'dark';
  try { localStorage.setItem('paper_radar_theme', r.dataset.theme); } catch (e) {}
}
try { const t = localStorage.getItem('paper_radar_theme'); if (t) document.documentElement.dataset.theme = t; } catch (e) {}
function toast(msg, ms) {
  const t = $('#toast'); t.textContent = msg; t.hidden = false;
  clearTimeout(toast.t); toast.t = setTimeout(() => { t.hidden = true; }, ms || 3500);
}

// ---------- keywords grouped under their pillar headings (_pillarN_…) ----------
function slug(s) { return (s || '').toLowerCase().replace(/[^a-z0-9]+/g, '_').replace(/^_+|_+$/g, '').slice(0, 40) || 'pillar'; }
function buildKW() {
  const by = {}, markers = {}, extra = [], loose = []; let cur = 0;
  for (const [k, w] of S.positive_keywords) {
    const m = /^_pillar(\d+)/.exec(k);
    if (m) { cur = +m[1]; if (!markers[cur]) markers[cur] = k; by[cur] = by[cur] || []; continue; }
    if (k.startsWith('_')) { extra.push([k, w]); continue; }
    (cur ? (by[cur] = by[cur] || []) : loose).push([k, w]);
  }
  const n = S.pillars.length;
  KW = {extra, loose,
        pillars: S.pillars.map((name, i) => ({name, short: S.pillar_short[i] || '', marker: markers[i + 1] || null, kws: by[i + 1] || []})),
        orphans: Object.keys(by).map(Number).filter(k => k > n || k < 1).sort((a, b) => a - b).map(k => ({n: k, marker: markers[k], kws: by[k]}))};
}
function kwPairs() {
  const out = [...KW.extra, ...KW.loose];
  KW.pillars.forEach((p, i) => {
    const n = i + 1, keep = p.marker && (p.marker === `_pillar${n}` || p.marker.startsWith(`_pillar${n}_`));
    out.push([keep ? p.marker : `_pillar${n}_${slug(p.name)}`, 0], ...p.kws);
  });
  KW.orphans.forEach(o => out.push([o.marker, 0], ...o.kws));
  return out;
}
function collect() {
  const u = {positive_keywords: kwPairs(), negative_keywords: S.negative_keywords, negative_override: S.negative_override,
             key1_themes: S.key1_themes, min_score: S.min_score, vip_authors: S.vip_authors, vip_boost: S.vip_boost,
             anchors: S.anchors, contact_email: S.contact_email, data_repo: dataRepoOut(), data_repo_dir: S.data_repo_dir,
             domain_preset: S.domain_preset, deployment: S.deployment, sync_hosts: S.sync_hosts, schedule: S.schedule,
             topic: S.topic, catch_up_since: S.catch_up_since, venues: S.venues, flagship_venues: S.flagship_venues,
             claude_mode: S.claude_mode};
  u.pillars = KW.pillars.map(p => p.name.trim());  // v3.0.7: both editions (P1–P4 fixed on the Minisforum radar)
  const sh = KW.pillars.map(p => (p.short || '').trim());
  while (sh.length && !sh[sh.length - 1]) sh.pop();
  u.pillar_short = sh;
  if (STARTER) u.arxiv = S.arxiv;
  if (S.ai4ic) u.ai4ic = ai4icOut();  // v3.5.0 🤖 AI4IC board (v3.5.3: in the Starter Edition too)
  return u;
}
let baseline = '';
function snapshot() { return JSON.stringify(collect()); }
function changed() { const d = snapshot() !== baseline; $('#dirty').hidden = !d; $('#dirty2').hidden = !d; return d; }
function isDirty() { return snapshot() !== baseline; }

// ---------- a chip list: strings, or [key, weight] pairs ----------
function chips(list, o) {
  o = o || {};
  const box = h('div', {class: 'chips'});
  const draw = (focus) => {
    box.replaceChildren(...list.map((it, i) => {
      const k = o.weights ? it[0] : it, rx = o.weights && k.startsWith('re:');
      const shown = rx ? k.slice(3).split('::')[0] : (o.label ? o.label(k) : k);
      return h('span', {class: 'chip' + (rx ? ' rx' : ''), title: rx ? 'regex: ' + k.split('::').slice(1).join('::') : (o.tip ? o.tip(k) : k)},
        h('span', {class: 't'}, shown),
        o.weights ? h('button', {class: 'w' + (it[1] < 0 ? ' neg' : '') + (o.wrange ? ' wc w' + it[1] : ''),
          title: o.wrange ? `Weight +${it[1]} (click: +${it[1] > o.wrange[0] ? it[1] - 1 : o.wrange[1]})` : 'Weight (click to change)', onclick: () => {
          if (o.wrange) {  // v3.8.1: a +1 … +5 weight cycles down on each click (+5 → +4 → … → +1 → +5)
            it[1] = it[1] > o.wrange[0] ? it[1] - 1 : o.wrange[1]; draw(); changed(); if (o.after) o.after(); return; }
          const v = prompt(`Weight for “${shown}” (−20 … 20; higher = stronger match):`, it[1]);
          if (v === null) return; const n = Number(v);
          if (v.trim() === '' || !isFinite(n) || n < -20 || n > 20) return alert('Please enter a number from −20 to 20.');
          it[1] = n; draw(); changed(); }}, o.wrange ? '+' + it[1] : String(it[1])) : null,
        o.move ? h('button', {title: o.moveTitle || 'Move to another pillar', onclick: () => o.move(i)}, '⇄') : null,
        h('button', {title: 'Remove', onclick: () => { list.splice(i, 1); draw(); changed(); if (o.after) o.after(); }}, '✕'));
    }), adder());
    if (focus) { const f = box.querySelector('.adder .in'); if (f) f.focus(); }
  };
  const adder = () => {
    const inp = o.long ? ta({class: 'in mono', placeholder: o.placeholder || 'add…'}, {single: '', enter: () => go()})
      : h('input', {class: 'in', placeholder: o.placeholder || 'add…', size: o.size || 22});
    const [wlo, whi] = o.wrange || [-20, 20];
    let w = null;
    if (o.weights && o.wrange) {  // v3.8.1: a +5 … +1 picker
      w = h('select', {class: 'in wsel2', title: 'weight'}, ...Array.from({length: whi - wlo + 1}, (_, j) => whi - j).map(n => h('option', {value: n}, '+' + n)));
      w.value = String(o.defw == null ? 3 : o.defw);
    } else if (o.weights) w = h('input', {class: 'in w', type: 'number', value: o.defw == null ? 3 : o.defw, min: -20, max: 20, step: 1, title: 'weight'});
    const go = () => {
      let v = inp.value.trim(); if (!v) return;
      if (o.clean) v = o.clean(v);
      const err = o.check && o.check(v); if (err) return alert(err);
      const keys = list.map(x => (o.weights ? x[0] : x).toLowerCase());
      if (keys.includes(v.toLowerCase())) { inp.value = ''; return toast('Already in the list'); }
      if (o.weights) {
        const n = Number(w.value);
        if (w.value === '' || !isFinite(n) || n < wlo || n > whi) return alert(`The weight must be a number from ${wlo} to ${whi}.`);
        if (o.taken) { const t = o.taken(v); if (t) return alert(t); }
        list.push([v, n]);
      } else list.push(v);
      draw(true); changed(); if (o.after) o.after();
    };
    if (!o.long) inp.addEventListener('keydown', e => { if (e.key === 'Enter') { e.preventDefault(); go(); } });
    return h('span', {class: 'adder' + (o.long ? ' long' : '')}, inp, w, h('button', {class: 'btn small', onclick: go}, '＋ Add'));
  };
  draw(false);
  return box;
}

// ---------- 1. setup progress ----------
function tasteOn() { return !!(ST.taste && ST.taste.active); }
function repoName(u) { return String(u || '').replace(/^https?:\/\/[^/]+\//, '').replace(/^git@[^:]+:/, '').replace(/\.git$/, ''); }
// v3.3.3: 🔑 IEEE API row: a write-only key box (POST /api/set_env_key; the key is never read back)
function keyCmds() {
  return [h('div', {class: 'small muted'}, 'Windows (PowerShell):'), cmdRow('[Environment]::SetEnvironmentVariable("IEEE_API_KEY", "<your key>", "User")'),
    h('div', {class: 'small muted'}, 'macOS / Linux (add the line to ~/.zshrc or ~/.bashrc to keep it):'), cmdRow('export IEEE_API_KEY="<your key>"'),
    h('div', {class: 'small muted'}, 'Then start the radar (or Start_Radar_GUI) again so it sees the key.')];
}
function ieeeRow(env) {
  const box = h('span', {class: 'keybox', hidden: true});
  const inp = h('input', {class: 'in', type: 'password', autocomplete: 'off', spellcheck: 'false', placeholder: 'paste your IEEE API key', 'aria-label': 'IEEE API key'});
  const send = async clear => {
    if (!clear && !inp.value.trim()) return alert('Paste the key first.');
    if (clear && !confirm('Remove IEEE_API_KEY from the radar computer? The radar then runs on Crossref + OpenAlex.')) return;
    let r; try { r = await call('POST', '/api/set_env_key', clear ? {name: 'IEEE_API_KEY', clear: true} : {name: 'IEEE_API_KEY', value: inp.value}, 20000); }
    catch (e) { r = {ok: false, error: String(e)}; }
    inp.value = '';  // the page never keeps the key
    if (!r.ok) return alert('Not saved: ' + (r.error || 'no answer'));
    ST.env.has_ieee_key = !!r.has_ieee_key;
    toast(r.set ? `🔑 Saved in ${r.stored_in}: the next runs use the IEEE API` : '🔑 IEEE_API_KEY removed', 6000);
    renderAdvanced(); renderStatus(); renderSteps();
  };
  inp.addEventListener('keydown', e => { if (e.key === 'Enter') { e.preventDefault(); send(false); } });
  fill(box, inp, h('button', {class: 'btn small primary', onclick: () => send(false)}, 'Save Key'),
    h('button', {class: 'btn small danger', onclick: () => send(true), title: 'Remove the key from the radar computer'}, 'Clear'));
  const btn = h('button', {class: 'btn small', title: API ? 'Type or paste a key: it is saved on the radar computer and never shown again' : 'Not connected to the radar server: shows the terminal command',
    onclick: () => { if (!API) return showConsole('Set IEEE_API_KEY in a terminal', null, keyCmds()); box.hidden = !box.hidden; if (!box.hidden) inp.focus(); }}, '🔑 Set / Update Key');
  return h('span', {}, env.has_ieee_key ? '🟢 IEEE_API_KEY is set ' : '⚪ not set (optional): Crossref + OpenAlex are used ', btn, box);
}
// v3.4.0: 🔑 Claude AI row: status dot + ONE 3-mode selector (config.json claude.mode, saved right away), the selected
// mode's one-line description and the 7-day digest counter beneath. 🧮 Draft replaces v3.3.3's "0-Token only".
const CLAUDE_MODES = [
  ['draft', '🧮 0-Token Draft Only', 'pure-Python structured digests drafted from the abstracts on this machine, 0 tokens'],
  ['hybrid', '🔍 Hybrid Audit (Recommended)', 'local 0-token drafts + one Claude (haiku) JSON audit of only the uncertain / ⚠️ drafts and the week\'s top 3 (≈ 60–85 % fewer tokens in our benchmark)'],
  ['full', '🤖 Full Claude', 'every new paper digested end-to-end by Claude']];
function claudeRow(env) {
  const cur = claudeMode(), d = env.digests || {}, why = (CLAUDE_MODES.find(x => x[0] === cur) || [])[2] || '';
  const sel = h('select', {class: 'in', id: 'claudemode', 'aria-label': 'Claude AI digest mode', disabled: !env.has_claude,
      title: env.has_claude ? 'Saved right away (config.json claude.mode)' : 'Hybrid and Full need the Claude CLI',
      onchange: e => setClaudeMode(e.target.value)},
    CLAUDE_MODES.map(([k, label]) => h('option', {value: k, selected: cur === k, disabled: !env.has_claude && k !== 'draft'}, label)));
  const led = d.days ? `Last 7 days: ${fmt(d.draft)} draft(s) final at 0 tokens · ${fmt(d.audit)} audited (~${fmt(d.tok_audit || 0)} tokens) · ` +
    `${fmt(d.full)} full Claude digest(s) (~${fmt(d.tok_full || 0)} tokens), estimated.` : 'No digests written in the last 7 days yet.';
  const ch = env.claude_health || {}, expired = env.has_claude && ch.kind === 'auth_expired';
  const head = !env.has_claude ? (ch.kind === 'cli_missing' ? `🟡 Claude CLI not found on PATH (${env.claude_command}) — 0-Token Draft active ` : '⚪ CLI not installed — 0-Token Draft active ')
    : expired ? `🟡 Sign-in expired (${env.claude_command}) ` : ch.kind === 'error' ? `🟡 Last claude -p call failed (${env.claude_command}) `
    : ch.state === 'quota_limit' ? `🟠 Usage limit reached (${env.claude_command}): retried after the reset ` : `🟢 Ready (${env.claude_command}) `;
  return h('span', {}, head, sel, env.has_claude ? claudeHealthBox(env, expired) : null,
    h('div', {class: 'muted small', id: 'claudewhy'}, why),
    h('div', {class: 'muted small'}, led + (env.has_claude ? ' ✨ AI Refine (one paper) is in DASHBOARD.html.' : '')),
    env.has_claude ? null : h('details', {class: 'how'}, h('summary', {}, '💡 Optional: how to install the Claude CLI'), h('div', {class: 'small'},
      h('p', {}, 'Not needed: 0-Token mode already scores, seeds, builds the dashboard and the topic tables and drafts digests from the abstracts. The Claude CLI adds the 🔍 audit, 🤖 full digests, the weekly synthesis and ✨ AI Refine.'),
      cmdRow('npm install -g @anthropic-ai/claude-code'), h('p', {}, 'then run ', h('code', {}, 'claude'), ' once to sign in, and start the radar again.'))));
}
// v3.5.1: sign-in health under the 🔑 Claude AI row: the token boolean, the fix commands and 🔄 Re-test
function claudeHealthBox(env, expired) {
  const ch = env.claude_health || {};
  const badge = h('span', {class: 'spill ' + (ch.has_oauth_token ? 'ok' : ''), title: 'Only whether the variable is set in the radar server\'s environment: the value is never read or shown. Restart the radar server after setting it.'},
    'CLAUDE_CODE_OAUTH_TOKEN: ' + (ch.has_oauth_token ? 'set' : 'not set'));
  const when = t => String(t || '').replace('T', ' ').slice(0, 16);
  const line = h('div', {class: 'small' + (expired ? ' warn' : ' muted')},
    expired || ch.kind === 'error' ? (ch.detail || '') + ' ' :
      ch.last_ok ? `Last successful call ${when(ch.last_ok)}${ch.n_fallback ? ` · ${fmt(ch.n_fallback)} draft(s) queued for the 🤖 upgrade` : ''}. ` : 'No Claude call recorded yet. ',
    badge, ' ', runBtn('check_claude', null, expired, '🔄 Re-test Sign-In & Upgrade Drafts', 'small'));
  const fix = h('details', {class: 'how', open: expired}, h('summary', {}, '🔑 Fix an expired Claude sign-in'), h('div', {class: 'small'},
    h('p', {}, 'On the radar computer, in a terminal (not over SSH: the browser sign-in needs the desktop):'),
    cmdRow('claude auth login'),
    h('p', {}, 'Or, for unattended runs, a long-lived token: run this, copy the token it prints, and save it in your user environment (PowerShell). Paste it yourself: it is never shown on this page.'),
    cmdRow('claude setup-token'),
    cmdRow('[Environment]::SetEnvironmentVariable("CLAUDE_CODE_OAUTH_TOKEN", "<paste the token here>", "User")'),
    h('p', {}, 'Then click 🔄 Re-test Sign-In & Upgrade Drafts: the 🧮 fallback drafts are redone as full digests (≤ digests_per_day_max a day). A new environment variable reaches the radar server and the scheduled runs after their next start.')));
  return h('div', {}, line, fix);
}
// v3.3.3: save a few settings right away (only these keys; other unsaved edits stay pending)
async function saveKeys(obj, msg, undo) {
  if (!API) { changed(); renderAdvanced(); renderStatus(); renderSteps(); return toast(msg + ' · 💾 Save Config writes config.json', 6000); }
  let r; try { r = await call('POST', '/api/config', {config: obj}); } catch (e) { r = {ok: false, error: String(e)}; }
  if (!r.ok) { alert('Not saved: ' + r.error); if (undo) undo(); renderAdvanced(); return false; }
  for (const k of Object.keys(obj)) S[k] = r.editable[k];
  ST = r.status;
  try { const bl = JSON.parse(baseline); for (const k of Object.keys(obj)) bl[k] = S[k]; baseline = JSON.stringify(bl); } catch (e) {}
  renderAdvanced(); renderStatus(); renderSteps(); changed(); toast(msg, 5000);
  return true;
}
function tasteText() {
  if (!ST.taste) return '⚪ –';
  return tasteOn() ? `🟢 Trained on ${ST.taste.pos}+ / ${ST.taste.neg}− marks${ST.taste.implicit ? ` + ${ST.taste.implicit} passed-over papers (×${ST.taste.weight})` : ''} (taste:−2…+4 on every score)`
    : `⚪ ${ST.taste.pos}+ / ${ST.taste.neg}− marks: needs ${ST.taste.need} ✅/⭐/📌, and ${ST.taste.need} 🗄️ archived or passed-over reported papers${ST.taste.enabled ? '' : ' (off in scoring.taste)'}`;
}
function spill(cls, text, title, go) { return h(go ? 'button' : 'span', {class: 'spill ' + cls, title: title || '', onclick: go || null}, text); }
function howBox(...kids) { return h('details', {class: 'how'}, h('summary', {}, '💡 How this works'), h('div', {}, kids)); }
function renderStatus() {  // v3.1.0: the top cockpit, 3 status pods + the quick actions
  const st = ST.store, env = ST.env, dr = ST.data_repo, p = ST.pillars;
  const req = [st.papers > 0, !!p.ready, !!env.contact_email_set], done = req.filter(Boolean).length;
  const rr = (dr.read_repos || []).length, np = dr.peers.length, adv = () => openTo('#c-advanced');
  const pods = h('div', {class: 'pods'},
    h('div', {class: 'pod'}, h('h3', {}, '🎯 Required Setup', h('span', {class: 'count' + (done < 3 ? ' bad' : '')}, `${done}/3 Ready`)),
      h('div', {class: 'chips'},
        spill(req[0] ? 'ok' : 'bad', `📚 Paper Store (${fmt(st.papers)} papers)`, req[0] ? `${st.file} · ${fmt(st.candidates)} active candidates · ${fmt(st.external)} external`
          : 'Empty: 🌐 Fetch New Papers Now, or load a shared corpus in Step 2', req[0] ? null : () => openTo('#c-repo')),
        spill(req[1] ? 'ok' : 'bad', `🧭 Pillars (${p.ready ? p.count : 0} active)`, req[1] ? `${fmt(p.keywords)} weighted keywords` : 'Step 3: name your pillars and plan their keywords', () => openTo('#c-plan')),
        spill(req[2] ? 'ok' : 'bad', `✉️ Contact Email (${req[2] ? 'Set' : 'Missing'})`, 'Step 1: Crossref and OpenAlex answer faster with a mailto', () => openTo('#c-profile', '#email'))),
      h('div', {class: 'prog'}, h('i', {style: `width:${Math.round(100 * done / 3)}%`})),
      dr.connected && dr.missing_here ? h('p', {class: 'warn small'}, `⚠️ ${fmt(dr.missing_here)} shared papers not loaded yet: 📥 Read / Pull Shared Repos`) : null,
      !env.has_git ? h('p', {class: 'warn small'}, '⚠️ git is not on PATH: the private data repo needs Git (https://git-scm.com).') : null),
    h('div', {class: 'pod'}, h('h3', {}, '🤝 Shared Data Repo & Peers'),
      h('div', {class: 'chips'}, dr.connected
        ? spill('ok', `🟢 Connected: ${repoName(dr.remote_url) || 'data repo'} · ${np} peer${np === 1 ? '' : 's'}`, `${fmt(dr.papers)} papers in the shared corpus`, () => openTo('#c-repo'))
        : spill('opt', '⚪ Not connected', 'Optional: create or clone a private data repo in Step 2', () => openTo('#c-repo')),
        rr ? spill('opt on', `📚 ${rr} shared repo${rr === 1 ? '' : 's'} to read`, 'data_repo.read_repos', () => openTo('#c-repo')) : null)),
    h('div', {class: 'pod quiet'}, h('h3', {}, '⚙️ Optional Boosters', h('span', {class: 'muted small'}, claudeOn() ? '(Optional)' : '(Optional — 🧮 0-Token mode active)')),
      h('div', {class: 'chips'},
        spill('opt' + (env.has_ieee_key ? ' on' : ''), (env.has_ieee_key ? '🟢' : '⚪') + ' IEEE API', env.has_ieee_key ? 'IEEE_API_KEY is set' : 'Not set: Crossref / OpenAlex are used instead', adv),
        spill('opt' + (claudeOn() ? ' on' : ''), (claudeOn() ? '🟢' : '⚪') + ' Claude AI · ' + ({draft: '🧮 Draft', hybrid: '🔍 Hybrid', full: '🤖 Full'}[claudeMode()]), env.has_claude ? (claudeOn() ? `Ready (${env.claude_command})` : '🧮 0-token draft digests; the weekly synthesis is skipped') : 'No Claude CLI: 🧮 0-token draft digests; the weekly synthesis is skipped', adv),
        spill('opt' + (tasteOn() ? ' on' : ''), (tasteOn() ? '🟢' : '⚪') + ' Taste Model', tasteText(), adv),
        ai4icPill())));
  const qa = h('div', {class: 'qa'}, h('div', {class: 'qah'}, '⚡ Quick Actions', h('span', {class: 'muted small'}, API ? 'run on this computer; output below' : 'static page: each shows its command')),
    runBtn('rescore_and_seed', null, true, null, 'go'), runBtn('sync_data_repo'), runBtn('pull_data_repo'),
    h('a', {class: 'btn', href: 'DASHBOARD.html'}, '📊 Open Dashboard ↗'),
    h('button', {class: 'btn', onclick: () => save()}, '💾 Save Config'),
    runBtn('daily', null, false, null, 'small'),
    h('button', {class: 'btn small', title: 'Ask GitHub for a new radar version and new commits in your shared repos', onclick: () => checkUpdates(true)}, '🔍 Check Updates'));
  fill($('#c-status'), pods, qa);
  $('#gen').textContent = ST.generated + (API ? ' (live)' : ' (snapshot in this file)');
}

// ---------- v3.1.0: Step 1 · profile, Step 5 · boosters (v3.4.0: venues / schedule are cross-links), the step accordions ----------
function renderProfile() {
  const ok = /^[^@\s"<>]+@[^@\s"<>]+\.[A-Za-z]{2,}$/.test(S.contact_email || '');
  fill($('#c-profile'), h('h2', {}, '👤 Basic Profile'),
    h('div', {class: 'kv'}, h('b', {}, 'Radar'), h('span', {}, D.name || 'Paper Radar', ' ', h('span', {class: 'tag'}, STARTER ? 'Starter Edition' : 'Minisforum radar')),
      h('b', {}, 'Your name'), h('span', {}, (S.data_repo.peer_id || ST.data_repo.me || '–'), h('span', {class: 'muted small'}, '  (peer_id, set in Step 2)'))),
    h('div', {class: 'emailbox' + (ok ? ' ok' : '')}, h('label', {for: 'email'}, '✉️ Contact E-mail ', h('span', {class: ok ? 'ok' : 'warn'}, ok ? '✅' : '(required)')),
      h('input', {class: 'in', id: 'email', type: 'email', value: S.contact_email, placeholder: 'you@example.org',
        oninput: e => { S.contact_email = e.target.value.trim(); changed(); }, onchange: () => renderProfile()}),
      h('div', {class: 'muted small'}, 'Sent only to Crossref / OpenAlex (their “polite pool”: faster answers), never to anyone else.')),
    h('div', {class: 'row'}, h('button', {class: 'btn primary', onclick: () => save()}, '💾 Save Step 1'),
      h('span', {class: 'muted small'}, 'then pick your discipline below (Apply saves it right away)')));
}
function renderAdvanced() {
  const env = ST.env, V = S.venues || [];
  // v3.4.0 (Step 5): venues and the schedule are edited in Steps 1 and 2; here only a 1-line cross-link summary
  const jump = (sel, text) => h('a', {href: sel, onclick: e => { e.preventDefault(); openTo(sel); }}, text);
  const sc = S.schedule || {}, nf = V.filter(v => isFlag(v.short)).length, ax = STARTER ? (S.arxiv || {}) : null;
  fill($('#c-advanced'), h('h2', {}, '🔑 Optional boosters'),
    h('p', {class: 'small xlinks'}, `📚 ${V.length} watched venue${V.length === 1 ? '' : 's'}` + (nf ? ` (${nf} ⭐)` : '') + ' ', jump('#c-venues', '(edit in Step 1 ↗)'),
      ` · 📅 ${D.report_day || 'Friday'} schedule (` + [sc.auto_update_local !== false ? `update ${sc.update_time || '07:00'}` : 'update off',
        sc.auto_upload_repo !== false ? `repo ${sc.upload_time || '12:00'}` : 'repo off'].join(' · ') + ') ', jump('#c-schedule', '(edit in Step 2 ↗)'),
      ax ? [' · ', h('label', {title: 'Run the arXiv queries on the weekly run (queries and categories: Step 2)'},
        h('input', {type: 'checkbox', checked: !!ax.enabled, onchange: e => { ax.enabled = e.target.checked; changed(); renderRepo(); }}), '🧪 arXiv feed'),
        ' ', jump('#c-repo', '(queries in Step 2 ↗)')] : null),
    h('div', {class: 'kv boosters'}, h('b', {}, 'IEEE API'), ieeeRow(env),
      h('b', {}, 'Claude AI'), claudeRow(env),
      h('b', {}, 'Taste model'), h('span', {}, tasteText(), ' ',
        h('a', {class: 'btn small', href: 'DASHBOARD.html', target: '_blank', rel: 'noopener', title: 'Open DASHBOARD.html: ✅ / ⭐ / 📌 / 🗄️ there train the taste model'}, '📊 Review Marks in Dashboard ↗'),
        h('div', {class: 'muted small'}, 'It learns from what you like (✅ Select, ⭐ Cite, 📌 pins) and pass on (🗄️ Archive). Mark a few more papers in the dashboard: the next ▶ Run & Update sharpens every paper\'s −2…+4 taste score.'))),
    h('details', {class: 'how'}, h('summary', {}, '💡 IEEE API key: how to get & set'), h('div', {class: 'small'},
      h('p', {}, 'A free key from ', h('a', {href: 'https://developer.ieee.org/', target: '_blank', rel: 'noopener'}, 'developer.ieee.org'),
        ' (register, then create a key for the "IEEE Xplore Metadata API") adds abstracts and IEEE citation counts for the newest papers and back-fills older months. Without it the radar runs on Crossref + OpenAlex.'),
      h('p', {}, API ? '🔑 Set / Update Key above saves it on the radar computer (Windows: your user environment; macOS / Linux: .env next to briefing.py). It is never shown again, never stored in config.json or on this page.'
                     : 'This page is not connected to the radar server, so set it in a terminal:'),
      keyCmds())),
    h('p', {class: 'muted small'}, 'Keys are never shown or stored on this page: only whether they are set.'));
}
let AUTO = true;  // smart auto-collapse until the user opens or closes a step, or the live data has arrived
function claudeMode() { return !(ST.env || {}).has_claude ? 'draft' : (S.claude_mode || 'hybrid'); }  // v3.4.0: no CLI = 🧮 Draft
function claudeOn() { return !!(ST.env.has_claude && claudeMode() !== 'draft'); }  // v3.3.3/v3.4.0: the CLI is there and the mode is not 🧮 Draft
function boosters() { const e = ST.env || {}; return (e.has_ieee_key ? 1 : 0) + (claudeOn() ? 1 : 0) + (tasteOn() ? 1 : 0); }  // v3.3.1
function stepInfo() {
  const env = ST.env, dr = ST.data_repo, p = ST.pillars, T = ST.topics || {dives: []}, rr = (dr.read_repos || []).length;
  const pr = (D.presets || []).find(x => x.key === S.domain_preset);
  const nd = T.dives.filter(t => !t.retired).length, nr = T.dives.length - nd;
  return [
    {id: 's1', req: true, done: !!env.contact_email_set, sum: `${pr ? pr.icon + ' ' + pr.label : 'no preset'} · 📚 ${(S.venues || []).length} venues · ✉️ ${env.contact_email_set ? 'e-mail set' : 'e-mail missing'}`},
    {id: 's2', req: false, done: !!dr.connected || rr > 0, sum: dr.connected ? `🟢 ${repoName(dr.remote_url) || 'data repo'} · ${dr.peers.length} peer(s)` + (rr ? ` · ${rr} shared repo(s) to read` : '')
      : (rr ? `📚 ${rr} shared repo(s) to read · no primary repo` : '⚪ Not connected: solo use works fine')},
    {id: 's3', req: true, done: !!p.ready, sum: p.ready ? `${p.count} pillars · ${fmt(p.keywords)} weighted keywords · ${S.anchors.length} anchors · ${S.vip_authors.length} VIP authors` : 'name your pillars and plan their keywords'},
    // v3.4.0: Step 4 = topic dives + store search (daily research tools), Step 5 = boosters + deployment (one-time settings)
    {id: 's4', req: false, tool: true, done: nd > 0,
     pill: (nd ? `🔎 ${nd} Active Dive${nd === 1 ? '' : 's'} · ` : '') + (ST.store.fts ? (nd ? '⚡ FTS5 Ready' : '⚡ FTS5 Search Ready') : '🔎 LIKE Search'),
     sum: `🔎 ${nd} dive(s)` + (nr ? ` (+${nr} 🏺)` : '') + ` · ⚡ ${fmt(ST.store.papers)} papers ${ST.store.fts ? 'indexed' : 'searchable (no FTS5 index yet)'}`},
    {id: 's5', req: false, opt: true, done: boosters() === 3, boost: boosters(),
     sum: `🔑 ${boosters()}/3 boosters · Claude AI ${({draft: '🧮 Draft', hybrid: '🔍 Hybrid', full: '🤖 Full'})[claudeMode()]} · ` +
          ({mesh_lan: '🌐 Virtual Mesh LAN Hub', enterprise: '🏢 Enterprise'}[S.deployment] || '💻 Single PC')}].concat(ai4icStep());
}
function ai4icOn() { return !!(S.ai4ic && true); }  // v3.7.1: Step 6 exists
function ai4icStep() {  // v3.7.1 Step 6 · 🤖 AI4IC Engineering Side-Board
  if (!ai4icOn()) return [];
  const a = S.ai4ic, x = (ST.store || {}).ai4ic || {}, on = !!a.enabled;
  const nt = x.taste_pos || 0, nn = (x.taste_neg || 0) + (x.taste_implicit || 0), taste = nt >= 4 && nn >= 4;
  const tr = (a.tracks || []).filter(t => t.enabled).length, mx = a.max_per_track || 5;
  return [{id: 's6', req: false, ai: true, done: on,
    pill: on ? `🟢 Active · ${x.board || 0} board / ${x.pool || 0} pool` : '⚪ Optional (Off)',
    sum: `🎛️ ${tr} track${tr === 1 ? '' : 's'} · ≤ ${mx} each (≤ ${tr * mx}) · min_score ${a.min_score == null ? 10 : a.min_score} · ${(a.vip_authors || []).length} VIPs · ${(a.anchors || []).length} anchors · 🧠 taste ${taste ? 'on' : `off (${nt}+ / ${nn}−)`}`}];
}
function renderAi4ic() {  // v3.7.1: the 🤖 AI4IC card lives in Step 6 (was inside Step 3's fine-tune block)
  const st = $('#s6'); if (!st) return;
  st.hidden = !ai4icOn();
  fill($('#c-ai4ic'), ai4icOn() ? ai4icCard() : null);
}
function renderSteps() {
  const fresh = !(ST.store.papers > 0) && !ST.pillars.ready, info = stepInfo();
  const core = info.filter(x => x.req).every(x => x.done);  // Steps 1 and 3 done: Steps 4 and 5 read as ready, not unfinished
  for (const x of info) {
    const el = $('#' + x.id), b = $('#' + x.id + 'b'); if (!el) continue;
    el.classList.toggle('done', x.done);
    b.className = 'sbadge' + (x.ai ? (x.done ? ' boost' : '') : x.done ? ' ok' : (x.req ? ' need' : ((x.opt || x.tool) && core ? ' boost' : '')));
    b.textContent = x.tool || x.ai ? x.pill
      : x.opt ? (x.boost === 3 ? '✅ 3/3 Boosters Active' : x.boost ? `🟢 ${x.boost}/3 Boosters Active` : core ? '🟢 Ready · 0-Token Mode' : '⚪ Optional')
      : x.done ? '✅ Complete' : (x.req ? '⚠️ Needs setup' : '⚪ Not set up');
    $('#' + x.id + 's').textContent = x.sum;
    if (AUTO) el.open = (x.opt || x.tool || x.ai) ? false : (fresh ? true : (x.req && !x.done));
  }
  fill($('#s3act'), h('div', {class: 'runbar'}, h('button', {class: 'btn', onclick: () => save()}, '💾 Save Config'),
    runBtn('rescore_and_seed', null, true, '💾 ▶ Save, Rescore & Update Dashboard', 'go'),
    h('span', {class: 'muted small'}, 'saves, re-scores every paper, tops up each pillar, rebuilds DASHBOARD.html (0 tokens)')));
  updToggle();
}
function openTo(sel, focus) {
  const e = $(sel); if (!e) return;
  for (let d = e.closest('details'); d; d = d.parentElement && d.parentElement.closest('details')) d.open = true;
  AUTO = false; updToggle();
  e.scrollIntoView({behavior: 'smooth', block: 'start'});
  if (focus) { const f = $(focus); if (f) setTimeout(() => f.focus({preventScroll: true}), 350); }
}
function updToggle() {
  const b = $('#toggleall'); if (b) b.textContent = [...document.querySelectorAll('.step-card')].every(d => d.open) ? '⊟ Collapse All' : '⊞ Expand All';
}
function toggleAll() {
  const all = [...document.querySelectorAll('.step-card')], open = !all.every(d => d.open);
  all.forEach(d => { d.open = open; }); AUTO = false; updToggle();
}
document.querySelectorAll('.step-card').forEach(d => d.addEventListener('toggle', updToggle));
document.querySelectorAll('.step-card>summary').forEach(x => x.addEventListener('click', () => { AUTO = false; }));

// ---------- run bar + console ----------
const RUN_TIPS = {
  rescore_and_seed: 'Saves your settings, re-scores every paper with your keywords/authors (--rescore), tops up each pillar to 10 candidates (--seed-pillars 5 --no-claude) and rebuilds DASHBOARD.html. 0 tokens, no API calls except a small Beyond-IEEE search.',
  daily: 'One collection pass now (IEEE / Crossref / OpenAlex) and this week\'s report' + (claudeOn() ? ' with digests (claude -p).' : ST.env.has_claude ? ' with 🧮 0-token draft digests (--no-claude: Claude AI is set to 🧮 Draft in Step 5).' : ' with 🧮 0-token draft digests (--no-claude: no Claude CLI found).') + ' On the report day it also finalizes the week.',
  pull_data_repo: 'Read-only: fetch origin/main of ic-paper-radar-data, import every peer overlay, merge new/enriched papers into your store, adopt the external ones ≥ min_score, rebuild the dashboards. Nothing is pushed.',
  sync_data_repo: '--sync (offline Save-Marks files) then --sync-data-repo: pull, merge, export the clean union, write peers/<you>.json and push a real gain to your private data repo; then read the shared repos.',
  init_data_repo: '--init-data-repo: create (gh) or clone your private repo into paths.data_repo_dir, write the protocol files, your clean corpus and your overlay, push main, and set data_repo.remote_url.',
  topic_recall: '--recall: search the whole local store (archived papers and the corpus included) for this topic. 0 API calls, 0 tokens; writes Topic_Dives/<date>_recall_<topic>.html.',
  topic_dive: '--topic: local store + OpenAlex (+ IEEE reserve / PubMed), 6 classics + 8 recent papers, Claude synthesis (or 0-token tables), lineage map, and the dashboard\'s 🔎 Topic Dives.',
  drop_topic: '--drop-topic: remove a dive from 🔎 Topic Dives.',
  ai4ic_refresh: 'Saves Step 6, then --ai4ic-refresh: re-scores the 🤖 AI4IC pool with your weighted track keywords, custom keywords, VIPs and taste, pins ai4ic.anchors as 🏛️, re-ranks the board (untouched candidates make room for better ones; at most max_per_track per track, only papers ≥ min_score and the keyword floor; over-cap / below-floor ones go back to the pool), writes 🧮 0-token drafts for new arrivals and rebuilds DASHBOARD.html and AI4IC_BOARD.html. v3.7.0: also the citation trail (+4 for citing an anchor / ✅ / ⭐ AI4IC paper) and arXiv → venue links found in the store. 0 tokens, no searches, a few seconds.',
  check_claude: '--check-claude: one tiny claude -p call (the audit model) to test the sign-in; if it works, the 🧮 fallback drafts are upgraded to full 🤖 digests now (≤ digests_per_day_max) and the dashboard is rebuilt.'};
function runBtn(a, extra, primary, label, cls) {
  return h('button', {class: 'btn' + (primary ? ' primary' : '') + (cls ? ' ' + cls : ''), title: RUN_TIPS[a], 'data-run': a,
    onclick: () => run(a, extra)}, label || D.actions[a]);
}
function lockRun() {  // v3.3.1: a disabled run button says why
  const busy = !!(API && (JOB.running || ACT));
  document.querySelectorAll('[data-run]').forEach(b => {
    if (b.dataset.tip == null) b.dataset.tip = b.title || '';
    b.disabled = busy;
    b.title = busy ? `Disabled while “${ACT ? ACT.what || 'another radar run' : (D.actions[JOB.action] || 'a run')}” is running: it unlocks when that finishes (or ⏹ Stop / Unlock in the console)` : b.dataset.tip;
  });
  const sb = document.getElementById('stopbtn'); if (sb) sb.hidden = !busy;
}
function offBar() {  // v3.3.1: why server actions show commands instead of running, and a way back
  if (API) return null;
  return h('div', {class: 'offbar'}, h('span', {}, '⚪ This page is not connected to the radar server, so ↺ Restore / 🗑 / 🏺 show the terminal command instead of running it.'),
    h('button', {class: 'btn small', onclick: () => reconnect(), title: 'Try the Control Center / sync server again (127.0.0.1 and your LAN / Tailscale hosts)'}, '🔄 Reconnect'));
}
// a run this page didn't start (scheduled task, terminal, another window): stream .run.log until it ends
function streamActive(a) {
  ACT = {id: a.id, next: 0};
  ACT.what = a.what;
  showConsole(`⏳ Already running: ${a.what}`, ['Another radar run holds the lock, so nothing new was started. Its output:']);
  lockRun(); pollActive();
}
async function pollActive() {
  if (!ACT) return;
  let r;
  try { r = await call('GET', '/api/active?since=' + ACT.next, null, 15000); } catch (e) { r = null; }
  if (!ACT) return;
  if (!r || !r.ok || !Array.isArray(r.lines)) {  // v3.3.2: retried with backoff, then /api/config decides
    ACT.fails = (ACT.fails || 0) + 1;
    if (ACT.fails >= 3) { ACT.fails = 0; return recover('the other run'); }
    return setTimeout(pollActive, 1000 * ACT.fails);
  }
  ACT.fails = 0;
  const pre = $('#console');
  if (r.active && r.id !== ACT.id) { ACT = {id: r.id, next: 0, what: r.what}; if (pre) pre.textContent = ''; return pollActive(); }
  if (pre && r.lines.length) {
    const atEnd = pre.scrollTop + pre.clientHeight >= pre.scrollHeight - 20;
    pre.textContent += (pre.textContent ? '\n' : '') + r.lines.join('\n');
    if (atEnd) pre.scrollTop = pre.scrollHeight;
  }
  ACT.next = r.next;
  if (r.active) return setTimeout(pollActive, 1500);
  const t = $('#jobtitle'); if (t) t.textContent = '✅ The other run finished: the buttons work again';
  setBusy(false);
}
function showConsole(title, lines, cmds) {
  const c = $('#c-console'); c.hidden = false;
  const pre = h('pre', {class: 'console', id: 'console'}, (lines || []).join('\n'));
  fill(c, h('h2', {}, h('span', {id: 'jobtitle'}, title), h('button', {class: 'btn small', onclick: () => { c.hidden = true; }}, 'Hide'),
    h('button', {class: 'btn small danger', id: 'stopbtn', hidden: !(API && (JOB.running || ACT)), title: 'End this run now and release the radar lock (v3.3.2)', onclick: () => stopJob()}, '⏹ Stop / Unlock')),
    cmds ? h('div', {}, cmds) : null, cmds ? null : pre);
  c.scrollIntoView({behavior: 'smooth', block: 'nearest'});
}
function cmdRow(text) {
  return h('div', {class: 'cmd'}, h('code', {}, text), h('button', {class: 'btn small', onclick: () => {
    navigator.clipboard && navigator.clipboard.writeText(text).then(() => toast('Copied'), () => toast('Copy failed: select the text'));
  }}, '📋 Copy'));
}
function showCommands(a, extra) {
  const isWin = /Win/.test(navigator.platform || navigator.userAgent);
  const cd = isWin ? `cd /d "${D.here}"` : `cd "${D.here}"`;
  const lines = [];
  if (extra && extra.clone_url) lines.push(`git clone ${extra.clone_url} "${extra.clone_dir || ST.data_repo.default_dir || '../ic-paper-radar-data'}"`);
  lines.push(...D.commands[a]);
  showConsole(`${D.actions[a]}: run these commands`, null, [
    h('p', {class: 'small'}, isDirty() ? '⚠️ First click 💾 Save Config and put the file in the radar folder (replace config.json there). ' : '',
      STARTER ? h('span', {}, 'Easiest: double-click ', h('b', {}, isWin ? 'Start_Radar_GUI.cmd' : 'Start_Radar_GUI.command'),
        ' in the radar folder: it opens this page with working buttons. Or, in a terminal:')
        : 'This page could not reach radar_sync_server.py (PaperRadar_SyncServer). Start it, open this page from the server, or run on the Minisforum:'),
    cmdRow(cd), lines.map(cmdRow)]);
}
async function call(method, path, body, ms) {  // v3.3.2: every request has a time limit (a hung one never stalls a loop)
  const hd = {};
  if (body) hd['Content-Type'] = 'application/json';
  if (API === location.origin) hd['X-Radar-GUI'] = '1';
  if (D.sync && D.sync.token) hd['X-Radar-Token'] = D.sync.token;
  const r = await fetch(API + path, {method, headers: hd, body: body ? JSON.stringify(body) : undefined,
                                     credentials: 'same-origin', cache: 'no-store', signal: AbortSignal.timeout(ms || 90000)});
  let j = {}; try { j = await r.json(); } catch (e) { j = {ok: false, error: `HTTP ${r.status}`}; }
  if (!r.ok && j.ok !== false) j.ok = false;
  return j;
}
async function run(a, extra) {
  if (!API) return showCommands(a, extra);
  if (JOB.running || ACT) return toast('Another radar run is still running');
  if (a === 'sync_data_repo' && !confirm('Full sync pushes your clean corpus' + (S.data_repo.share_tags !== false ? ' and your overlay (peers/' + (ST.data_repo.me || 'you') + '.json)' : ' (tag sharing is off: no peers/' + (ST.data_repo.me || 'you') + '.json)') + ' to your shared repo. Continue?')) return;
  if (a === 'self_update' && !confirm('Update the radar code from GitHub now? config.json, your paper store and output/ are not touched.')) return;
  const body = Object.assign({action: a}, extra || {});
  const dirty = isDirty();
  if (dirty) body.config = collect();
  let r;
  try { r = await call('POST', '/api/run', body); } catch (e) { return alert('The radar server did not answer: ' + e); }
  if (!r.ok && r.already_running) {  // never two runs at once: show the one that is running
    if (r.active) return streamActive(r.active);
    if (r.job) { JOB = {id: r.job.id, next: 0, running: true}; showConsole(`⏳ Already running: ${r.job.label}`, []); lockRun(); return poll(); }
  }
  if (!r.ok) return alert(r.error || 'Failed');
  if (dirty) { baseline = snapshot(); changed(); }
  JOB = {id: r.job.id, next: 0, running: true};
  showConsole(`⏳ ${D.actions[a]}…`, []);
  lockRun(); poll();
}
// v3.3.2: a failed or slow /api/job is retried with backoff; after 5 failures in a row the page asks /api/config
// whether a run is still going, and unlocks its buttons when none is
async function recover(what) {
  let j = null;
  try { j = await call('GET', '/api/config', null, 15000); } catch (e) { j = null; }
  if (!j || !j.ok) { showNote(`⚠️ The radar server isn't answering (${what}): trying again…`); return setTimeout(() => recover(what), 10000); }
  ST = j.status;
  if (j.job && j.job.running) { JOB = {id: j.job.id, next: JOB.id === j.job.id ? JOB.next : 0, running: true, fails: 0}; lockRun(); return poll(); }
  if (j.active) { ACT = null; return streamActive(j.active); }
  const done = j.job && j.job.id === JOB.id && j.job.finished ? j.job : null;
  setBusy(false);
  const t = $('#jobtitle');
  if (t) t.textContent = JOB.stopped ? '⏹ Stopped: the buttons work again' : done ? `${done.rc ? '❌' : '✅'} ${done.label} ${done.rc ? `failed (exit ${done.rc})` : 'finished'} (its output didn't reach this page)` : '✅ No radar run is going on any more: the buttons work again';
}
function showNote(msg) { const pre = $('#console'); if (pre && !pre.textContent.endsWith(msg)) pre.textContent += '\n' + msg; }
function setBusy(on) {  // v3.3.2: the one switch for the page's "a run is going on" state
  if (!on) { JOB.running = false; ACT = null; }
  lockRun();
  if (!on) refresh(true);
}
async function stopJob() {  // v3.3.2: ⏹ Stop / Unlock
  const ext = !!ACT && !JOB.running;
  if (!confirm(ext ? `⏹ Stop “${ACT.what || 'the other radar run'}”?\n\nThis page didn't start it (a scheduled task, a terminal or another window). Stop it anyway and release the radar lock?`
                   : `⏹ Stop “${D.actions[JOB.action] || 'this run'}”?\n\nIt ends now; what it already saved stays, nothing half-written is kept. The radar lock is released.`)) return;
  JOB.stopped = !ext;
  let r; try { r = await call('POST', '/api/cancel_job', {force: ext}, 40000); } catch (e) { r = {ok: false, error: String(e)}; }
  if (!r.ok) return alert('Could not stop it: ' + (r.error || 'no answer'));
  if (r.active) { toast('Still running: ' + r.active.what, 5000); return; }
  if (!(r.job && r.job.running)) { const t = $('#jobtitle'); if (t) t.textContent = '⏹ Stopped: the buttons work again'; setBusy(false); }
}
async function poll() {
  let r;
  try { r = await call('GET', '/api/job?since=' + JOB.next, null, 15000); } catch (e) { r = null; }
  if (!r || !r.ok || !Array.isArray(r.lines)) {
    JOB.fails = (JOB.fails || 0) + 1;
    if (JOB.fails >= 3) { JOB.fails = 0; return recover('job status'); }
    return setTimeout(poll, 1000 * JOB.fails);
  }
  JOB.fails = 0;
  if (r.id !== JOB.id) { JOB.id = r.id; JOB.next = 0; return poll(); }
  const pre = $('#console');
  if (pre && r.lines.length) {
    const atEnd = pre.scrollTop + pre.clientHeight >= pre.scrollHeight - 20;
    pre.textContent += (pre.textContent ? '\n' : '') + r.lines.join('\n');
    if (atEnd) pre.scrollTop = pre.scrollHeight;
  }
  JOB.next = r.next; JOB.running = r.running; JOB.rc = r.rc; JOB.action = r.action; lockRun();
  if (r.running) return setTimeout(poll, 1000);
  const t = $('#jobtitle'); if (t) t.textContent = JOB.stopped ? '⏹ Stopped: the buttons work again' : (r.rc ? '❌ ' : '✅ ') + (r.label || '') + (r.rc ? ` failed (exit ${r.rc})` : ' finished');
  if (r.action === 'self_update' && !r.rc) { toast('⬆️ Updated: reloading…', 3000); return setTimeout(() => location.reload(), 1500); }
  setBusy(false);
  if (['pull_data_repo', 'sync_data_repo', 'clone_data_repo', 'init_data_repo'].includes(r.action)) checkUpdates(false);
  if (r.action === 'check_claude') { checkUpdates(false); refresh(true).then(() => { renderAdvanced(); renderStatus(); }, () => {}); }
  if (r.action === 'ai4ic_refresh') refresh(true).then(() => renderStatus(), () => {});  // v3.6.0
}
async function refresh(quiet) {
  if (!API) return;
  const j = await call('GET', '/api/config');
  if (!j.ok) return quiet ? null : toast(j.error || 'Could not reload');
  ST = j.status;
  const clean = !isDirty();  // v3.3.1: decided once, before S is replaced (a retire / restore changes config.json)
  if (clean) { S = j.editable; buildKW(); }
  renderAll(); if (clean) { baseline = snapshot(); changed(); }
}

// ---------- 2. themes & keywords ----------
function movePrompt(list, i) {
  const names = KW.pillars.map((p, n) => `${n + 1} = ${p.name || '(unnamed)'}`).join('\n');
  const v = prompt(`Move “${list[i][0]}” to pillar number (0 = not under a pillar):\n${names}`);
  if (v === null) return; const n = parseInt(v, 10);
  if (!(n >= 0 && n <= KW.pillars.length)) return alert('No such pillar');
  const [it] = list.splice(i, 1);
  (n ? KW.pillars[n - 1].kws : KW.loose).push(it); renderThemes(); changed();
}
function allKeys() { return [KW.loose, ...KW.pillars.map(p => p.kws), ...KW.orphans.map(o => o.kws)].flat().map(x => x[0]); }
function kwOpts(list) {
  return {weights: true, placeholder: 'keyword or re:label::regex', size: 24, move: i => movePrompt(list, i),
    taken: v => allKeys().includes(v) ? `“${v}” is already under another pillar: a keyword belongs to one pillar.` : null,
    check: v => v.startsWith('re:') && !/^re:[^:]+::.+/.test(v) ? 'A regex keyword looks like re:<label>::<regex>' : null,
    after: () => renderPillarCounts()};
}
function renderPillarCounts() { document.querySelectorAll('[data-pcount]').forEach(e => { const k = +e.dataset.pcount; e.textContent = `${(k ? KW.pillars[k - 1].kws : KW.loose).length} keywords`; }); }
function renderThemes() {
  const FIX = D.fixed_pillars || 0;
  const ps = KW.pillars.map((p, i) => {
    const head = i >= FIX
      ? [h('span', {class: 'num'}, `P${i + 1}`),
         ta({class: 'in name', value: p.name, placeholder: 'Pillar name, e.g. Precision SAR ADCs', oninput: e => { p.name = e.target.value; changed(); }}, {single: ' '}),
         h('input', {class: 'in short', value: p.short, maxlength: 24, placeholder: 'short label', title: '1–2 words for phones and the Pillar column (optional)', oninput: e => { p.short = e.target.value; changed(); }}),
         h('button', {class: 'btn small', title: 'Move up', disabled: i === FIX, onclick: () => { KW.pillars.splice(i - 1, 0, ...KW.pillars.splice(i, 1)); renderThemes(); changed(); }}, '↑'),
         h('button', {class: 'btn small', title: 'Move down', disabled: i === KW.pillars.length - 1, onclick: () => { KW.pillars.splice(i + 1, 0, ...KW.pillars.splice(i, 1)); renderThemes(); changed(); }}, '↓'),
         pillarActs(i)]
      : [h('span', {class: 'num'}, `P${i + 1}`), h('b', {class: 'name'}, p.name.replace(/^Pillar\s*\d+\s*[—–-]\s*/, '')), p.short ? h('span', {class: 'tag'}, p.short) : null];
    return h('div', {class: 'pillar'}, h('div', {class: 'ph'}, head, h('span', {class: 'muted small', 'data-pcount': i + 1})), chips(p.kws, kwOpts(p.kws)));
  });
  const loose = (KW.loose.length || !KW.pillars.length) ? h('div', {class: 'pillar'}, h('div', {class: 'ph'}, h('b', {}, 'Not under a pillar'),
      h('span', {class: 'muted small'}, '(they score, but don\'t pick a pillar)'), h('span', {class: 'muted small', 'data-pcount': 0})), chips(KW.loose, kwOpts(KW.loose))) : null;
  const orph = KW.orphans.map(o => h('div', {class: 'pillar'}, h('div', {class: 'ph'}, h('b', {}, `Heading _pillar${o.n}_ (no pillar ${o.n})`),
      h('span', {class: 'muted small'}, 'kept as they are; add a pillar or move them')), chips(o.kws, kwOpts(o.kws))));
  fill($('#c-themes'), 
    h('h2', {}, '🎯 My Research Themes & Keywords'),
    h('p', {class: 'muted small'}, 'Click a weight to change it; ⇄ moves a keyword to another pillar.'),
    howBox('A paper\'s score is the sum of the weights of the keywords in its title, abstract and index terms (word match, case-insensitive unless ALL CAPS; a space or hyphen matches either; plurals match). The pillar with the most hits files it. Weights: 5 = defining term, 3–4 = strong, 1–2 = generic. ',
      h('span', {class: 'tip', title: 're:<label>::<regex> is a raw (Python) regular expression, case-sensitive unless it starts with (?i). The label is what the report shows.'}, 'Regex keywords?')),
    h('div', {class: 'row'}, h('button', {class: 'btn primary', disabled: KW.pillars.length >= D.max_pillars, onclick: () => addPillarWizard()}, '＋ Add New Pillar (Guided)'),
      h('span', {class: 'muted small'}, 'name, anchors and seed words → 🪄 planned keywords for the new pillar only → its first 10 candidates')),
    ps, loose, orph,
    true ? h('div', {class: 'row'}, h('button', {class: 'btn', disabled: KW.pillars.length >= D.max_pillars, onclick: () => {
      KW.pillars.push({name: '', short: '', marker: null, kws: []}); renderThemes(); changed();
      const ins = document.querySelectorAll('.pillar .name'); if (ins.length) ins[ins.length - 1].focus(); }}, '＋ Add pillar'),
      h('span', {class: 'muted small'}, `Up to ${D.max_pillars}. Saving a new order renumbers the pillars; their papers (pinned or filed by a cached digest) move with them.`)) : null,
    h('div', {class: 'grid2'},
      h('div', {}, h('h3', {}, '🚫 Negative keywords ', h('span', {class: 'tip muted small', title: 'Off-topic terms. A negative keyword zeroes a paper with no positive keyword hit; with a hit (or a title matching the override) it only costs negative_penalty.'}, 'ⓘ')),
        chips(S.negative_keywords, {placeholder: 'e.g. phased array'})),
      h('div', {}, h('h3', {}, '🌍 Beyond-IEEE themes ', h('span', {class: 'tip muted small', title: 'beyond_ieee.key1_themes: application themes of your research (e.g. wearable, implantable, 6G). Empty = the Nature/Science board stays off.'}, 'ⓘ')),
        chips(S.key1_themes, {placeholder: 'e.g. wearable'}))),
    h('h3', {}, 'Negative override (regex on the title) ', h('span', {class: 'tip muted small', title: 'When the title matches, a negative keyword only costs negative_penalty instead of zeroing the paper. Python regex; (?i) = case-insensitive. Empty = off.'}, 'ⓘ')),
    ta({class: 'in wide mono', value: S.negative_override, placeholder: '(?i)harvest|temperature sensor|…', oninput: e => { S.negative_override = e.target.value; changed(); }}, {single: ''}),
    h('div', {class: 'row'}, h('label', {}, 'min_score ', h('input', {class: 'in w', type: 'number', min: 0, max: 1000, step: 1, value: S.min_score,
      oninput: e => { S.min_score = Number(e.target.value); changed(); }})), h('span', {class: 'muted small'}, 'papers below this score never become candidates (default 5).')),
    h('div', {class: 'row'}, h('label', {title: 'catch_up.since (stored as YYYY-01-01 for a plain year)'}, '⏪ Weekly Catch-up & Seed earliest year ',
      h('input', {class: 'in w6', value: /-01-01$/.test(S.catch_up_since || '') ? S.catch_up_since.slice(0, 4) : (S.catch_up_since || ''), placeholder: '2025',
        onchange: e => { const v = e.target.value.trim();
          if (/^(19[5-9]\d|20\d\d|2100)$/.test(v)) S.catch_up_since = v + '-01-01';
          else if (/^\d{4}-\d\d-\d\d$/.test(v)) S.catch_up_since = v;
          else { alert('A year like 2025, or a date like 2025-01-01'); e.target.value = (S.catch_up_since || '').slice(0, 4); return; }
          changed(); }})),
      h('span', {class: 'muted small'}, 'Weekly runs fetch the newest papers (last 7 days); ⏪ Catch-up and Seed Pillars also pull high-scoring corpus papers published since this year.')));
  renderPillarCounts();
  renderPlan();
  renderAi4ic();
}

// ---------- 🔎 Topic Deep-Dive & Local Recall (v3.0.6, topic.py) ----------
let TQ = (() => { try { return localStorage.getItem('paper_radar_topic_q') || ''; } catch (e) { return ''; } })(), TZERO = false, TLAST = null;
const topicSlug = q => q.toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-+|-+$/g, '').slice(0, 60);
const pyCmd = () => ((D.commands.daily || [])[0] || 'python briefing.py').split(' briefing.py')[0];
function topicStatic(lines) {
  const isWin = /Win/.test(navigator.platform || navigator.userAgent);
  showConsole('Run this in a terminal', null, [h('p', {class: 'small'}, 'This page was opened as a file: start ',
    h('b', {}, STARTER ? (isWin ? 'Start_Radar_GUI.cmd' : 'Start_Radar_GUI.command') : 'radar_sync_server.py'),
    ' for one-click runs, or run in the radar folder:'), cmdRow(isWin ? `cd /d "${D.here}"` : `cd "${D.here}"`), lines.map(cmdRow)]);
}
// v3.4.2: ① Short Title + ② Scope paragraph (+ seed DOIs) → 🪄 planned concept groups (editable chips) → run
let TF = (() => { try { return JSON.parse(localStorage.getItem('paper_radar_topic_form') || 'null'); } catch (e) { return null; } })()
  || {title: '', prompt: TQ || '', seeds: '', spec: null, info: null, edited: false};
let TPLAN_T = 0, TPLAN_BUSY = false;
function tfSave() { try { localStorage.setItem('paper_radar_topic_form', JSON.stringify(Object.assign({}, TF, {info: null}))); } catch (e) {} }
function tfSeeds() { return (TF.seeds || '').split(/[\s,;]+/).map(cleanDoi).filter(d => /^10\.\d{4,9}\/\S+$/.test(d)); }
// v3.4.3: ✨ AI planning is the default whenever the Claude CLI is there and 0-Token Fast Mode is off (and Claude AI is
// not 🧮 Draft in Step 5); the 0-token splitter is the fallback (no CLI, or the box ticked) or an explicit 🪄 click.
function useAI() { return !!((ST.env || {}).has_claude && claudeOn() && !TZERO); }
function planModel() { return (ST.env || {}).plan_model || 'sonnet'; }
function planKey() { return JSON.stringify([(TF.title || '').trim(), (TF.prompt || '').trim(), tfSeeds()]); }
async function planTopic(ai, quiet) {  // 🪄 0 tokens, or ✨ one claude.plan_model call; quiet = the live debounce. → planned?
  if (!API) { if (!quiet) alert('Planning needs the Control Center server (start Start_Radar_GUI or the radar server).'); return false; }
  if (!(TF.prompt || '').trim() && !(TF.title || '').trim()) { if (!quiet) alert('Write a scope paragraph first.'); return false; }
  if (TPLAN_BUSY) return false; TPLAN_BUSY = true;
  const st = $('#tplanstate'); if (st) st.textContent = ai ? `✨ Asking Claude (${planModel()})…` : '🪄 Planning…';
  const key = planKey();
  let r; try { r = await call('POST', '/api/topic_plan', {prompt: TF.prompt, title: TF.title, seeds: tfSeeds(), ai: !!ai}, ai ? 320000 : 20000); }
  catch (e) { r = {ok: false, error: String(e)}; } finally { TPLAN_BUSY = false; }
  if (!r.ok) {
    const st2 = $('#tplanstate'); if (st2) st2.textContent = '⚠️ ' + (r.error || 'no answer');
    if (!quiet) alert('Not planned: ' + (r.error || 'no answer') + (ai ? '\n\nTick “0-Token Fast Mode” to plan and run without Claude.' : ''));
    return false;
  }
  TF.spec = r.spec; TF.info = r.info; TF.edited = false; TF.planKey = key;
  if (!(TF.title || '').trim() || ai) TF.autoTitle = r.spec.title;
  tfSave(); renderTopic();
  toast(ai ? `✨ Concepts extracted by Claude (${r.spec.source || planModel()}): check the 🔒 defining concept, then run` : '🪄 Concepts planned (0 tokens)', 3500);
  return true;
}
async function recount() {  // after a chip edit: hits and the pool estimate for the edited spec
  if (!API || !TF.spec || !(TF.spec.core || []).length) return renderTopic();
  let r; try { r = await call('POST', '/api/topic_plan', {spec: specOut()}, 20000); } catch (e) { r = null; }
  if (r && r.ok) TF.info = r.info;
  tfSave(); renderTopic();
}
function specOut() {
  const s = TF.spec || {};
  return {title: (TF.title || '').trim() || s.title || '', prompt: TF.prompt || '', core: s.core || [],
          required: Array.isArray(s.required) ? s.required : ((s.core || []).length ? [0] : []), boosters: s.boosters || [],
          exclude: s.exclude || [], power_nw: s.power_nw || null, seeds: tfSeeds().length ? tfSeeds() : (s.seeds || [])};
}
function chipRow(label, tip, items, hits, cls, onDel, onAdd, ph, lock) {  // lock (v3.4.3): {on: i => bool, toggle: i => …}
  const add = h('input', {class: 'in w14', placeholder: ph, 'aria-label': label,
    onkeydown: e => { if (e.key === 'Enter' && e.target.value.trim()) { e.preventDefault(); onAdd(e.target.value.trim()); } }});
  return h('div', {class: 'tplanrow'}, h('span', {class: 'tplabel', title: tip}, label),
    h('span', {class: 'chips'}, items.map((it, i) => h('span', {class: 'chip ' + cls + (hits && hits[i] === 0 ? ' zero' : '') + (lock && lock.on(i) ? ' locked' : ''), title: hits && hits[i] != null ? `${fmt(hits[i])} papers in your store` + (hits[i] === 0 ? ': check the spelling' : '') : ''},
      lock ? h('button', {title: lock.on(i) ? '🔒 Required: every paper must match this group (click to unlock)' : '🔓 Click to make this group required (the defining concept)',
                          'aria-pressed': lock.on(i) ? 'true' : 'false', onclick: () => lock.toggle(i)}, lock.on(i) ? '🔒' : '🔓') : null,
      h('span', {class: 't'}, Array.isArray(it) ? it.join(' | ') : it),
      hits && hits[i] != null ? h('span', {class: 'muted small'}, hits[i] === 0 ? ' ⚠️ 0' : ` ${fmt(hits[i])}`) : null,
      h('button', {title: 'Remove', onclick: () => onDel(i)}, '×'))), add));
}
function topicRun(a) {
  const tp0 = S.topic || {};
  // v3.4.3: with the Claude CLI and 0-Token Fast Mode off, a dive runs on ✨ AI-planned concepts: plan first when there is
  // no plan yet, the plan is a 0-token one, or the title / scope / seeds changed since (chips you edited are kept as they are)
  if (API && useAI() && !TF.edited && ((TF.prompt || '').trim() || (TF.title || '').trim()) &&
      (!TF.spec || (TF.spec.source || '0-token') === '0-token' || TF.planKey !== planKey())) {
    planTopic(true).then(ok => { if (ok) topicRun(a); });
    return;
  }
  if (TF.spec && (TF.spec.core || []).length) {  // v3.4.2: the planned dive
    const spec = specOut(), title = spec.title;
    if (!title) return alert('Give the dive a short English title (① Topic Title), or plan the concepts first.');
    if (!/^[A-Za-z0-9µμ][A-Za-z0-9µμ .,'\/+()&:-]*$/.test(title)) return alert('The title must be a short English label (letters, digits, - / &).');
    const zero = TZERO || !claudeOn();
    TLAST = {a, q: title, slug: topicSlug(title)};
    if (!API) return topicStatic([`${pyCmd()} briefing.py ${a === 'topic_recall' ? '--recall' : '--topic'} "${title.replace(/"/g, "'")}" --topic-title "${title.replace(/"/g, "'")}"` +
                                  (+tp0.min_year > 1900 ? ` --min-year ${tp0.min_year}` : '') + (a === 'topic_dive' && zero ? ' --no-claude' : '') +
                                  '   (the planned concepts need the Control Center server; this runs on the title only)']);
    const years = {min_year: +tp0.min_year || 0, split_year: +tp0.recent_from_year || 2023};
    if (years.min_year && years.min_year > years.split_year) return alert('The earliest year must not be after the classic / recent split year.');
    return run(a, {query: title, title, title_raw: title, spec, zero, ...years, ...(a === 'topic_dive' && TF.replace ? {replace: TF.replace} : {})});
  }
  const q = (TF.title || TF.prompt || TQ || '').replace(/\s+/g, ' ').trim();
  if (q.length < 3) return alert('Write a title or a scope paragraph first (then 🪄 Plan Concepts).');
  const zero = TZERO || !claudeOn();
  TLAST = {a, q, slug: topicSlug(q)};
  const ty = S.topic || {};
  if (!API) return topicStatic([`${pyCmd()} briefing.py ${a === 'topic_recall' ? '--recall' : '--topic'} "${q.replace(/"/g, "'")}"` +
                                (+ty.min_year > 1900 ? ` --min-year ${ty.min_year}` : '') +
                                (a === 'topic_dive' && ty.recent_from_year ? ` --split-year ${ty.recent_from_year}` : '') +
                                (a === 'topic_dive' && zero ? ' --no-claude' : '')]);
  const tp = S.topic || {}, years = {min_year: +tp.min_year || 0, split_year: +tp.recent_from_year || 2023};
  if (years.min_year && years.min_year > years.split_year) return alert('The earliest year must not be after the classic / recent split year.');
  run(a, {query: q, zero, ...years});
}
function editDive(t) {  // v3.4.2: ✏️ Edit / Re-run: the dive's title, scope, years and planned concepts back into the form
  TF = {title: t.title || t.query, prompt: t.prompt || t.query, seeds: ((t.spec || {}).seeds || []).join(' '), spec: t.spec ? Object.assign({title: t.title || t.query}, t.spec) : null, info: null, edited: !!t.spec,
        replace: t.slug};  // v3.4.4: running it again replaces this dive; a new title is saved as a new dive
  const tp = S.topic = S.topic || {};
  if (t.years && t.years.split_year) { tp.min_year = t.years.min_year || 0; tp.recent_from_year = t.years.split_year; changed(); }
  tfSave(); renderTopic(); openTo('#c-topic', '#ttitle');
  if (TF.spec) { TF.planKey = planKey(); recount(); } else if (!useAI()) planTopic(false, true);  // v3.4.3: AI plans on Run
  toast(`✏️ “${t.query}” loaded: change what you like, then run it again (same title = the dive is replaced)`, 6000);
}
function dropTopic(t) {
  if (!API) return topicStatic([`${pyCmd()} briefing.py --drop-topic ${t.slug}`]);
  if (!confirm(`🗑 Delete the topic dive “${t.query}” (${t.date}) for good?\n\n• Its report files (Topic_Dives/${t.date}_${t.slug}.md / .html) are deleted.\n• Its papers you never marked, noted or pinned go back to the corpus; ✅ / ⭐ / 🏷️ / 📌 papers keep everything.\n\n🏺 Retire instead keeps the dive and its report as an antique.`)) return;
  run('drop_topic', {slug: t.slug});
}
function retireTopic(t, back) {  // v3.0.8: 🏺 Retire as Antique / ↺ Restore (non-destructive)
  const a = back ? 'unretire_topic' : 'retire_topic';
  if (!API) return topicStatic([`${pyCmd()} briefing.py --${back ? 'unretire' : 'retire'}-topic ${t.slug}`]);
  run(a, {slug: t.slug});
}
function seedWords(q) {
  return q.split(/[,;]|\b(?:and|focusing on|focused on|with|for|in|of|on|using|via|towards?)\b/i)
    .map(s => s.replace(/\s+/g, ' ').trim()).filter(s => s.length > 2).join(', ');
}
let TPT = 0;
function topicPreview() {  // v3.0.7: the concept groups topic.py will search for (AND of ORs), as you type
  clearTimeout(TPT);
  TPT = setTimeout(async () => {
    const el = $('#topicgroups'); if (!el || !API) return;
    const q = (TQ || '').trim(); if (q.length < 3) { el.textContent = ''; return; }
    let r; try { r = await call('GET', '/api/topic_parse?q=' + encodeURIComponent(q)); } catch (e) { return; }
    if (!r.ok) return;
    if (!r.groups.length) { el.textContent = 'No concept words found: add a few specific terms.'; return; }
    const hits = r.hits || [];  // v3.4.1: local FTS5 hits per concept group; 0 = probably a typo
    const zero = r.groups.filter((g, i) => hits[i] === 0).map(g => g[0]);
    fill(el, 'Concept groups (a paper needs all but one): ', r.groups.map((g, i) => [i ? ' AND ' : '',
      h('span', {class: hits[i] === 0 ? 'warn' : ''}, '(' + g.join(' | ') + ')'),
      hits[i] == null ? '' : hits[i] === 0 ? h('b', {class: 'warn'}, ' ⚠️ 0 local hits — check spelling?') : h('span', {class: 'muted'}, ` [${fmt(hits[i])}]`)]),
      r.limit_nw ? ` · power ≤ ${r.limit_nw} nW boosts relevance` : '',
      zero.length ? h('div', {class: 'warn'}, `⚠️ ${zero.join(', ')}: not in any paper of your store. A dive needs all concepts but one, so a misspelt word can leave it empty.`) : null);
  }, 350);
}
function promoteDive(t) {
  const name = t.query.length > 60 ? t.query.slice(0, 59).replace(/\s+\S*$/, '') + '…' : t.query;
  addPillarWizard({name: name.charAt(0).toUpperCase() + name.slice(1), seeds: seedWords(t.query), anchors: t.classics.slice(0, 6)});
}

// ---------- 🏺 Retire a pillar (v3.0.8, retire.py): a pillar saved in config.json, nothing else unsaved ----------
function savedPillar(i) { return i < S.pillars.length && (KW.pillars[i].name || '').trim() === (S.pillars[i] || '').trim(); }
function retirePillar(i) {
  const p = KW.pillars[i], n = i + 1;
  if (KW.pillars.length <= 1) return alert('This is the only pillar: add another before retiring it.');
  if (isDirty()) return alert('Save (💾) or reload your other changes first: retiring renumbers the pillars after this one.');
  if (!API) return showConsole('Run this in a terminal', null, [cmdRow(`${pyCmd()} briefing.py --retire-pillar ${n}`)]);
  if (!confirm(`🏺 Retire pillar ${n} “${p.name}” as an antique?\n\n• Its papers keep a 🏺 badge with their marks, ⭐, notes and digests (dashboard → 📅 Weekly Brief → 🏺 Antiques).\n` +
               `• Its unreviewed candidates go back to the corpus; its ${p.kws.length} keywords leave config.json (a copy is kept in _system/retired_pillars_config.json).\n` +
               `• Pillars after it move up one number. A new pillar ${n} later never mixes with these papers.`)) return;
  run('retire_pillar', {pillar: n});
}
function deletePillar(i) {  // v3.3.1: 🗑 Delete (no 🏺 antique); an unsaved draft row just goes
  const p = KW.pillars[i], n = i + 1;
  if (!savedPillar(i)) {
    if (!confirm(`Remove the new (unsaved) pillar ${n} “${p.name || 'unnamed'}” and its ${p.kws.length} keywords?`)) return;
    KW.pillars.splice(i, 1); renderThemes(); changed(); return;
  }
  if (KW.pillars.length <= 1) return alert('This is the only pillar: add another before deleting it.');
  if (isDirty()) return alert('Save (💾) or reload your other changes first: deleting renumbers the pillars after this one.');
  if (!API) return showConsole('Run this in a terminal', null, [cmdRow(`${pyCmd()} briefing.py --delete-pillar ${n}`)]);
  if (!confirm(`🗑 Delete pillar ${n} “${p.name}”?\n\nUnlike 🏺 Retire, no 🏺 Antiques collection is kept:\n` +
               `• its ${p.kws.length} keywords leave config.json (a copy goes to _system/deleted_pillars_config.json);\n` +
               `• its unreviewed candidates go back to the corpus;\n• papers you ✅ selected, ⭐ cited, 🏷️ noted or 📌 pinned stay in the store, Selected and Cite views (without a pillar);\n` +
               `• pillars after it move up one number.\n\nOK = delete · Cancel = keep it (🏺 Retire keeps everything as an antique)`)) return;
  run('delete_pillar', {pillar: n});
}
function restorePillar(a) {  // v3.3.1: ↺ Restore a 🏺 antique pillar
  if (isDirty()) return alert('Save (💾) or reload your other changes first.');
  if (!API) return showConsole('Run this in a terminal', null, [cmdRow(`${pyCmd()} briefing.py --unretire-pillar "${a.key}" --rescore --seed-pillars 5 --no-claude`)]);
  if (KW.pillars.length >= D.max_pillars) return alert(`Already ${KW.pillars.length} pillars (the most): retire or delete one first.`);
  if (!confirm(`↺ Restore “${a.name}” (🏺 ${a.key}) as pillar ${KW.pillars.length + 1}?\n\nIts label and saved keywords go back into config.json, its ${a.papers} papers lose the 🏺 stamp and are filed under it, then the radar re-scores and refills its candidates (0 tokens).`)) return;
  run('unretire_pillar', {key: a.key});
}
function dropAntique(a) {  // v3.3.1: 🗑 Drop Antique Tag
  if (!API) return showConsole('Run this in a terminal', null, [cmdRow(`${pyCmd()} briefing.py --drop-antique-pillar "${a.key}"`)]);
  if (!confirm(`🗑 Drop the 🏺 tag “${a.key}” (${a.name})?\n\nIts ${a.papers} papers keep their marks, ⭐, notes and digests but lose the 🏺 badge and leave 🏺 Antiques; ↺ Restore is no longer possible (its keywords stay in _system/retired_pillars_config.json).`)) return;
  run('drop_antique_pillar', {key: a.key});
}
function antiquePillars() {  // v3.3.1: 🏺 Retired / Antique Pillars with ↺ Restore and 🗑 Drop Antique Tag
  const A = (ST.topics || {}).antique_pillars || [];
  if (!A.length) return null;
  return h('div', {class: 'antlist'}, h('div', {class: 'ph'}, h('b', {}, `🏺 Retired / Antique Pillars (${A.length})`),
      h('span', {class: 'muted small'}, ' their papers keep a 🏺 badge (dashboard → 📅 Weekly Brief → 🏺 Antiques)')),
    offBar(),
    A.map(a => h('div', {class: 'arow'}, h('b', {}, `🏺 ${a.key}`), h('span', {class: 'small'}, a.name),
      h('span', {class: 'muted small'}, `· was P${a.id} · ${a.papers} papers · retired ${a.retired_at}`),
      h('button', {class: 'btn small primary', 'data-run': 'unretire_pillar', title: 'Bring it back as the last pillar with its keywords and papers', onclick: () => restorePillar(a)}, '↺ Restore'),
      h('button', {class: 'btn small danger', 'data-run': 'drop_antique_pillar', title: 'Forget the 🏺 tag (papers keep their marks and notes)', onclick: () => dropAntique(a)}, '🗑 Drop Antique Tag'))));
}
function pillarActs(i) {  // v3.3.1: 🏺 Retire / 🗑 Delete on every pillar (P1–P4 included)
  const saved = savedPillar(i);
  return h('span', {class: 'pact'},
    saved ? h('button', {class: 'btn small', 'data-run': 'retire_pillar', title: '🏺 Retire as Antique: its papers keep a 🏺 badge, marks, notes and digests; its keywords leave config.json (saved in _system/retired_pillars_config.json, ↺ Restore brings them back); pillars after it move up one number',
                         onclick: () => retirePillar(i)}, '🏺 Retire') : null,
    h('button', {class: 'btn small danger', 'data-run': saved ? 'delete_pillar' : null, title: saved ? '🗑 Delete: no 🏺 antique; unreviewed candidates go back to the corpus, ✅ / ⭐ / 🏷️ / 📌 papers stay' : 'Remove this new (unsaved) pillar',
                       onclick: () => deletePillar(i)}, saved ? '🗑 Delete' : '🗑'));
}

// ---------- ＋ Add New Pillar (Guided), v3.0.7: one new pillar P<N+1>; P1..P<N> stay byte-for-byte as they are ----------
let PLAST = null;  // {n, name} of the pillar the last wizard created (result line in 🪄 Quick Keyword Setup)
function pillarResult() {
  const done = !JOB.running && JOB.action === 'add_pillar';
  return h('div', {class: 'row topicres'}, h('span', {class: 'small'}, done ? (JOB.rc ? `❌ P${PLAST.n} · ${PLAST.name}: the run failed (see the console)` : `✅ P${PLAST.n} · ${PLAST.name} is ready: re-scored and seeded`) : `⏳ P${PLAST.n} · ${PLAST.name}: re-scoring and seeding…`),
    done && !JOB.rc ? h('a', {class: 'btn small primary', href: `DASHBOARD.html#pillar${PLAST.n}`, target: '_blank'}, `📊 Open DASHBOARD → 📅 Weekly Brief → P${PLAST.n}`) : null);
}
function addPillarWizard(pre) {
  pre = pre || {};
  if (KW.pillars.length >= D.max_pillars) return alert(`You already have ${D.max_pillars} pillars: remove one first.`);
  const n = KW.pillars.length + 1;
  const nameIn = ta({class: 'in wide', value: pre.name || '', placeholder: 'Full pillar name, e.g. SAR ADCs for Body-Sensor Networks'}, {single: ' '});
  const shortIn = h('input', {class: 'in short', maxlength: 24, value: pre.short || '', placeholder: 'short label (optional)', title: `Shown as P${n} · <label> on phones and in the Pillar column`});
  const anchIn = ta({class: 'in wide mono', rows: 2, value: (pre.anchors || []).join('\n'), placeholder: '1–6 anchor DOIs (optional): one per line, or comma-separated. Papers that define this pillar'});
  const seedIn = ta({class: 'in wide', value: pre.seeds || '', placeholder: 'a few rough seed words, comma-separated or one per line: SAR ADC, body sensor network, energy-efficient'});
  const out = h('div', {class: 'planbody'});
  const owned = new Map(); KW.pillars.forEach((p, i) => p.kws.forEach(([k]) => owned.set(k.toLowerCase(), i + 1))); KW.loose.forEach(([k]) => owned.set(k.toLowerCase(), 0));
  let plan = null, picks = [], vipPicks = [], ov = null;
  const dois = () => anchIn.value.split(/[\s,;]+/).map(cleanDoi).filter(Boolean);
  const step3 = r => {
    plan = r; picks = []; vipPicks = [];
    const pl = r.pillars[0], rows = pl.keywords.map(x => {
      const own = owned.get(x.k.toLowerCase());
      const box = h('input', {type: 'checkbox'}); box.checked = own === undefined; box.disabled = own !== undefined;
      const w = h('input', {class: 'in w wsel w' + x.w, type: 'number', min: -20, max: 20, step: 1, value: x.w,
                           oninput: e => { e.target.className = 'in w wsel w' + Math.max(1, Math.min(5, Math.round(Number(e.target.value) || 1))); }});
      if (own === undefined) picks.push({x, box, w});
      const rx = x.k.startsWith('re:');
      return h('tr', {class: own !== undefined ? 'muted' : ''}, h('td', {}, box), h('td', {}, w),
        h('td', {}, rx ? h('span', {title: x.k}, h('code', {}, x.k.slice(3).split('::')[0]), h('span', {class: 'muted small'}, ' unit regex' + (x.what ? ' · ' + x.what : '')))
                       : h('b', {}, x.k), x.kind === 'seed' ? h('span', {class: 'tag'}, 'your seed') : null,
          own !== undefined ? h('span', {class: 'tag'}, own ? `owned by P${own}: left as it is` : 'already a keyword: left as it is') : null),
        h('td', {class: 'small muted'}, `${x.why} · ${x.s}/${x.n_s} seed papers · ${fmt(x.b)}/${fmt(x.store)} in store`));
    });
    const no = r.negative_override || {};
    const ovBox = h('input', {type: 'checkbox'}); ovBox.checked = !!no.suggest && no.merged !== no.current;
    const ovIn = ta({class: 'in wide mono', value: no.merged || ''}, {single: ''}); ov = {ovBox, ovIn};
    const vips = (r.vip_authors || []).filter(v => !S.vip_authors.some(x => x.toLowerCase() === v.name.toLowerCase())).map(v => {
      const box = h('input', {type: 'checkbox'}); box.checked = true; vipPicks.push({v, box});
      return h('label', {class: 'chip', title: `${v.seed_papers} of their ${v.store} papers in your store are seed papers`}, box, ` ${v.name} `, h('span', {class: 'muted small'}, v.store ? `(${v.seed_papers}/${v.store})` : `(${v.score})`)); });
    const missing = (r.anchors || []).filter(a => a.source === 'missing');
    fill(out, h('h3', {}, `Step 3 · Review P${n}'s keywords, then create it`),
      h('p', {class: 'small muted'}, `${pl.seed_papers} seed papers (${pl.anchors.length} anchors) · ${fmt(r.store_papers)} papers in your store. Keywords of P1–P${n - 1} are never changed: ones they already own are greyed out.`),
      r.calibration ? h('p', {class: 'small ' + (r.calibration.added > 0.12 * r.store_papers ? 'warn' : 'ok')}, `📏 With these weights the new pillar adds ≈ ${fmt(r.calibration.added || 0)} papers at the threshold (your current keywords pass ${fmt(r.calibration.base || 0)}), covering ${Math.round(r.calibration.seed_cover * 100)} % of its seed papers.`) : null,
      missing.length ? h('p', {class: 'small warn'}, `Not found (neither in your store nor on OpenAlex): ${missing.map(a => a.doi).join(', ')}`) : null,
      pl.examples.length ? h('details', {class: 'small muted'}, h('summary', {}, 'seed papers it learned from'), h('ul', {}, pl.examples.map(t => h('li', {}, t)))) : null,
      rows.length ? h('table', {class: 'mini plantab'}, h('tbody', {}, rows)) : h('p', {class: 'warn small'}, 'No suggestions: add seed words or anchors.'),
      h('h3', {}, '🛡️ negative_override additions'), h('label', {class: 'row'}, ovBox, ovIn),
      h('h3', {}, '👤 Specialist VIP authors'), vips.length ? h('div', {class: 'chips'}, vips) : h('p', {class: 'muted small'}, 'none'));
    $('#wizgo').hidden = false;
  };
  const planIt = async () => {
    const name = nameIn.value.replace(/\s+/g, ' ').trim();
    if (!name) return alert('Step 1: give the new pillar a name.');
    if (KW.pillars.some(p => p.name.trim().toLowerCase() === name.toLowerCase())) return alert('A pillar with that name already exists.');
    const an = dois(), bad = an.filter(d => !/^10\.\d{4,9}\/\S+$/.test(d));
    if (bad.length) return alert('Not a DOI: ' + bad.join(', '));
    if (an.length > 6) return alert('At most 6 anchor DOIs here.');
    const seeds = seedIn.value.split(/[,;\n]+/).map(x => x.trim()).filter(Boolean);
    if (!seeds.length && !an.length) return alert('Step 1: add a few rough seed words or 1–6 anchor DOIs.');
    if (!API) return alert('The guided flow needs the Control Center server: start Start_Radar_GUI (or open this page from the radar server).');
    const b = $('#wizplan'); b.disabled = true; b.textContent = '🪄 Planning… (reading your store)';
    let r;
    try { r = await call('POST', '/api/plan_keywords', {pillars: [{name, seeds}], anchors: an}); } catch (e) { r = {ok: false, error: String(e)}; }
    b.disabled = false; b.textContent = '🪄 Auto-Plan Keywords for This New Pillar';
    if (!r.ok) return alert('Planner: ' + (r.error || 'failed'));
    step3(r);
  };
  const create = () => {
    if (!plan) return;
    if (JOB.running || ACT) return toast('Another radar run is still running');
    const name = nameIn.value.replace(/\s+/g, ' ').trim(), an = dois();
    const kws = picks.filter(p => p.box.checked).map(p => [p.x.k, Number(p.w.value)]).filter(([, w]) => isFinite(w) && w >= -20 && w <= 20 && w !== 0);
    if (!kws.length) return alert('Tick at least one keyword for the new pillar.');
    KW.pillars.push({name, short: shortIn.value.trim(), marker: null, kws});
    for (const d of an) if (!S.anchors.some(x => x.toLowerCase() === d.toLowerCase())) S.anchors.push(d);
    for (const {v, box} of vipPicks) if (box.checked) S.vip_authors.push(v.name);
    if (ov && ov.ovBox.checked) S.negative_override = ov.ovIn.value.trim();
    setSeeds(KW.pillars[n - 1], n - 1, seedIn.value);
    $('#modal').hidden = true;
    PLAST = {n, name};
    renderThemes(); renderPeople(); changed();
    run('add_pillar', {pillar: n, anchors: an});
  };
  modal(`＋ Add New Pillar P${n} (Guided)`, h('div', {},
    h('p', {class: 'small muted'}, `Adds one pillar after P1–P${n - 1}; their names, keywords and cached digests stay exactly as they are.`),
    h('h3', {}, 'Step 1 · Name, anchors and seed words'),
    h('div', {class: 'field'}, h('span', {class: 'flabel'}, `P${n} · Full pillar name`), nameIn),
    h('div', {class: 'field'}, h('span', {class: 'flabel'}, 'Short label ', h('span', {class: 'muted small'}, '(optional, for phones)')), shortIn),
    h('div', {class: 'field'}, h('span', {class: 'flabel'}, '🏛️ Anchor DOIs ', h('span', {class: 'muted small'}, '(one per line or comma-separated)')), anchIn),
    h('div', {class: 'field'}, h('span', {class: 'flabel'}, '🌱 Rough seed words ', h('span', {class: 'muted small'}, '(comma-separated or one per line)')), seedIn),
    h('h3', {}, 'Step 2 · Plan its keywords'),
    h('div', {class: 'row'}, h('button', {class: 'btn primary', id: 'wizplan', onclick: planIt}, '🪄 Auto-Plan Keywords for This New Pillar'),
      h('span', {class: 'muted small'}, 'reads your store (and OpenAlex for anchors it lacks); nothing changes yet')),
    out), [
    h('button', {class: 'btn primary', id: 'wizgo', hidden: true, onclick: create}, '✅ Create Pillar & Seed Papers'),
    h('button', {class: 'btn', onclick: () => { $('#modal').hidden = true; }}, 'Cancel')], true);
  const box = document.querySelector('#modal .mbox'); if (box) box.classList.add('wide');
}

function renderTopic() {
  const el = $('#c-topic'); if (!el) return;
  const T = ST.topics || {dives: [], recalls: []}, noClaude = !claudeOn();
  // v3.4.2: ① title ② scope paragraph ③ seed DOIs → 🪄 / ✨ plan → editable chips
  // v3.4.3: the 900 ms live plan is the 0-token splitter, so it only runs when ✨ AI planning is off (no CLI / 0-Token
  // Fast Mode); with AI on, typing just marks the plan out of date and Run (or ✨ Plan) asks Claude
  const live = () => { tfSave(); clearTimeout(TPLAN_T); if (TF.edited) return;
    if (!useAI()) TPLAN_T = setTimeout(() => planTopic(false, true), 900);
    else { const st = $('#tplanstate'); if (st) st.textContent = TF.spec ? `✨ scope changed: re-planned by Claude (${planModel()}) when you run` : `✨ planned by Claude (${planModel()}) when you click ✨ Plan or run`; } };
  const tin = h('input', {class: 'in wide', id: 'ttitle', value: TF.title, maxlength: 80, placeholder: TF.autoTitle ? `auto: ${TF.autoTitle}` : 'e.g. Leakage-Biased Sub-nW Sensors (2–6 English words; blank = auto)',
    oninput: e => { TF.title = e.target.value; tfSave(); }});
  const inp = ta({class: 'in wide tscope', id: 'topicq', value: TF.prompt, placeholder: 'e.g. Sub-threshold temperature or voltage sensors biased by leakage / gate-leakage current, below 100 nW, from the classic 2000s designs to today. Exclude MEMS and optical sensors. (Chinese is fine: ✨ AI Extract answers in English.)',
    oninput: e => { TF.prompt = e.target.value; TQ = TF.prompt; live(); }}, {});
  const seeds = h('input', {class: 'in wide', value: TF.seeds, placeholder: 'optional seed / classic anchor DOIs: 10.1109/JSSC.2012.1234567 …',
    oninput: e => { TF.seeds = e.target.value; live(); }});
  const sp = TF.spec, inf = TF.info || {}, edit = () => { TF.edited = true; recount(); }, aiOn = useAI();
  if (sp && !Array.isArray(sp.required)) sp.required = (sp.core || []).length ? [0] : [];  // v3.4.3: an older plan locks core[0]
  const ai = h('button', {class: 'btn' + (aiOn ? ' primary' : ''), title: `One claude -p --model ${planModel()} call: reads the paragraph (English or Chinese), puts the defining concept first (🔒 required) and proposes English concept groups that bridge older and current terminology`,
    disabled: !ST.env.has_claude, onclick: () => planTopic(true)}, `✨ Plan Concepts (AI · ${planModel()})`);
  const zero0 = h('button', {class: 'btn' + (aiOn ? '' : ' primary'), title: 'Local keyword splitter: 0 tokens, works offline', onclick: () => planTopic(false)}, '🪄 Plan Concepts (0-Token)');
  const planBox = h('div', {class: 'tplan'}, h('div', {class: 'row'},
      ...(aiOn ? [ai, zero0] : [zero0, ai]),
      h('span', {class: 'muted small', id: 'tplanstate'}, sp ? ((sp.source || '0-token') !== '0-token' ? `✨ planned by Claude (${sp.source})` : '🪄 planned locally (0 tokens)' + (aiOn && !TF.edited ? ` · re-planned by Claude (${planModel()}) when you run` : '')) + (TF.edited ? ' · edited' : '')
        : aiOn ? `✨ planned by Claude (${planModel()}) when you click ✨ Plan or run` : 'type a scope: it is planned as you write')),
    sp ? [
      chipRow('🎯 Core concepts', 'A paper must match every 🔒 group (the defining concept) and all core groups but one; the words inside a group are synonyms (OR)', sp.core || [], inf.core_hits, 'core',
        i => { sp.core.splice(i, 1); sp.required = (sp.required || []).filter(j => j !== i).map(j => j > i ? j - 1 : j); edit(); },
        v => { if ((sp.core || []).length >= 4) return alert('At most 4 core groups: add synonyms with |'); sp.core.push(v.split('|').map(x => x.trim()).filter(Boolean)); edit(); }, 'term | synonym, Enter',
        {on: i => (sp.required || []).includes(i), toggle: i => { const r = sp.required || []; sp.required = r.includes(i) ? r.filter(j => j !== i) : r.concat([i]).sort((x, y) => x - y); edit(); }}),
      chipRow('🚀 Boosters', 'Soft: each one found adds to the ranking, none is required', sp.boosters || [], inf.booster_hits, 'boost',
        i => { sp.boosters.splice(i, 1); edit(); }, v => { sp.boosters.push(v); edit(); }, '+ booster, Enter'),
      chipRow('🚫 Exclude', 'A paper with one of these in its title or abstract is left out', sp.exclude || [], inf.exclude_hits, 'excl',
        i => { sp.exclude.splice(i, 1); edit(); }, v => { sp.exclude.push(v); edit(); }, '+ exclude, Enter'),
      h('div', {class: 'small'}, sp.power_nw ? `⚡ power ≤ ${sp.power_nw} nW boosts the ranking · ` : '', (sp.seeds || []).length ? `🌱 ${sp.seeds.length} seed DOI(s) · ` : '',
        inf.pool ? h('b', {}, `Local pool: 🏛️ ${fmt(inf.pool.classic)} classic candidates (< ${inf.pool.split}) · 🚀 ${fmt(inf.pool.recent)} recent (≥ ${inf.pool.split})`) : '',
        inf.pool ? h('span', {class: 'muted'}, ' in your store; the dive adds OpenAlex' + (ST.env.has_ieee_key ? ' and IEEE' : '')) : ''),
      sp.note ? h('div', {class: 'warn small'}, '⚠️ ' + sp.note) : null,
      (inf.core_hits || []).some(n => n === 0) ? h('div', {class: 'warn small'}, '⚠️ A core group has 0 local hits: check its spelling, or move it to the boosters.') : null] : null);
  const zbox = h('input', {type: 'checkbox', onchange: e => { TZERO = e.target.checked; renderTopic(); }});  // v3.4.3: swaps the plan buttons
  zbox.checked = TZERO || noClaude; zbox.disabled = noClaude;
  const tp = S.topic = S.topic || {min_year: 0, recent_from_year: 2023, n_classic: 6, n_recent: 8};
  const btn = (a, primary) => h('button', {class: 'btn' + (primary ? ' primary' : ''), 'data-run': a, title: RUN_TIPS[a], onclick: () => topicRun(a)},
    a === 'topic_dive' ? `🔎 Run Full Topic Dive (${tp.n_classic} Classics + ${tp.n_recent} SOTA)` : D.actions[a]);
  const yr = (key, label, ph, lo, hi, tip) => h('label', {class: 'small', title: tip}, label + ' ',
    h('input', {class: 'in w4', type: 'number', min: lo, max: hi, step: 1, placeholder: ph, value: key === 'min_year' && !tp[key] ? '' : tp[key],
      onchange: e => { const v = e.target.value.trim(), n = Math.round(+v);
        if (key === 'min_year' && (v === '' || n <= 1900)) tp[key] = 0;
        else if (!(n >= lo && n <= hi)) { alert(`${label}: ${lo}–${hi}`); e.target.value = key === 'min_year' && !tp[key] ? '' : tp[key]; return; }
        else tp[key] = n;
        changed(); renderTopic(); }}));
  const years = h('div', {class: 'row topicyears'},
    yr('min_year', '📅 Earliest year', 'All years', 1901, 2100, 'topic.min_year: papers published before this year are ignored by dives and recalls (blank = all years)'),
    yr('recent_from_year', '🏛️ / 🚀 split year', '2023', 1950, 2100, 'topic.recent_from_year: before it = 🏛️ Classics, from it on = 🚀 Recent SOTA'),
    yr('n_classic', '🏛️ classics', '6', 1, 20, 'topic.n_classic: how many classics a dive picks (1–20)'),
    yr('n_recent', '🚀 recent', '8', 1, 20, 'topic.n_recent: how many recent papers a dive picks (1–20)'));
  let result = null;
  if (TLAST && !JOB.running) {
    const d = TLAST.a === 'topic_dive' ? T.dives.filter(x => x.slug === TLAST.slug || x.slug.startsWith(TLAST.slug + '-'))  // v3.4.4: '<slug>-YYYYMMDD'
      .sort((x, y) => String(y.date).localeCompare(String(x.date)))[0] : null;
    const rc = TLAST.a === 'topic_recall' ? T.recalls.find(x => x.name.endsWith('_recall_' + TLAST.slug)) : null;
    const href = d ? d.href : rc ? rc.href : '';
    result = h('div', {class: 'row topicres'}, h('span', {class: 'small'}, `Latest: “${TLAST.q}”`),
      href ? h('a', {class: 'btn small primary', href, target: '_blank'}, TLAST.a === 'topic_dive' ? '📄 Open Topic Report' : '📄 Open Recall Results') : h('span', {class: 'muted small'}, '(no report page yet: see the console)'),
      TLAST.a === 'topic_dive' ? h('a', {class: 'btn small', href: 'DASHBOARD.html#topics', target: '_blank'}, '📊 DASHBOARD → 🔎 Topic Dives') : null);
  }
  const order = T.dives.filter(t => !t.retired).concat(T.dives.filter(t => t.retired)), offline = T.dives.length ? offBar() : null;
  const dives = T.dives.length ? h('table', {class: 'mini topictab'}, h('tbody', {}, order.map(t => h('tr', {class: t.retired ? 'retired' : ''},
    h('td', {}, h('b', {}, (t.retired ? '🏺 ' : '🔎 ') + t.query), t.retired ? h('span', {class: 'tag'}, '🏺 Antique') : null, h('div', {class: 'muted small'}, t.date)),
    h('td', {class: 'small nowrap', title: `${t.n_classic} foundational classics + ${t.n_recent} recent SOTA papers`}, `${t.n_classic}🏛️ + ${t.n_recent}🚀`),
    h('td', {class: 'nowrap'}, t.href ? h('a', {class: 'btn small', href: t.href, target: '_blank'}, '📄 Report') : h('span', {class: 'muted small'}, 'no report'),
      h('button', {class: 'btn small', title: 'Load this dive\'s title, scope, years and planned concepts into the form above to refine and run it again', onclick: () => editDive(t)}, '✏️ Edit / Re-run'),
      h('button', {class: 'btn small', title: 'Open ＋ Add New Pillar, pre-filled with this dive\'s title, words and 🏛️ classic DOIs (as anchors)',
                   disabled: KW && KW.pillars.length >= D.max_pillars, onclick: () => promoteDive(t)}, '📌 Promote Dive to Weekly Pillar'),
      t.retired ? h('button', {class: 'btn small primary', 'data-run': 'unretire_topic', title: API ? 'Bring this dive back to 🔎 Topic Dives' : `Not connected to the radar server: shows the command (briefing.py --unretire-topic ${t.slug})`, onclick: () => retireTopic(t, true)}, '↺ Restore')
                : h('button', {class: 'btn small', 'data-run': 'retire_topic', title: '🏺 Retire as Antique: the dive moves to Past / Antique Dives on the dashboard; its papers keep their badge, marks, notes and reports', onclick: () => retireTopic(t)}, '🏺 Retire'),
      h('button', {class: 'btn small danger', 'data-run': 'drop_topic', title: 'Delete permanently (the papers lose this dive\'s badge; marks, notes and report files stay)' + (API ? '' : ` · not connected: shows the command (briefing.py --drop-topic ${t.slug})`), onclick: () => dropTopic(t)}, '🗑'))))))
    : h('p', {class: 'muted small'}, 'No topic dives yet.');
  fill(el, h('h2', {}, '🔎 Topic Deep-Dive & Local Recall', h('span', {class: 'muted small'}, 'any research question, classics + state of the art')),
    h('div', {class: 'tform'}, h('label', {class: 'flabel', for: 'ttitle'}, '① Topic Title ', h('span', {class: 'muted small'}, 'short English label for the dropdown, the report and the file name')), tin,
      h('label', {class: 'flabel', for: 'topicq'}, '② Scope & requirements ', h('span', {class: 'muted small'}, '1–4 sentences: the circuit or mechanism, metrics or power range, classic vs. state of the art, and what to exclude')), inp, seeds),
    planBox, years,
    h('div', {class: 'row'}, btn('topic_recall'), btn('topic_dive', true),
      h('label', {class: 'small', title: noClaude ? 'No Claude CLI found: dives always run in 0-token mode' : 'Skip the claude -p synthesis: ranked tables + lineage map only'},
        zbox, noClaude ? (ST.env.has_claude ? ' 0-Token Fast Mode (Claude AI is 🧮 Draft in Step 5)' : ' 0-Token Fast Mode (no Claude CLI found)') : ' 0-Token Fast Mode (--no-claude)')),

    h('p', {class: 'muted small'}, `⚡ Recall: your local store, 0 API calls · 🔎 Deep-Dive: + OpenAlex, ${tp.n_classic} classics ` +
      (tp.min_year ? `(${tp.min_year}–${tp.recent_from_year - 1})` : `(before ${tp.recent_from_year})`) + ` + ${tp.n_recent} recent papers (${tp.recent_from_year} on). The years and counts are saved with the run.`),
    howBox('⚡ Recall searches your whole local store (archived papers and the corpus included): 0 API calls, 0 tokens. ' +
      '🔎 Deep-Dive adds OpenAlex' + (ST.env.has_ieee_key ? ', the IEEE topic reserve' : '') + ` (and PubMed for BioMed), picks ${tp.n_classic} 🏛️ classics + ${tp.n_recent} 🚀 recent papers, ` +
      'writes Topic_Dives/<date>_<title>.html with a lineage map and adds the dive to the dashboard\'s 🔎 Topic Dives. ' +
      'Only the 🎯 core groups gate a paper: every 🔒 group (the defining concept, first by default) must match, and all groups but one, so terse classic abstracts still count; 🚀 boosters and 🌱 seed DOIs only rank; 🚫 excludes filter out. ' +
      `With the Claude CLI, ✨ Plan Concepts (one ${planModel()} call, any language, answers in English) is the default and runs on 🔎 Run if you have not planned; 🪄 0-Token planning is used when 0-Token Fast Mode is ticked or there is no CLI.`),
    result,
    h('h3', {}, `Existing Topic Dives (${T.dives.length})`), offline, dives,
    T.recalls.length ? h('p', {class: 'small'}, 'Recent recalls: ', T.recalls.map(r => h('a', {href: r.href, target: '_blank', class: 'tag'}, r.name.replace(/^\d{4}-\d\d-\d\d_recall_/, '')))) : null);
  lockRun();
}

// ---------- 🪄 0-token keyword & weight planner (v3.0.5, keyword_planner.py) ----------
let SEEDMAP = (() => { try { return JSON.parse(localStorage.getItem('paper_radar_seeds') || '{}'); } catch (e) { return {}; } })();
const seedKey = (p, i) => (p.name || '').trim() || `#${i}`;
function seedsOf(p, i) { return p.seeds != null ? p.seeds : (SEEDMAP[seedKey(p, i)] || ''); }
function setSeeds(p, i, v) { p.seeds = v; SEEDMAP[seedKey(p, i)] = v; try { localStorage.setItem('paper_radar_seeds', JSON.stringify(SEEDMAP)); } catch (e) {} }
const LEGEND = [[5, 'Core target phrase', '1 hit alone passes min_score', 'ring amplifier · noise-shaping SAR'],
  [4, 'Specific topology / acronym', 'rare in the store, frequent in your field', 'MDAC · NTF · residue amplifier'],
  [3, 'Key mechanism / metric regex', 're:… unit patterns (nW, fJ, MS/s …)', 'comparator · re:fJ-energy'],
  [2, 'Supporting circuit / method term', 'helps in combination', 'gain error · calibration scheme'],
  [1, 'Broad context word', 'never passes min_score alone', 'low power · sensor · CMOS']];
function renderPlan() {
  const el = $('#c-plan'); if (!el || !KW) return;
  const ms = S.min_score == null ? 5 : S.min_score;
  const legend = h('table', {class: 'mini legend'}, h('tbody', {}, LEGEND.map(([w, t, note, ex]) => h('tr', {},
    h('td', {}, h('span', {class: 'wpill w' + w}, '+' + w)), h('td', {}, h('b', {}, t), h('div', {class: 'muted small'}, note)),
    h('td', {class: 'small muted'}, ex)))));
  const PP = (ST.pillars && ST.pillars.papers) || {};
  const pillars = KW.pillars.map((p, i) => h('div', {class: 'row planrow'}, h('span', {class: 'num'}, `P${i + 1}`),
    ta({class: 'in pname', value: p.name, placeholder: 'Pillar name, e.g. Pipelined & Ring-Amp ADCs',
        oninput: e => { const s0 = seedsOf(p, i); p.name = e.target.value; setSeeds(p, i, s0); changed(); }, onchange: () => renderThemes()}, {single: ' '}),
    p.short ? h('span', {class: 'tag', title: 'short label (edit it in 🎛️ Fine-tune)'}, p.short) : null,
    h('span', {class: 'pmeta'}, `${p.kws.length} kw` + (savedPillar(i) ? ` · ${PP[i + 1] || 0} papers` : ' · not saved yet')),
    ta({class: 'in seeds', value: seedsOf(p, i), placeholder: 'rough seed words, comma-separated or one per line: ring amplifier, pipelined ADC, low power',
                oninput: e => setSeeds(p, i, e.target.value)}),
    pillarActs(i)));
  const doiIn = ta({class: 'in mono', placeholder: '10.1109/JSSC.2020.1234567 or a doi.org link: one per line or comma-separated for several'}, {enter: () => addDoi()});
  const addDoi = () => {
    const ds = doiIn.value.split(/[\s,;]+/).map(cleanDoi).filter(Boolean); if (!ds.length) return;
    const bad = ds.filter(d => !/^10\.\d{4,9}\/\S+$/.test(d));
    if (bad.length) return alert('Not a DOI (a DOI starts with 10.): ' + bad.join(', '));
    let n = 0; for (const d of ds) if (!S.anchors.some(x => x.toLowerCase() === d.toLowerCase())) { S.anchors.push(d); n++; }
    doiIn.value = ''; if (!n) return toast(ds.length > 1 ? 'Already anchors' : 'Already an anchor');
    changed(); renderPeople();
  };
  const anchors = S.anchors.length ? h('div', {class: 'chips'}, S.anchors.map((d, i) => h('span', {class: 'chip'}, h('span', {class: 't'}, d),
      h('button', {title: 'Remove anchor', onclick: () => { S.anchors.splice(i, 1); changed(); renderPeople(); }}, '✕'))))
    : h('p', {class: 'muted small'}, 'No anchors yet: 2–5 papers you love make the plan much better.');
  fill(el, h('h2', {}, '🪄 Quick Keyword Setup', h('span', {class: 'muted small'}, '0 tokens, no AI: from your anchors and a few rough words')),
    h('details', {class: 'how legendbox'}, h('summary', {}, `💡 How keyword weights work (min_score = ${ms})`), legend,
      h('p', {class: 'muted small'}, `A paper becomes a candidate when the weights of the keywords in its title, abstract and index terms add up to ${ms}: one +5 is enough, +1 words only help in combination. ALL-CAPS keywords match case; a space or hyphen matches either; plurals match.`)),
    h('h3', {}, '① Name your pillars, add 2–5 anchor DOIs and a few rough seed words'),
    h('p', {class: 'muted small'}, 'Every pillar can be renamed, 🏺 retired (kept as an antique, ↺ restorable) or 🗑 deleted. Retiring or deleting renumbers the pillars after it; papers filed by a cached digest stay with their pillar (no re-digest).'),
    pillars, antiquePillars(),
    h('div', {class: 'row'}, h('button', {class: 'btn small', disabled: KW.pillars.length >= D.max_pillars, onclick: () => {
      KW.pillars.push({name: '', short: '', marker: null, kws: []}); changed(); renderThemes(); }}, '＋ Add pillar'),
      h('button', {class: 'btn small primary', disabled: KW.pillars.length >= D.max_pillars, onclick: () => addPillarWizard()}, '＋ Add New Pillar (Guided)'),
      h('span', {class: 'muted small'}, 'already set up? the guided flow plans keywords for one new pillar and leaves the others untouched')),
    PLAST ? pillarResult() : null,
    h('div', {class: 'field'}, h('span', {class: 'flabel'}, '🏛️ Anchor DOIs (papers you love) ', h('span', {class: 'muted small'}, 'Enter adds · Shift+Enter for a new line')), doiIn,
      h('div', {class: 'row'}, h('button', {class: 'btn small', onclick: addDoi}, '＋ Add'))), anchors,
    h('h3', {}, '② Let the planner build the weighted keywords'),
    h('div', {class: 'row'}, h('button', {class: 'btn primary', id: 'planbtn', onclick: planKeywords}, '🪄 Auto-Plan Keywords, Weights & VIPs (from Anchors + Seeds)'),
      h('span', {class: 'muted small'}, 'Reads your paper store (and OpenAlex for anchors it lacks). Nothing is changed until you apply.')),
    h('h3', {}, '③ Review the suggestions and apply'),
    h('p', {class: 'muted small'}, 'Untick what you don\'t want, then ✅ Apply Selected to My Config.'),
    howBox('A preview lists weighted keyword chips (+5 down to +1), metric regexes, a negative_override and VIP authors, each with the evidence behind it. Untick what you don\'t want, adjust weights, then ✅ Apply Selected to My Config. Fine-tune anything later in 🎛️ Fine-tune keywords & weights below.'));
}
async function planKeywords() {
  const pillars = KW.pillars.map((p, i) => ({name: (p.name || '').trim(), seeds: seedsOf(p, i).split(/[,;\n]+/).map(s => s.trim()).filter(Boolean)}));
  if (!pillars.length || pillars.some(p => !p.name)) return alert('Step 1: give every pillar a name first.');
  if (!pillars.some(p => p.seeds.length) && !S.anchors.length) return alert('Step 1: add a few rough seed words or 2–5 anchor DOIs first.');
  if (!API) {
    const cmd = `${D.python || 'python'} briefing.py --plan-keywords "${pillars.map(p => p.seeds.join(', ')).join('; ')}"`;
    return modal('🪄 Auto-Plan needs the Control Center server', h('div', {}, h('p', {}, 'This page was opened as a file. Start Start_Radar_GUI (or python briefing.py --gui) for the interactive preview, or run this in the radar folder:'),
      h('pre', {class: 'bib'}, cmd)), [h('button', {class: 'btn', onclick: () => { $('#modal').hidden = true; }}, 'Close')]);
  }
  const b = $('#planbtn'); if (b) { b.disabled = true; b.textContent = '🪄 Planning… (reading your store)'; }
  let r;
  try { r = await call('POST', '/api/plan_keywords', {pillars, anchors: S.anchors}); }
  catch (e) { r = {ok: false, error: String(e)}; }
  finally { if (b) { b.disabled = false; b.textContent = '🪄 Auto-Plan Keywords, Weights & VIPs (from Anchors + Seeds)'; } }
  if (!r.ok) return alert('Planner: ' + (r.error || 'failed'));
  planModal(r);
}
function planModal(r) {
  const picks = [], vipPicks = [];
  const sections = r.pillars.map(pl => h('div', {class: 'planp'},
    h('h3', {}, `P${pl.n} · ${pl.name}`, h('span', {class: 'muted small'}, ` · ${pl.seed_papers} seed papers (${pl.anchors.length} anchors)`)),
    pl.examples.length ? h('details', {class: 'small muted'}, h('summary', {}, 'seed papers it learned from'), h('ul', {}, pl.examples.map(t => h('li', {}, t)))) : null,
    pl.keywords.length ? h('table', {class: 'mini plantab'}, h('tbody', {}, pl.keywords.map(x => {
      const box = h('input', {type: 'checkbox'}); box.checked = !x.exists;
      const w = h('input', {class: 'in w wsel w' + x.w, type: 'number', min: -20, max: 20, step: 1, value: x.w,
                           oninput: e => { e.target.className = 'in w wsel w' + Math.max(1, Math.min(5, Math.round(Number(e.target.value) || 1))); }});
      picks.push({x, box, w, n: pl.n});
      const rx = x.k.startsWith('re:');
      return h('tr', {class: x.exists ? 'muted' : ''}, h('td', {}, box), h('td', {}, w),
        h('td', {}, rx ? h('span', {title: x.k}, h('code', {}, x.k.slice(3).split('::')[0]), h('span', {class: 'muted small'}, ' regex' + (x.what ? ' · ' + x.what : '')))
                       : h('b', {}, x.k), x.kind === 'seed' ? h('span', {class: 'tag'}, 'your seed') : null,
          x.exists ? h('span', {class: 'tag'}, `already yours (${x.current > 0 ? '+' : ''}${x.current})`) : null),
        h('td', {class: 'small muted'}, `${x.why} · ${x.s}/${x.n_s} seed papers · ${fmt(x.b)}/${fmt(x.store)} in store`));
    }))) : h('p', {class: 'muted small'}, 'No suggestions: add seed words or anchors for this pillar.')));
  const no = r.negative_override || {};
  const ovBox = h('input', {type: 'checkbox'}); ovBox.checked = !!no.suggest && no.merged !== no.current;
  const ovIn = ta({class: 'in wide mono', value: no.merged || ''}, {single: ''});
  const vips = (r.vip_authors || []).map(v => { const box = h('input', {type: 'checkbox'}); box.checked = true; vipPicks.push({v, box});
    return h('label', {class: 'chip', title: `${v.seed_papers} of their ${v.store} papers in your store are seed papers`}, box, ` ${v.name} `, h('span', {class: 'muted small'}, v.store ? `(${v.seed_papers}/${v.store})` : `(${v.score})`)); });
  const missing = (r.anchors || []).filter(a => a.source === 'missing');
  const body = h('div', {class: 'planbody'},
    h('p', {class: 'small muted'}, `${fmt(r.store_papers)} papers in your store (${r.fts ? 'FTS5' : 'scan'}) · weights from specificity: share of the seed papers ÷ share of the whole store; terms in more than 5 % of the store stay at +1.`),
    r.calibration ? h('p', {class: 'small ' + (r.calibration.added > 0.12 * r.store_papers ? 'warn' : 'ok')}, `📏 With these weights ≈ ${fmt(r.calibration.pass)} papers (${(r.calibration.share * 100).toFixed(1)} % of your store) reach min_score, covering ${Math.round(r.calibration.seed_cover * 100)} % of the ${fmt(r.calibration.seed_papers)} seed papers` +
      (r.calibration.base ? ` (your current keywords alone pass ${fmt(r.calibration.base)}; the plan adds ${fmt(r.calibration.added)})` : '') +
      (r.calibration.lowered ? ` · ${r.calibration.lowered} weights were lowered so common terms don't flood your radar (${fmt(r.calibration.before)} papers before).` : '.')) : null,
    missing.length ? h('p', {class: 'small warn'}, `Not found (neither in your store nor on OpenAlex): ${missing.map(a => a.doi).join(', ')}`) : null,
    sections,
    h('h3', {}, '🛡️ negative_override (title regex that keeps your core papers from being zeroed by a negative keyword)'),
    h('label', {class: 'row'}, ovBox, ovIn), no.current ? h('p', {class: 'muted small'}, `current: ${no.current} (the suggestion adds the core phrases to it)`) : null,
    h('h3', {}, '👤 Suggested VIP authors (frequent in your anchors ×3 and seed papers, and focused: ≥ 20 % of their papers are seed papers)'),
    vips.length ? h('div', {class: 'chips'}, vips) : h('p', {class: 'muted small'}, 'none'));
  const apply = () => {
    let nk = 0, nu = 0, nv = 0;
    for (const p of picks) {
      if (!p.box.checked) continue;
      const w = Number(p.w.value); if (!isFinite(w) || w < -20 || w > 20 || !KW.pillars[p.n - 1]) continue;
      const hit = [KW.loose, ...KW.pillars.map(q => q.kws), ...KW.orphans.map(o => o.kws)].flat().find(it => it[0].toLowerCase() === p.x.k.toLowerCase());
      if (hit) { if (hit[1] !== w) { hit[1] = w; nu++; } } else { KW.pillars[p.n - 1].kws.push([p.x.k, w]); nk++; }
    }
    for (const {v, box} of vipPicks) if (box.checked && !S.vip_authors.some(x => x.toLowerCase() === v.name.toLowerCase())) { S.vip_authors.push(v.name); nv++; }
    if (ovBox.checked) S.negative_override = ovIn.value.trim();
    $('#modal').hidden = true;
    renderThemes(); renderPeople(); changed();
    const msg = `Applied ${nk} keywords (${nu} weights changed), ${nv} VIP authors${ovBox.checked ? ', negative_override' : ''}`;
    if (API) { save(); toast(msg + ' · saving config.json', 6000); } else toast(msg + ' · 💾 Save to download config.json', 7000);
  };
  modal('🪄 Suggested keywords, weights & VIPs', body, [
    h('button', {class: 'btn primary', onclick: apply}, '✅ Apply Selected to My Config'),
    h('button', {class: 'btn', onclick: () => { picks.forEach(p => { p.box.checked = !p.x.exists; }); }}, 'Select all new'),
    h('button', {class: 'btn', onclick: () => { picks.forEach(p => { p.box.checked = false; }); }}, 'Clear'),
    h('button', {class: 'btn', onclick: () => { $('#modal').hidden = true; }}, 'Cancel')]);
  const mb = $('#modal .mbox'); if (mb) mb.classList.add('wide');
}

// ---------- 3. key authors & anchors ----------
const VIP_TIP = 'Matching: a full name (“Kofi A. A. Makinwa”) matches that first name + surname; an initial form (“T. Jang”) matches only authors listed with that initial, so “Taehoon Jang” doesn’t trigger it; a surname alone (“Makinwa”) matches any author with that surname. Add the spellings you see in IEEE Xplore (accents too).';
function cleanDoi(v) { return v.replace(/^https?:\/\/(dx\.)?doi\.org\//i, '').replace(/^doi:\s*/i, '').trim(); }
function renderPeople() {
  const info = ST.store.anchors || {};
  const rows = S.anchors.map((d, i) => {
    const a = info[d.toLowerCase()];
    return h('tr', {}, h('td', {}, a ? (a.pin === 'anchor' ? '🏛️' : '📌') : '⏳'),
      h('td', {}, h('a', {href: 'https://doi.org/' + d, target: '_blank', rel: 'noopener'}, d)),
      h('td', {}, a ? `${a.title || ''} ` : h('span', {class: 'muted'}, 'not in the store yet: fetched and pinned on the next ▶ Run'), a ? h('span', {class: 'muted small'}, `${a.venue || ''} ${a.year || ''}`) : null),
      h('td', {}, h('button', {class: 'btn small danger', title: 'Remove anchor', onclick: () => { S.anchors.splice(i, 1); renderPeople(); changed(); }}, '✕')));
  });
  const doiIn = ta({class: 'in mono', placeholder: '10.1109/JSSC.2020.1234567 or a doi.org link: one per line or comma-separated for several'}, {enter: () => addDoi()});
  const addDoi = () => {
    const ds = doiIn.value.split(/[\s,;]+/).map(cleanDoi).filter(Boolean); if (!ds.length) return;
    const bad = ds.filter(d => !/^10\.\d{4,9}\/\S+$/.test(d));
    if (bad.length) return alert('Not a DOI (a DOI starts with 10.): ' + bad.join(', '));
    let n = 0; for (const d of ds) if (!S.anchors.some(x => x.toLowerCase() === d.toLowerCase())) { S.anchors.push(d); n++; }
    doiIn.value = ''; if (!n) return toast(ds.length > 1 ? 'Already anchors' : 'Already an anchor');
    renderPeople(); changed();
  };
  fill($('#c-people'), h('h2', {}, '👤 Key Authors & 🏛️ Classic Anchors'),
    h('div', {class: 'grid2'},
      h('div', {}, h('h3', {}, 'VIP authors ', h('span', {class: 'tip muted small', title: VIP_TIP}, 'ⓘ how names match')),
        chips(S.vip_authors, {placeholder: 'e.g. Kofi A. A. Makinwa', size: 26, tip: () => VIP_TIP}),
        h('div', {class: 'row'}, h('label', {}, 'vip_boost +', h('input', {class: 'in w', type: 'number', min: 0, max: 50, step: 1, value: S.vip_boost,
          oninput: e => { S.vip_boost = Number(e.target.value); changed(); }})), h('span', {class: 'muted small'}, 'added to the score of a paper by a VIP author.'))),
      h('div', {}, h('h3', {}, `Anchor DOIs (${S.anchors.length}) `, h('span', {class: 'tip muted small', title: 'Classic papers always kept in the catalog (🏛️ = pinned as anchor, 📌 = pinned by you, ⏳ = fetched on the next run). They get anchor_boost.'}, 'ⓘ')),
        h('div', {class: 'row'}, doiIn, h('button', {class: 'btn small', onclick: addDoi}, '＋ Add anchor')),
        rows.length ? h('div', {class: 'tablewrap'}, h('table', {class: 'mini'}, h('tbody', {}, rows))) : h('p', {class: 'muted small'}, 'No anchors yet.'))));
  renderPlan();
}

// ---------- 4. private shared repo & peers ----------
function toggle(obj, key, label, tip) {
  return h('label', {title: tip || ''}, h('input', {type: 'checkbox', checked: !!obj[key], onchange: e => { obj[key] = e.target.checked; changed(); renderRepoStats(); renderAdvanced(); }}), label);
}
function renderRepoStats() {
  const s = ST.sharing, el = $('#sharestats'); if (!el) return;
  el.textContent = S.data_repo.share_curation
    ? `You share: ✅ ${fmt(s.selected)} Selected · ⭐ ${fmt(s.cited)} Cited · 🏷️ ${S.data_repo.share_tags === false ? 'nothing (tag sharing off)' : (S.data_repo.share_notes ? fmt(s.notes) + ' Tech notes' : 'notes kept private')} (in peers/${ST.data_repo.me || 'you'}.json)`
    : 'You share no curation: only the clean corpus (papers, abstracts, digests) goes to the repo.';
}
// v3.5.0: 🤖 AI4IC board settings (config.json "ai4ic"; gate lists and venue regexes stay in the file)
// v3.6.0: + the Engineering Focus Tracks (v3.8.0: five, ⚡ Mixed-Signal added; v3.8.1: +1 … +5 keyword chips, on / off), custom keywords, VIP authors, anchors,
// and 🔄 Save & Refresh AI4IC Board (--ai4ic-refresh, 0 tokens)
function normId(x) {  // = ai4ic.norm_id: an arXiv id in any form → 10.48550/arxiv.<id>; a DOI → lower case; else ''
  x = String(x || '').trim().replace(/^https?:\/\/(dx\.)?doi\.org\//i, '').replace(/[.,;]+$/, '');
  const m = /^(?:arxiv:\s*|https?:\/\/(?:www\.)?arxiv\.org\/(?:abs|pdf)\/|10\.48550\/arxiv\.)?(\d{4}\.\d{4,5})(?:v\d+)?(?:\.pdf)?\/?$/i.exec(x);
  if (m) return '10.48550/arxiv.' + m[1];
  return /^10\.\d{4,9}\/[^\s"<>]+$/.test(x) ? x.toLowerCase() : '';
}
function ai4icOut() {  // the page's S.ai4ic → config.json "ai4ic" (v3.8.1 tracks as {key: {enabled, keywords: {kw: 1…5}}})
  const a = Object.assign({}, S.ai4ic);
  a.tracks = Object.fromEntries((a.tracks || []).map(t => [t.k, {enabled: !!t.enabled, keywords: Object.fromEntries(t.keywords)}]));
  return a;
}
function ai4icPill() {  // the cockpit's quick jump to Step 6 · 🤖 AI4IC
  if (!S.ai4ic) return null;  // v3.5.3: the Starter Edition has the board too
  const x = (ST.store || {}).ai4ic || {}, on = !!S.ai4ic.enabled;
  return spill('opt' + (on ? ' on' : ''), (on ? '🟢' : '⚪') + ` 🤖 AI4IC` + (on ? ` · ${x.board || 0} on board · 🏛️ ${x.pinned || 0}` : ' · off'),
    on ? `${x.pool || 0} papers in the pool · tracks: ` + S.ai4ic.tracks.filter(t => t.enabled).map(t => t.icon + ' ' + t.label).join(', ') + ` (≤ ${S.ai4ic.max_per_track || 5} each)`
       : 'Step 6: switch the AI4IC board on', () => openTo('#ai4ic'));
}
function ai4icCard() {
  const a = S.ai4ic, x = (ST.store || {}).ai4ic || {}, anc = x.anchors || {};
  const num = (key, lo, hi, label, tip) => h('label', {title: tip}, label + ' ', h('input', {class: 'in w', type: 'number', min: lo, max: hi, step: 1, value: a[key],
    oninput: e => { a[key] = Number(e.target.value); changed(); }}));
  // v3.8.1: weighted keyword chips like Step 3's pillars (+1 … +5, click cycles), ⇄ to another track, on / off
  const kwLine = t => `${t.keywords.length} keyword${t.keywords.length === 1 ? '' : 's'}`;
  const kwCounts = () => a.tracks.forEach(t => { const e = document.querySelector(`[data-aicount="${t.k}"]`); if (e) e.textContent = kwLine(t); });
  const trackKeys = () => a.tracks.flatMap(t => t.keywords.map(x => x[0].toLowerCase()));
  function moveTrackKw(t, i) {
    const others = a.tracks.filter(o => o !== t);
    const v = prompt(`Move “${t.keywords[i][0]}” to track number:\n` + others.map((o, n) => `${n + 1} = ${o.icon} ${o.label}`).join('\n'));
    if (v === null) return; const n = parseInt(v, 10);
    if (!(n >= 1 && n <= others.length)) return alert('No such track');
    others[n - 1].keywords.push(...t.keywords.splice(i, 1)); renderAi4ic(); changed();
  }
  const track = t => h('div', {class: 'aitrack' + (t.enabled ? '' : ' off')},
    h('div', {class: 'row'},
      h('label', {title: `ai4ic.tracks.${t.k}.enabled: off = its keywords don't score and it gets no board papers`},
        h('input', {type: 'checkbox', checked: !!t.enabled, onchange: e => { t.enabled = e.target.checked;
          e.target.closest('.aitrack').classList.toggle('off', !t.enabled); aiPreview(); changed(); }}),
        h('b', {}, ' ' + t.icon + ' ' + t.label)),
      h('span', {class: 'muted small', 'data-aicount': t.k}, kwLine(t))),
    chips(t.keywords, {weights: true, wrange: [1, 5], defw: 3, placeholder: 'add a phrase…', size: 18,
      move: i => moveTrackKw(t, i), moveTitle: 'Move to another AI4IC track',
      check: v => v.length > 80 ? 'At most 80 characters' : null,
      taken: v => trackKeys().includes(v.toLowerCase()) ? `“${v}” is already in another track: a keyword belongs to one track (⇄ moves it).` : null,
      after: () => { aiPreview(); kwCounts(); }}));
  const nt = x.taste_pos || 0, nn = (x.taste_neg || 0) + (x.taste_implicit || 0);
  const intIn = (key, lo, hi, def, label, tip) => h('label', {title: tip}, label + ' ',
    h('input', {class: 'in w', type: 'number', min: lo, max: hi, step: 1, value: a[key] == null ? def : a[key],
      oninput: e => { const v = Number(e.target.value), good = e.target.value !== '' && Number.isInteger(v) && v >= lo && v <= hi;
        e.target.classList.toggle('bad', !good); e.target.title = good ? '' : `A whole number from ${lo} to ${hi}`;
        if (!good) return;  // validated here and again by the server on 💾 Save
        a[key] = v; aiPreview(); changed(); }}));
  function aiPreviewText() {  // v3.8.1: how many papers per track pass the floors with the weights you are editing
    const pv = x.preview || {}, ps = pv.papers || [], mult = pv.title_multiplier || 1.5;
    const map = {}; a.tracks.forEach(t => { if (t.enabled) t.keywords.forEach(([k, w]) => { map[k.toLowerCase()] = [t.k, w]; }); });
    const per = a.max_per_track || 5, ms = a.min_score == null ? 10 : a.min_score, mts = a.min_track_score == null ? 4 : a.min_track_score;
    const on = a.tracks.filter(t => t.enabled), cnt = Object.fromEntries(on.map(t => [t.k, 0])), order = a.tracks.map(t => t.k);
    for (const p of ps) {
      const tr = {};
      for (const [k, it] of p.m || []) { const m = map[String(k).toLowerCase()]; if (!m) continue;
        const d = tr[m[0]] || (tr[m[0]] = {pts: 0, tw: 0, nt: 0}); d.pts += m[1]; if (it) { d.tw += m[1]; d.nt++; } }
      const ks = Object.keys(tr); if (!ks.length) continue;
      let tot = p.b || 0, top = p.c || 0;
      ks.forEach(k => { tot += tr[k].pts + Math.floor((mult - 1) * tr[k].tw + 0.5); top += tr[k].pts; });
      const prim = ks.sort((u, v) => tr[v].pts - tr[u].pts || tr[v].nt - tr[u].nt || order.indexOf(u) - order.indexOf(v))[0];
      if (tot >= ms && top >= mts && prim in cnt) cnt[prim]++;
    }
    const shown = on.map(t => Math.min(cnt[t.k], per)), sum = shown.reduce((u, v) => u + v, 0);
    return {text: on.map((t, i) => `${t.icon} ${shown[i]}`).join(' · ') + ` (${sum} total ≤ ${per * on.length} max)`,
      tip: 'Pool and board papers that pass min_score and the keyword floor, by primary track, before the cap: ' +
        on.map(t => `${t.icon} ${cnt[t.k]}`).join(' · ') + '. Uses each paper\'s current keyword matches; a newly added keyword counts after 🔄 Save & Refresh AI4IC Board.'};
  }
  function aiPreview() { const e = $('#aiprev'); if (!e) return; const r = aiPreviewText(); e.textContent = '👁️ Board preview: ' + r.text; e.title = r.tip; }
  const legend = h('div', {class: 'small muted ailegend'}, 'Keyword weights: ',
    ...[[5, 'core bullseye'], [4, 'specific method / target'], [3, 'mechanism / constraint'], [2, 'supporting term'], [1, 'broad context']]
      .map(([w, t]) => h('span', {class: 'nowrap'}, h('span', {class: 'wpill w' + w}, '+' + w), ' ' + t + ' ')),
    '· click a weight to cycle it (+5 → +1), ⇄ moves a keyword to another track, ✕ removes it. A +1 keyword alone never passes the keyword floor.');
  return h('div', {id: 'ai4ic'},
    h('h3', {}, '🤖 AI4IC board ', h('span', {class: 'tip muted small', title: 'A rolling side board next to your pillars and 🌍 Beyond IEEE: AI / LLM methods for analog & mixed-signal IC design, from arXiv, TCAD / DAC / ICCAD / DATE / ICLAD / ISEDA / MLCAD / NeurIPS / ICLR / ICML (OpenAlex) and your own off-pillar IEEE papers. Never a pillar: pillar scoring is untouched. A paper must pass the dual-key gate (AI method AND IC-design task); the tracks, keywords, VIPs and taste below only rank the papers that passed. 0 IEEE API calls; one Sonnet call digests the board.'}, 'ⓘ'),
      a.enabled ? h('span', {class: 'muted small'}, ` · ${x.board || 0} on the board · 🏛️ ${x.pinned || 0} pinned · ${x.pool || 0} in the pool`) : null),
    h('div', {class: 'row'}, toggle(a, 'enabled', 'enabled', 'Run the AI4IC sources on the daily run and show the 🤖 AI4IC view in DASHBOARD.html and its own report, AI4IC_BOARD.html (v3.7.1: not in the weekly report)'),
      toggle(a, 'exclude_digital', 'exclude digital-only work', 'Drop RTL / Verilog / logic synthesis / SAT / SRAM / CIM / accelerator papers unless an analog, transistor, SPICE, schematic or custom-layout cue is present'),
      num('pool_days', 30, 1095, 'pool days', 'ai4ic.pool_days: how far back the weekly pool search reaches')),
    h('div', {class: 'row aicap'},  // v3.8.1: a ceiling and two floors, never a forced quota
      intIn('max_per_track', 1, 10, 5, '📏 Max candidates per track (cap, not forced)', 'ai4ic.max_per_track (1–10, default 5): at most this many unreviewed board papers per enabled track, each under its one primary track. A scarce track shows only what passes the floors (e.g. 2 / max 5); ✅ / ⭐ / 🗄️ lets the next eligible paper of that track in. 🏛️ / 📌 pins don\'t count.'),
      intIn('min_score', 1, 40, 10, '🎯 Minimum score (min_score)', 'ai4ic.min_score (1–40, default 10): a pool paper joins the board only with at least this score (gate + rigour + weighted keywords + custom / VIP / taste).'),
      intIn('min_track_score', 0, 20, 4, '🧭 Keyword floor', 'ai4ic.min_track_score (0–20, default 4): at least this many raw keyword points (track keywords + positive custom keywords; no title boost, no rigour), so github / SPICE rigour points alone never promote an off-topic paper.')),
    ((r) => h('div', {class: 'aiprev muted', id: 'aiprev', title: r.tip}, '👁️ Board preview: ' + r.text))(aiPreviewText()),
    h('h4', {}, '🎯 Engineering Focus Tracks ', h('span', {class: 'tip muted small', title: 'v3.8.1: a track scores the sum of its matched keywords\' weights (+1 … +5; a keyword in the title counts 1.5×; a phrase inside a longer matched one counts once). The track with the most keyword points is the paper\'s one primary track: its badge, its DASHBOARD 🤖 AI4IC filter and its board slot. Keywords match whole words; a hyphen or space matches either, plurals too.'}, 'ⓘ')),
    legend,
    h('div', {class: 'aitracks'}, ...a.tracks.map(track)),
    h('div', {class: 'grid2'},
      h('div', {}, h('h4', {}, '⚖️ Custom keywords ', h('span', {class: 'tip muted small', title: 'ai4ic.custom_keywords: extra phrases with their own weight (−20 … 20, negative = push down), added once per paper.'}, 'ⓘ')),
        chips(a.custom_keywords, {weights: true, defw: 3, placeholder: 'e.g. Spectre'})),
      h('div', {}, h('h4', {}, '👤 AI4IC VIP authors ', h('span', {class: 'tip muted small', title: 'ai4ic.vip_authors: a paper co-authored by one of them gets +vip_boost (first given name + surname, as in the pillar VIP list).'}, 'ⓘ')),
        chips(a.vip_authors, {placeholder: 'e.g. Jane Doe'}),
        h('div', {class: 'row'}, num('vip_boost', 0, 10, 'VIP boost +', 'ai4ic.vip_boost (0–10, default 3)')))),
    h('h4', {}, '🏛️ AI4IC anchors ', h('span', {class: 'tip muted small', title: 'ai4ic.anchors: papers pinned on the 🤖 AI4IC board (🏛️ Anchors & Pinned), outside the per-track cap. A DOI (10.xxxx/…) or an arXiv id: 2401.12345, arXiv:2401.12345, or an arxiv.org/abs/… link. Missing papers are fetched (OpenAlex, else the arXiv API) on 🔄 Save & Refresh. ✅ / ⭐ / 📌 / 🗄️ marks on AI4IC papers also train its own taste model.'}, 'ⓘ')),
    chips(a.anchors, {placeholder: '2401.12345 or 10.1109/…', size: 28, clean: v => normId(v) || v,
      check: v => normId(v) ? null : 'An anchor is a DOI (10.xxxx/…) or an arXiv id like 2401.12345',
      label: d => anc[d] ? `${anc[d].venue} ${anc[d].year}: ${(anc[d].title || '').slice(0, 48)}${(anc[d].title || '').length > 48 ? '…' : ''}` : d,
      tip: d => anc[d] ? `${d}\n${anc[d].title}` + (anc[d].pin ? '' : '\n(not pinned yet: 🔄 Save & Refresh)') : d + ' (fetched on 🔄 Save & Refresh)'}),
    h('div', {class: 'small muted'}, '💡 Takeaway target (what the “System & Workflow Takeaway” bullet is written for; empty = a generic analog-designer workflow)'),
    ta({class: 'in wide', value: a.takeaway_target, placeholder: 'e.g. my ultra-low-power analog design flow (Cadence Virtuoso + Spectre)…',
      oninput: e => { a.takeaway_target = e.target.value; changed(); }}, {single: ''}),
    h('div', {class: 'small muted'}, 'arXiv categories'),
    chips(a.categories, {placeholder: 'e.g. cs.AR', check: v => /^[a-z-]+(\.[A-Za-z-]+)?$/.test(v) ? null : 'An arXiv category looks like cs.AR or eess.SP'}),
    h('div', {class: 'row'}, runBtn('ai4ic_refresh', null, true),
      h('a', {class: 'btn small', href: 'DASHBOARD.html#ai4ic', target: '_blank', rel: 'noopener'}, '📊 Open 🤖 AI4IC View ↗'),
      h('span', {class: 'muted small'}, `🧠 AI4IC taste: ${nt >= 4 && nn >= 4 ? 'on' : 'off'} (${nt}+ / ${nn}−; needs 4 of each from ✅ / ⭐ / 📌 vs 🗄️ / passed-over AI4IC papers)`)),
    h('p', {class: 'small muted'}, '🔒 Unselected, uncited arXiv / non-IEEE AI4IC papers never enter the share database or peers/<peer_id>.json; ✅ / ⭐ ones travel (arXiv as @misc BibTeX).'));
}
function linesList(arr) { return h('textarea', {class: 'in auto-grow', rows: 2, oninput: e => { arr.splice(0, arr.length, ...e.target.value.split('\n').map(x => x.trim()).filter(Boolean)); changed(); }}, arr.join('\n')); }
// v3.0.4: read_repos chips are plain specs; S.data_repo.read_opts[spec] = {merge_corpus, force_merge}
function dataRepoOut() {
  const d = Object.assign({}, S.data_repo), o = d.read_opts || {};
  delete d.read_opts;
  d.read_repos = (d.read_repos || []).map(s => {
    const x = o[s] || {};
    return x.merge_corpus ? Object.assign({repo: s, merge_corpus: true}, x.force_merge ? {force_merge: true} : {}) : s;
  });
  return d;
}
function simNote(x) {
  if (!x.sim) return h('div', {class: 'muted small'}, x.ready ? '' : '⏳ domain check after the next 📥 Read');
  const pct = v => Math.round((v || 0) * 100) + ' %';
  const ov = h('div', {class: 'muted small'}, `${x.sim.theirs_label || 'field not stated'} · venue overlap ${pct(x.sim.venue_overlap)} · DOI overlap ${pct(x.sim.doi_overlap)}`);
  return x.sim.kind === 'similar'
    ? h('div', {}, h('div', {class: 'small ok'}, `🟢 Similar domain detected (${x.sim.theirs_label || x.sim.mine_label}). You can keep this repo separated as a standalone dashboard, or optionally enable “Merge & Sync Corpus” to absorb its papers.`), ov)
    : h('div', {}, h('div', {class: 'small warn'}, `🟠 Different discipline detected (${x.sim.theirs_label || 'another field'} vs. ${x.sim.mine_label}). Locked to Isolated Dashboard Mode by default so its papers never mix into or pollute your SQLite store or your primary GitHub private repo!`), ov);
}
function mergeToggle(x) {
  const o = (S.data_repo.read_opts = S.data_repo.read_opts || {});
  const cur = o[x.spec] || {};
  const box = h('input', {type: 'checkbox', disabled: !x.sim, onchange: e => {
    if (e.target.checked && x.sim && x.sim.kind !== 'similar' && !confirm(`🟠 ${x.label} is a different discipline (${x.sim.theirs_label || 'another field'} vs. ${x.sim.mine_label}). Merging puts its ${fmt(x.papers)} papers into your store, and Full Sync then uploads them into your primary private repo. Merge anyway?`)) {
      e.target.checked = false; return;
    }
    o[x.spec] = e.target.checked ? Object.assign({merge_corpus: true}, x.sim && x.sim.kind !== 'similar' ? {force_merge: true} : {}) : {};
    if (!e.target.checked) delete o[x.spec];
    changed(); toast(e.target.checked ? 'Merge on: 💾 Save, then 📥 Read merges it' : 'Isolated: 💾 Save, then 📥 Read');
  }});
  box.checked = !!cur.merge_corpus;
  const mode = x.mode === 'merged' ? h('span', {class: 'tag'}, '🔀 Merged into my corpus') : h('span', {class: 'tag'}, '🔒 Isolated dashboard');
  return h('div', {}, mode, h('label', {class: 'small', title: x.sim ? '' : 'after the next 📥 Read'}, box, ' Merge & Sync Corpus'));
}
function gitIdentity(dro, dr) {  // v3.4.3: the name / e-mail on this radar's commits to the data repo
  const id = dr.identity, src = id && id.source;
  const now = !id ? null : src === 'placeholder'
    ? h('span', {class: 'warn'}, `⚠️ Commits are signed as ${id.name} <${id.email}>: a placeholder, so GitHub shows them without your profile and you are not listed as a contributor.`)
    : h('span', {class: 'ok'}, `✅ Commits are signed as ${id.name} <${id.email}>` + (src === 'git' ? ' (this computer’s git config)' : ''));
  const em = h('input', {class: 'in mono gid', type: 'email', value: dro.git_email || '', placeholder: 'GitHub no-reply e-mail', title: 'e.g. 12345678+your-login@users.noreply.github.com',
    'aria-label': 'Git e-mail', oninput: e => { dro.git_email = e.target.value.trim(); changed(); }});
  return h('div', {class: 'field'}, h('span', {class: 'flabel'}, '✍️ Git identity for repo commits ', h('span', {class: 'muted small'}, '(links your uploads to your GitHub account)')),
    h('div', {class: 'row'},
      h('input', {class: 'in gid', maxlength: 80, value: dro.git_name || '', placeholder: 'Name (your GitHub login)', 'aria-label': 'Git name',
        oninput: e => { dro.git_name = e.target.value; changed(); }}), em),
    h('p', {class: 'muted small'}, 'GitHub credits a commit to the account whose e-mail it carries. Use your GitHub no-reply address (github.com/settings/emails → “Keep my email addresses private” shows it, like 12345678+login@users.noreply.github.com) or another e-mail verified on your account. This is not the ✉️ Contact E-mail of Step 1, which only goes to Crossref / OpenAlex. Empty = this computer’s git config, or a placeholder if it has none. Used only for the radar’s own commits; no git config is changed.'),
    now ? h('p', {class: 'small'}, now) : null);
}
function renderRepo() {
  const dr = ST.data_repo;
  const head = dr.connected
    ? h('div', {class: 'kv'},
        h('b', {}, 'Status'), h('span', {class: 'ok'}, `🟢 Connected to ${repoName(dr.remote_url) || 'your data repo'}`),
        h('b', {}, 'Clone'), h('code', {}, dr.dir),
        h('b', {}, 'Shared corpus'), h('span', {}, `${fmt(dr.papers)} papers in paper_store_clean_share.sqlite`,
          dr.missing_here ? h('span', {class: 'warn'}, ` · ${fmt(dr.missing_here)} not in your store yet`) : (dr.missing_here === 0 ? h('span', {class: 'ok'}, ' · all in your store') : null)),
        h('b', {}, 'Last commit'), dr.commit ? h('span', {}, h('code', {}, dr.commit.hash), ` ${dr.commit.date.replace('T', ' ').slice(0, 16)} · `, h('span', {class: 'muted'}, dr.commit.subject)) : h('span', {class: 'muted'}, '–'),
        h('b', {}, 'You'), h('span', {}, dr.me || '–'))
    : h('div', {id: 'repoopts'},
        h('p', {class: 'warn'}, '⚠️ No primary data repo yet', h('span', {class: 'muted small'}, ` (${dr.reason})`)),
        h('h3', {}, '✨ Option 1: create your own private data repo'),
        h('p', {class: 'small'}, 'With the GitHub CLI (gh) signed in, the repo is created for you.'),
        howBox('Your corpus, your GitHub account: with the GitHub CLI (gh) signed in, the repo is created for you; otherwise create an empty private repo on github.com first. The protocol files, your clean corpus and your overlay are pushed to main.'),
        (() => {
          const go = () => { const v = spec.value.trim(); if (!v) return alert('Type owner/name (or a clone URL) first.'); run('init_data_repo', {spec: v}); };
          const spec = ta({class: 'in mono', placeholder: 'your-name/my-paper-radar-data', 'aria-label': 'owner/name or URL'}, {single: '', enter: go});
          return h('div', {class: 'field'}, h('span', {class: 'flabel'}, 'Repo (owner/name or clone URL)'), spec,
            h('div', {class: 'row'}, h('button', {class: 'btn primary', 'data-run': 'init_data_repo', title: RUN_TIPS.init_data_repo, onclick: go}, D.actions.init_data_repo)));
        })(),
        h('h3', {}, '📥 Option 2: clone a data repo someone shared with you'),
        h('p', {class: 'small'}, 'Git asks you to sign in to GitHub once.'),
        howBox('A collaborator with access can clone it here and load the shared corpus (papers, abstracts, digests) without a terminal. Git asks you to sign in to GitHub once. (Read access only? Add it under “Shared repos to read” instead.)'),
        (() => {
          const url = ta({class: 'in wide mono', value: D.data_url, 'aria-label': 'clone URL'}, {single: ''});
          const dir = ta({class: 'in wide mono', value: S.data_repo_dir || '../ic-paper-radar-data', 'aria-label': 'clone folder'}, {single: ''});
          return h('div', {}, h('div', {class: 'field'}, h('span', {class: 'flabel'}, 'Repo URL'), url),
            h('div', {class: 'field'}, h('span', {class: 'flabel'}, 'Into folder ', h('span', {class: 'muted small'}, '(paths.data_repo_dir)')), dir),
            h('div', {class: 'row'}, h('button', {class: 'btn primary', 'data-run': 'clone', onclick: () => {
              const d = dir.value.trim();
              run('pull_data_repo', {clone_url: url.value.trim(), clone_dir: d === '../ic-paper-radar-data' ? '' : d}); }}, '📥 Clone & Connect Private Data Repo'),
              h('span', {class: 'muted small'}, 'relative folders are next to the radar folder’s scripts')));
        })());
  const peers = dr.peers.length ? h('table', {class: 'mini'}, h('thead', {}, h('tr', {}, h('th', {}, 'Peer'), h('th', {}, 'Rows'), h('th', {}, '✅'), h('th', {}, '⭐'), h('th', {}, 'Updated'), h('th', {}, 'Page'))),
      h('tbody', {}, dr.peers.map(p => h('tr', {}, h('td', {}, h('b', {}, p.id), p.me ? h('span', {class: 'tag'}, 'you') : null,
        p.pillars && p.pillars.length ? h('div', {class: 'muted small'}, p.pillars.map(x => String(x).replace(/^Pillar\s*\d+\s*[—–-]\s*/, '')).join(' · ')) : null),
        h('td', {}, fmt(p.rows)), h('td', {}, fmt(p.selected)), h('td', {}, fmt(p.cited)), h('td', {class: 'small'}, (p.updated || '').replace('T', ' ')),
        h('td', {}, p.href ? h('a', {href: p.href}, `👥 ${p.id}'s Radar ↗`) : h('span', {class: 'muted small'}, p.me ? 'your dashboard' : 'after the next Read'))))))
    : h('p', {class: 'muted small'}, 'No peer overlays yet.');
  const dro = S.data_repo;
  const ax = STARTER ? S.arxiv : null;
  const rr = (dr.read_repos || []);
  const reads = h('div', {}, h('h3', {}, '📚 Shared repos to read (data_repo.read_repos)'),
    h('p', {class: 'small muted'}, 'OTHER teams’ data repos you only want to look at (read access is enough). They are downloaded, never pushed to, and by default each one is a separate dashboard (📚 Switch Radar / Repo) that adds nothing to your own papers. Not needed for your own team’s repo: that one is remote_url above.'),
    howBox('Private data repos your collaborators shared with you (read access is enough): pulled into <data_repo_dir>_peers/ and never pushed. Each one is an isolated dashboard by default (📚 Switch Radar / Repo in the dashboard header; 0 papers enter your store); merge a similar-domain repo into your corpus with “Merge & Sync Corpus”. owner/name, a clone URL or a local folder.'),
    chips(dro.read_repos, {placeholder: 'colleague/their-paper-radar-data, a clone URL or a folder', long: true,
      check: v => (/^[A-Za-z0-9][\w.-]*\/[\w.-]+$/.test(v) || /^(https:\/\/[A-Za-z0-9.-]+\/|git@[A-Za-z0-9.-]+:)[\w.-]+\/[\w.-]+$/.test(v) || /[\\/]/.test(v)) ? null : 'owner/name, https://…, git@… or a folder'}),
    rr.length ? h('table', {class: 'mini'}, h('tbody', {}, rr.map(x => h('tr', {}, h('td', {class: 'small'}, h('code', {}, x.spec),
      h('div', {class: 'muted small'}, x.error ? h('span', {class: 'warn'}, x.error) : (x.ready ? `${fmt(x.papers)} papers` : '⏳ pulled on the next 📥 Read'))),
      h('td', {}, simNote(x)), h('td', {}, mergeToggle(x)))))) : null);
  fill($('#c-repo'), h('h2', {}, '🤝 Private Shared Repo & Peer Sync'),
    h('div', {class: 'runbar'}, runBtn('pull_data_repo'), runBtn('sync_data_repo', null, false, '🔄 Full Sync with Primary Repo'),
      !dr.connected ? h('button', {class: 'btn', title: 'Create your own private data repo, or clone one shared with you', onclick: () => {
        const e = $('#repoopts'); if (!e) return; e.scrollIntoView({behavior: 'smooth', block: 'center'});
        const i = e.querySelector('.in'); if (i) setTimeout(() => i.focus({preventScroll: true}), 350); }}, '📦 Clone / Init') : null),
    h('p', {class: 'muted small'}, dr.connected ? '📥 Read pulls only (safe any time) · 🔄 Full Sync also pushes to your repo' + (S.schedule && S.schedule.auto_upload_repo !== false ? ` (automatic on Fridays at ${S.schedule.upload_time}: ⏰ Friday Schedule below).` : '.')
      : (dro.read_repos.length ? 'Read works now (shared repos only); Full Sync needs your own repo: 📦 Clone / Init below.' : 'Solo use works without a repo. For a team: 📦 Clone / Init below.')),
    head,
    h('h3', {}, 'My sharing'), h('p', {id: 'sharestats', class: 'small'}),
    h('label', {class: 'field'}, h('span', {class: 'flabel'}, '👤 peer_id ', h('span', {class: 'muted small'}, '(your nickname inside the shared repo)')),
      h('input', {class: 'in', maxlength: 39, style: 'max-width:360px', value: dro.peer_id, placeholder: dr.me || 'your-name',
        title: 'Your name in the shared repo (peers/<peer_id>.json). Empty = the clone\'s git user.name.', oninput: e => { dro.peer_id = e.target.value.trim(); changed(); }})),
    h('p', {class: 'muted small'}, 'How your colleagues see you: your marks are published as peers/<peer_id>.json and show up for them as “👥 <peer_id>’s Radar”. Any short name (e.g. sli25). It is not a GitHub login and needs no account.'),
    gitIdentity(dro, dr),
    h('label', {class: 'field'}, h('span', {class: 'flabel'}, '🔗 remote_url ', h('span', {class: 'muted small'}, '(the ONE shared repo you sync with: read and write)')),
      ta({class: 'in mono', value: dro.remote_url, placeholder: 'https://github.com/owner/their-paper-radar-data.git',
        title: 'The primary data repo: pulled on 📥 Read and pushed to on 🔄 Full Sync / Fridays.', oninput: e => { dro.remote_url = e.target.value.trim(); changed(); }}, {single: ''})),
    h('p', {class: 'muted small'}, 'The GitHub repo this radar both pulls from and pushes to (📥 Read, 🔄 Full Sync and the Friday upload). Your team shares one: the owner creates it (📦 Clone / Init → Option 1) and invites the others with write access; everyone else puts the same URL here (Option 2 fills it in). You need write access to push. A new computer with this URL clones the repo automatically. Empty = solo use, nothing is shared.'),
    h('div', {class: 'row'}, toggle(dro, 'share_tags', '🏷️ Share my curated tags & peer radar (✅ / ⭐ / 🔬 / Pillars) to the shared repo',
        'data_repo.share_tags: write peers/<peer_id>.json so collaborators see your radar. Off: syncs still pull peers and share clean papers, and your peers/<peer_id>.json is removed from the repo in the next sync.')),
    h('p', {class: 'muted small'}, '🔒 Your 🏷️ text notes (user_note) stay on this computer unless “share my 🏷️ notes” is ticked, and never leave it while tag sharing is off.'),
    h('div', {class: 'row'}, toggle(dro, 'share_notes', 'share my 🏷️ notes', 'Include your 🏷️ text notes in peers/<peer_id>.json (only while tag sharing is on)'),
      toggle(dro, 'adopt_external', 'adopt shared papers ≥ min_score', 'Merged papers that score ≥ min_score with your keywords join your archive (and can reach your pillars)')),
    STARTER ? h('div', {}, h('h3', {}, 'arXiv feed (optional)'),
      h('div', {class: 'row'}, toggle(ax, 'enabled', 'enabled', 'Run the arXiv queries on the weekly run'), toggle(ax, 'share', 'share arXiv papers', 'Include them in the shared corpus (selected or cited ones always are)')),
      h('div', {class: 'grid2'},
        h('div', {}, h('div', {class: 'small muted'}, 'Queries (one arXiv search_query per line)'), linesList(ax.queries)),
        h('div', {}, h('div', {class: 'small muted'}, 'must_all: one group per line, terms separated by commas (a paper needs a term of every group)'),
          h('textarea', {class: 'in auto-grow', rows: 2, oninput: e => { ax.must_all = e.target.value.split('\n').map(l => l.split(',').map(x => x.trim()).filter(Boolean)).filter(g => g.length); changed(); }},
            (ax.must_all || []).map(g => g.join(', ')).join('\n')))),
      h('div', {class: 'grid2'}, h('div', {}, h('div', {class: 'small muted'}, 'Categories (empty = all)'), chips(ax.categories, {placeholder: 'e.g. cs.AR', check: v => /^[a-z-]+(\.[A-Za-z-]+)?$/.test(v) ? null : 'An arXiv category looks like cs.AR or eess.SP'})),
        h('div', {}, h('div', {class: 'small muted'}, 'exclude_any'), chips(ax.exclude_any, {placeholder: 'e.g. quantum'})))) : null,
    reads,
    h('h3', {}, 'Peers'), peers);
  renderRepoStats(); lockRun();
}

// ---------- v3.0: deployment selector (💻 / 🌐 / 🏢 easter egg) ----------
function modal(title, body, buttons) {
  const m = $('#modal');
  fill(m, h('div', {class: 'mbox', role: 'dialog', 'aria-modal': 'true'}, h('h2', {}, title), body,
    h('div', {class: 'runbar', style: 'justify-content:flex-end;margin-top:14px'}, buttons)));
  m.hidden = false;
  m.onclick = e => { if (e.target === m) m.hidden = true; };
}
function enterprise() {
  modal('🚧 ERROR 402: COFFEE & CONSULTING BUDGET REQUIRED', h('div', {},
    h('p', {}, 'Deploying a multi-tenant public cluster with Kubernetes, corporate SSO, firewall traversal, and legal compliance is NOT a problem I solve for free! 😂 Either switch back to Single PC / Tailscale Virtual LAN ($0 and works in 2 minutes), or bring specialty coffee and contact the author at github.com/jdong-p!'),
    h('p', {class: 'muted'}, '部署带 Kubernetes、企业 SSO、防火墙穿透和合规审查的多租户公共集群？这可不是免费解决的问题！😂 要么切回单机 / Tailscale 虚拟局域网（零成本，两分钟搞定），要么带上精品咖啡，到 github.com/jdong-p 联系作者！'),
    h('p', {class: 'small muted'}, 'Nothing was changed in config.json.')),
    [h('button', {class: 'btn primary', onclick: () => { $('#modal').hidden = true; S.deployment = 'local'; renderDeploy(); changed(); }}, '😅 Back to Single PC'),
     h('a', {class: 'btn', href: 'https://github.com/jdong-p/engineer-paper-radar', target: '_blank', rel: 'noopener'}, '⭐ Star / Contact on GitHub')]);
}
function renderDeploy() {
  const dp = ST.deploy || {}, cur = S.deployment;
  const card = (k, icon, title, sub, onclick) => h('button', {class: 'dcard' + (cur === k ? ' on' : ''), onclick}, h('span', {class: 'di'}, icon),
    h('b', {}, title), h('span', {class: 'muted small'}, sub));
  const mesh = cur === 'mesh_lan' ? h('div', {class: 'dmesh'},
    h('h3', {}, '🌐 LAN / Tailscale hosts (sync_server.hosts)'),
    h('p', {class: 'small muted'}, STARTER
      ? `The --gui server also listens on these private-LAN / Tailscale IPs (port ${dp.gui_port}), each behind the per-launch key; its links are in _system/gui_link.txt. Only addresses like 192.168.x.x, 10.x.x.x or 100.64–127.x.x (Tailscale) are used.`
      : `radar_sync_server.py answers on :${dp.port}; these hosts are the addresses your pages try (127.0.0.1 first). Your phone opens the key link from Open_on_iPhone.txt once.`),
    chips(S.sync_hosts, {placeholder: "this PC's LAN or Tailscale IP", check: v => /^[A-Za-z0-9][A-Za-z0-9.-]{0,99}$/.test(v) ? null : 'A host name or IP address'}),
    h('div', {class: 'row small'}, dp.phone_link ? h('a', {href: dp.phone_link}, '📱 Open_on_iPhone.txt (the key link for your phone)') : null,
      dp.gui_link ? h('span', {class: 'muted'}, `🔑 GUI links: ${dp.gui_link}`) : null),
    h('h3', {}, '🗓️ Task Scheduler (copy into a terminal on the radar computer)'),
    (dp.tasks || []).map(cmdRow)) : null;
  fill($('#c-deploy'), h('h2', {}, '🖥️ Deployment', h('span', {class: 'muted small'}, 'where the radar runs and who can reach it')),
    h('div', {class: 'dgrid'},
      card('local', '💻', 'Single PC / Standalone', 'GUI and sync on 127.0.0.1 only · local SQLite + your private GitHub data repo', () => { S.deployment = 'local'; renderDeploy(); changed(); }),
      card('mesh_lan', '🌐', 'Virtual Mesh LAN Hub', 'Tailscale / ZeroTier + a mini-PC · phone and laptops over the tailnet', () => { S.deployment = 'mesh_lan'; renderDeploy(); changed(); }),
      card('enterprise', '🏢', 'Enterprise / Public Multi-Tenant', 'Kubernetes, SSO, the works…', enterprise)),
    mesh);
}

// ---------- v3.0: domain presets ----------
let PRESET_PENDING = null;  // static page: [[path, value]…] to apply on 💾 Save
async function applyPreset(k) {
  const pr = D.presets.find(x => x.key === k);
  if (!confirm(`Switch this radar to the “${pr.icon} ${pr.label}” preset?\n\nIt sets domain_preset and its evidence cues (badge: ${pr.badge.si_icon} ${pr.badge.si} / ${pr.badge.sim_icon} ${pr.badge.sim}). Your pillars, keywords and marks stay as they are.`)) return;
  const rv = pr.venues.length && confirm(`Also REPLACE your venue list with the preset's ${pr.venues.length} starter venues?\n\n${pr.venues.join(', ')}\n\nOK = replace · Cancel = keep my venues`);
  if (API) {
    const r = await call('POST', '/api/config', {config: {apply_preset: {key: k, replace_venues: !!rv}}});
    if (!r.ok) return alert('Not applied: ' + r.error);
    ST = r.status; S = r.editable; buildKW(); renderAll(); baseline = snapshot(); changed();
    return toast(`Preset applied: ${r.changed.join(', ') || 'nothing changed'}. ▶ Run & Update re-scores with it.`, 6000);
  }
  const c = D.preset_changes[k];
  PRESET_PENDING = rv && c.venues ? c.venues : c.base;
  for (const [path, v] of PRESET_PENDING) {  // v3.3.0: the staged venue list shows in Step 1 right away
    if (path.join('.') === 'venues') S.venues = clone(v);
    if (path.join('.') === 'catch_up.flagship_venues') S.flagship_venues = clone(v);
  }
  S.domain_preset = k; renderPreset(); renderVenues(); changed();
  toast('Preset staged: 💾 Save config.json writes it.', 5000);
}
function renderPreset() {
  fill($('#c-preset'), h('h2', {}, '🧭 Domain preset', h('span', {class: 'muted small'}, 'IC design is the default; the radar works for other fields too')),
    h('div', {class: 'dgrid'}, D.presets.map(pr => h('div', {class: 'dcard' + (S.domain_preset === pr.key ? ' on' : '')},
      h('span', {class: 'di'}, pr.icon), h('b', {}, pr.label), h('span', {class: 'muted small'}, pr.sources),
      h('span', {class: 'small'}, `${pr.badge.si_icon} ${pr.badge.si} · ${pr.badge.sim_icon} ${pr.badge.sim}`),
      S.domain_preset === pr.key ? h('span', {class: 'tag'}, 'active') : h('button', {class: 'btn small', onclick: () => applyPreset(pr.key)}, 'Apply')))),
    howBox('A venue with "source": "pubmed" (NCBI E-utilities; "query" = a PubMed term, empty = your strongest keywords) or "biorxiv" / "medrxiv" (api.biorxiv.org; optional "categories") is fetched by those adapters; other venues by Crossref (ISSN) and the IEEE API.'));
}

// ---------- v3.3.0: Step 1 · 📚 Watched Venues (catalog, custom lookup, live check + confirmation) ----------
const VCAT = D.venue_catalog || {groups: [], venues: []};
const SRC_LABEL = {pubmed: '🧬 PubMed', biorxiv: '🧪 bioRxiv', medrxiv: '🩺 medRxiv'};
let VREQ = null;
function isFlag(s) { return (S.flagship_venues || []).includes(s); }
function vBadge(v) {
  if (v.source) return h('span', {class: 'vb'}, SRC_LABEL[v.source] || v.source);
  if (v.type === 'conference') return h('span', {class: 'vb', title: 'container_regex: the proceedings title must match it'}, '🎤 Conf', v.container_regex ? h('code', {}, v.container_regex) : null);
  return h('span', {class: 'vb'}, '📖 Journal', (v.issn || []).length ? ' · ISSN ' + v.issn.join(' / ') : '');
}
function watched(v) {  // the watched venue with the same short code (or, for a journal, a shared ISSN)
  const iss = new Set(v.issn || []);
  return (S.venues || []).find(x => x.short.toLowerCase() === v.short.toLowerCase() || (v.type === 'journal' && (x.issn || []).some(i => iss.has(i))));
}
function setClaudeMode(m) {  // v3.4.0: saves only claude.mode (the server writes claude.enabled as its mirror)
  const was = S.claude_mode;
  S.claude_mode = m;
  return Promise.resolve(saveKeys({claude_mode: m}, 'Claude AI: ' + (CLAUDE_MODES.find(x => x[0] === m) || [, m])[1], () => { S.claude_mode = was; }))
    .then(() => renderTopic());  // the Topic Dive's 0-Token Fast Mode box follows 🧮 Draft
}
async function venuesChanged(msg, undo) {  // saves only venues + catch_up.flagship_venues; other edits stay unsaved
  renderVenues(); renderAdvanced(); renderSteps(); changed();
  if (!API) return toast(msg + ' · 💾 Save Config writes config.json', 6000);
  let r; try { r = await call('POST', '/api/config', {config: {venues: S.venues, flagship_venues: S.flagship_venues}}); } catch (e) { r = {ok: false, error: String(e)}; }
  if (!r.ok) { alert('Not saved: ' + r.error); if (undo) undo(); }
  else {
    S.venues = r.editable.venues; S.flagship_venues = r.editable.flagship_venues; ST = r.status;
    try { const bl = JSON.parse(baseline); bl.venues = S.venues; bl.flagship_venues = S.flagship_venues; baseline = JSON.stringify(bl); } catch (e) {}
    toast(r.changed.length ? msg + ' (saved: ' + r.changed.join(', ') + ')' : 'No change to save', 5000);
  }
  renderVenues(); renderAdvanced(); renderSteps(); changed();
}
function toggleFlag(s) {
  const before = clone(S.flagship_venues || []), on = !before.includes(s);
  S.flagship_venues = on ? [...before, s] : before.filter(x => x !== s);
  venuesChanged(on ? `⭐ ${s} is a flagship venue: its papers rank higher in the weekly catch-up` : `${s} is no longer a flagship venue`,
    () => { S.flagship_venues = before; });
}
function removeVenue(i) {
  const v = S.venues[i];
  if (S.venues.length <= 1) return alert('Keep at least one venue.');
  if (!confirm(`Stop watching ${v.short} (${v.name})?\n\nThe next runs no longer fetch or backfill it. Papers already in your store stay, with their marks and notes.`)) return;
  const bv = clone(S.venues), bf = clone(S.flagship_venues || []);
  S.venues.splice(i, 1); S.flagship_venues = bf.filter(x => x !== v.short);
  venuesChanged(`${v.short} is no longer watched (its papers stay in your store)`, () => { S.venues = bv; S.flagship_venues = bf; });
}
function addVenue(v, flag) {
  const w = watched(v);
  if (w) return alert(`${w.short} is already watched (same short code or ISSN): pick another short code.`);
  const bv = clone(S.venues || []), bf = clone(S.flagship_venues || []);
  S.venues = [...bv, v]; if (flag) S.flagship_venues = [...bf, v.short];
  $('#modal').hidden = true;
  venuesChanged(`${v.short} added: the next ▶ Run fetches it`, () => { S.venues = bv; S.flagship_venues = bf; });
}
function renderVenues() {
  const el = $('#c-venues'); if (!el) return;
  const V = S.venues || [], nf = V.filter(v => isFlag(v.short)).length;
  const q = ta({class: 'in', placeholder: 'ISSN (e.g. 0018-9480), a journal title, or a conference name…', 'aria-label': 'venue to look up'}, {single: ' ', enter: () => lookup()});
  const typ = h('select', {class: 'in', 'aria-label': 'venue type'}, h('option', {value: 'auto'}, 'Auto-detect'),
    h('option', {value: 'journal'}, '📖 Journal'), h('option', {value: 'conference'}, '🎤 Conference'));
  const short = h('input', {class: 'in w6', placeholder: 'code (optional)', maxlength: 20, 'aria-label': 'short code'});
  const rx = ta({class: 'in mono', placeholder: 'container_regex (conferences, optional): 🪄 Suggest writes one from the name', 'aria-label': 'container regex'}, {single: ''});
  const lookup = () => verifyVenue({query: q.value.trim(), type: typ.value, short: short.value.trim(), regex: rx.value.trim()});
  const suggest = async () => {
    const n = q.value.trim(); if (!n) return alert('Type the conference name first.');
    if (!API) return alert('🪄 Suggest needs the Control Center server.');
    const r = await call('POST', '/api/verify_venue', {suggest: n});
    if (!r.ok) return alert(r.error || 'No suggestion');
    rx.value = r.regex; typ.value = 'conference'; grow(rx);
  };
  fill(el, h('h2', {}, '📚 Watched Venues (Journals & Conferences)', h('span', {class: 'muted small'}, `${V.length} venues · ⭐ ${nf} flagship`)),
    howBox('The radar fetches new papers (and, with an IEEE key, backfills older ones) from these venues: journals by ISSN (Crossref, IEEE API), conferences by their proceedings title, kept only when the title matches the venue\'s container_regex. ⭐ Flagship venues rank higher in the weekly ⏪ catch-up (catch_up.flagship_venues). ✕ Remove stops future fetching only: papers already in your store stay. Before a venue is added it is checked live against Crossref and OpenAlex (no API key) and you confirm what was found. A pattern that is too broad (.*, IEEE, a year, one generic word) or can hang the radar ((a+)+) is refused.'),
    V.length ? h('div', {class: 'vgrid'}, V.map((v, i) => h('div', {class: 'vcard' + (isFlag(v.short) ? ' flag' : '')},
      h('div', {class: 'vtop'}, h('b', {class: 'vshort'}, v.short), vBadge(v)),
      h('div', {class: 'small vname'}, v.name || ''),
      h('div', {class: 'vact'},
        v.source ? null : h('button', {class: 'btn small vflag' + (isFlag(v.short) ? ' on' : ''), title: 'Flagship: its papers rank higher in the weekly catch-up', onclick: () => toggleFlag(v.short)}, isFlag(v.short) ? '⭐ Flagship' : '☆ Flagship'),
        h('button', {class: 'btn small', title: 'Stop watching (papers in your store stay)', onclick: () => removeVenue(i)}, '✕ Remove')))))
      : h('p', {class: 'warn small'}, 'No venues: add one below.'),
    h('div', {class: 'vadd'}, h('h3', {}, '➕ Add a venue'),
      h('div', {class: 'row'}, h('button', {class: 'btn primary', onclick: catalogModal}, '📋 Quick-Pick Catalog'),
        h('span', {class: 'muted small'}, `${VCAT.venues.length} common IC / ECE venues (RF, power, EDA, devices, sensors…) with checked ISSNs and strict title patterns`)),
      h('div', {class: 'vcustom'}, h('div', {class: 'small muted'}, '🔍 Custom venue: an ISSN, a journal title or a conference name'), q,
        h('div', {class: 'row'}, typ, short, h('button', {class: 'btn', onclick: suggest, title: 'Write a container_regex from the conference name'}, '🪄 Suggest regex')),
        rx, h('div', {class: 'row'}, h('button', {class: 'btn primary', onclick: lookup}, '🔍 Look Up & Verify'),
          h('span', {class: 'muted small'}, API ? 'asks Crossref + OpenAlex (5–30 s), then shows what it found' : 'the live check needs the Control Center server')))));
}
function catalogModal() {
  const body = h('div', {class: 'planbody'}, VCAT.groups.map(g => h('div', {class: 'vcatg'}, h('h3', {}, g.label),
    h('div', {class: 'chips'}, VCAT.venues.filter(c => c.group === g.key).map(c => {
      const v = c.venue, w = watched(v);
      return h('button', {class: 'btn small vpick' + (w ? ' on' : ''), disabled: !!w,
        title: v.name + (v.issn.length ? ' · ISSN ' + v.issn.join(' / ') : '') + (v.container_regex ? ' · regex ' + v.container_regex : '') + (w ? ' (already watched)' : ''),
        onclick: () => verifyVenue({catalog: v.short})}, (w ? '✓ ' : v.type === 'conference' ? '🎤 ' : '📖 ') + v.short);
    })))));
  modal('📋 Quick-Pick Venue Catalog', h('div', {}, h('p', {class: 'small muted'}, 'Pick a venue: it is checked live (Crossref + OpenAlex) and you confirm before it joins your list. Hover a venue for its full title. ✓ = already watched.'), body),
    [h('button', {class: 'btn', onclick: () => { $('#modal').hidden = true; }}, 'Close')]);
  const mb = $('#modal .mbox'); if (mb) mb.classList.add('wide');
}
async function verifyVenue(req) {
  if (!API) {
    if (!req.catalog) return alert('The live venue check needs the Control Center server: Start_Radar_GUI / python briefing.py --gui (or open this page from the radar\'s sync server).');
    const c = VCAT.venues.find(x => x.venue.short === req.catalog);
    return showVerify({ok: true, kind: c.venue.type, title: c.venue.name, venue: clone(c.venue), offline: true, catalog: true, regex: c.venue.container_regex,
      warnings: ['Static page: the live Crossref / OpenAlex check is skipped (catalog entries were checked when the catalog was built)'], errors: []}, req);
  }
  if (!req.catalog && !req.query) return alert('Type an ISSN, a journal title or a conference name.');
  const id = VREQ = {};
  modal('⏳ Checking the venue…', h('p', {}, 'Asking Crossref and OpenAlex (no API key). This takes 5–30 seconds.'),
    [h('button', {class: 'btn', onclick: () => { VREQ = null; $('#modal').hidden = true; }}, 'Cancel')]);
  let r; try { r = await call('POST', '/api/verify_venue', req); } catch (e) { r = {ok: false, error: String(e)}; }
  if (VREQ !== id) return;  // cancelled, or a newer check started
  showVerify(r, req);
}
function paperList(ps, cls) {
  return h('ul', {class: 'vlist' + (cls ? ' ' + cls : '')}, ps.map(p => h('li', {}, h('span', {class: 'muted small'}, (p.date || '') + ' '),
    p.doi ? h('a', {href: 'https://doi.org/' + p.doi, target: '_blank', rel: 'noopener'}, p.title) : p.title,
    p.container && cls === 'samples' ? h('div', {class: 'muted small'}, p.container) : null)));
}
function titleList(ms, cls) {
  return h('ul', {class: 'vlist ' + cls}, ms.map(m => h('li', {}, m.title, h('span', {class: 'muted small'},
    ` · ${fmt(m.n)} ${m.source === 'Crossref' ? 'papers' : 'works (' + m.source + ')'}${m.years && m.years.length ? ' · ' + m.years.join(', ') : ''}`))));
}
function showVerify(r, req) {
  const cancel = h('button', {class: 'btn', onclick: () => { $('#modal').hidden = true; }}, 'Cancel');
  if (!r.ok) return modal('⚠️ Venue not verified', h('p', {class: 'warn'}, r.error || 'unknown error'), [cancel]);
  const v = r.venue, conf = r.kind === 'conference', kids = [];
  const short = h('input', {class: 'in w6', value: v.short, maxlength: 20, 'aria-label': 'short code'});
  const flag = h('input', {type: 'checkbox'});
  if ((r.errors || []).length) kids.push(h('div', {class: 'verr'}, r.errors.map(e => h('p', {}, '⛔ ' + e))));
  if ((r.warnings || []).length) kids.push(h('div', {class: 'vwarn'}, r.warnings.map(w => h('p', {class: 'small'}, '⚠️ ' + w))));
  let rx = null;
  if (!conf) {
    kids.push(h('div', {class: 'kv'}, h('b', {}, 'Official title'), h('span', {}, r.title || v.name),
      h('b', {}, 'Publisher'), h('span', {}, r.publisher || v.publisher || '–'),
      h('b', {}, 'ISSN'), h('span', {}, r.offline ? (v.issn || []).join(' / ') : `print ${r.issn_print || '–'} · electronic ${r.issn_online || '–'}`),
      h('b', {}, 'OpenAlex works'), h('span', {}, r.works_count == null ? '–' : fmt(r.works_count))));
    if ((r.recent || []).length) kids.push(h('h3', {}, '🆕 Recent papers with this ISSN'), paperList(r.recent));
    if ((r.alternates || []).length) kids.push(h('h3', {}, 'Not this one? Other matches'), h('div', {class: 'chips'}, r.alternates.map(a =>
      h('button', {class: 'btn small', title: `${a.publisher || ''} · ${fmt(a.works_count)} works`, onclick: () => verifyVenue({query: a.issn_l, type: 'journal'})}, `${a.name} (${a.issn_l})`))));
  } else {
    rx = ta({class: 'in mono', value: r.regex || v.container_regex || '', 'aria-label': 'container regex'}, {single: ''});
    kids.push(h('div', {class: 'kv'}, h('b', {}, 'Conference'), h('span', {}, v.name),
      h('b', {}, 'Checked'), h('span', {}, r.offline ? '– (static page)' : `${fmt(r.checked)} recent proceedings papers (Crossref) + OpenAlex sources`)),
      h('div', {class: 'small muted'}, 'container_regex (case-insensitive; the proceedings title must match it)' + (r.suggested_regex ? ' · 🪄 suggested from the name' : '')),
      rx, API ? h('div', {class: 'row'}, h('button', {class: 'btn small', onclick: () => verifyVenue(Object.assign({}, req, {regex: rx.value.trim()}))}, '🔁 Re-test this regex')) : null);
    if (!r.offline) {
      kids.push(h('h3', {}, `✅ Matched container titles (${r.matched.length})`),
        r.matched.length ? titleList(r.matched, 'ok') : h('p', {class: 'warn small'}, 'None: the regex is too strict, or the name is off.'),
        h('h3', {}, `🛡️ Excluded lookalikes (${r.excluded.length})`),
        r.excluded.length ? titleList(r.excluded, 'exc') : h('p', {class: 'muted small'}, 'No lookalike titles came up.'));
      if ((r.samples || []).length) kids.push(h('h3', {}, '🆕 Recent matching papers'), paperList(r.samples, 'samples'));
    }
  }
  kids.push(h('div', {class: 'row vconf'}, h('label', {}, 'Short code ', short), h('label', {}, flag, ' ⭐ Flagship')));
  const blocked = (r.errors || []).length || (conf && !r.offline && !(r.matched || []).length);
  const ok = h('button', {class: 'btn primary', disabled: !!blocked, title: blocked ? 'Fix the problem above first' : 'Add it to the watched venues and save config.json', onclick: () => {
    const nv = clone(v); nv.short = short.value.trim();
    if (!/^[A-Za-z0-9][A-Za-z0-9 .&+\/_-]{0,19}$/.test(nv.short)) return alert('Short code: letters, digits, space . & + / _ - (at most 20).');
    addVenue(nv, flag.checked);
  }}, '✅ Confirm & Add Venue');
  if (rx) rx.addEventListener('input', () => {  // an edited pattern must be re-tested before it is added
    const edited = rx.value.trim() !== (r.regex || v.container_regex || '');
    ok.disabled = !!blocked || (edited && !!API); ok.title = edited && API ? 'Re-test the edited regex first' : ok.title;
  });
  modal((conf ? '🎤 ' : '📖 ') + (r.catalog ? 'Catalog venue: ' : 'Is this the venue? ') + v.short, h('div', {class: 'planbody'}, kids), [cancel, ok]);
  const mb = $('#modal .mbox'); if (mb) mb.classList.add('wide');
}

// ---------- v3.0: full-text search (FTS5, bm25) ----------
let SEARCH_T = null;
const esc = s => String(s == null ? '' : s).replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
function renderSearch() {
  const out = h('div', {id: 'sresults'});
  const inp = ta({class: 'in wide', placeholder: 'Search the whole store: title ×5, 🏷️ notes ×3, index terms, authors, abstract (e.g. “bootstrapped switch”, Makinwa)…'},
    {single: ' ', enter: () => { clearTimeout(SEARCH_T); doSearch(inp.value, out); }});
  inp.addEventListener('input', () => { clearTimeout(SEARCH_T); SEARCH_T = setTimeout(() => doSearch(inp.value, out), 250); });
  fill($('#c-search'), h('h2', {}, '🔎 Search the store', h('span', {class: 'muted small'}, ST.store.fts ? 'SQLite FTS5 · bm25 · milliseconds' : 'LIKE search (no FTS5 index yet)')),
    API ? [inp, out] : h('p', {class: 'muted small'}, 'Needs the Control Center server (Start_Radar_GUI / briefing.py --gui, or the radar\'s sync server). In a terminal: python briefing.py --recall "<words>".'));
}
async function doSearch(q, out) {
  if (!q.trim()) return fill(out);
  const r = await call('GET', '/api/search?q=' + encodeURIComponent(q));
  if (!r.ok) return fill(out, h('p', {class: 'warn small'}, r.error || 'search failed'));
  const mark = t => esc(t || '').replace(/\[/g, '<mark>').replace(/\]/g, '</mark>');
  fill(out, h('p', {class: 'muted small'}, `${r.results.length} best matches (${r.mode})`),
    h('table', {class: 'mini'}, h('tbody', {}, r.results.map(x => h('tr', {},
      h('td', {class: 'small'}, `${x.venue || ''} ${(x.published || '').slice(0, 4)}`),
      h('td', {}, h('a', {href: 'https://doi.org/' + x.doi, target: '_blank', rel: 'noopener'}, x.title),
        h('div', {class: 'muted small', html: mark(x.snip)}), x.user_note ? h('div', {class: 'small'}, '🏷️ ' + x.user_note) : null),
      h('td', {class: 'small'}, [x.user_mark === 'selected' ? '✅' : '', x.cited ? '⭐' : '', x.user_mark === 'archived' ? '🗄️' : '', x.status].join(' ')))))));
}

// ---------- v3.0.1: cite this software (same as CITATION.cff) ----------
const BIBTEX = `@software{jdong_engineer_paper_radar_2026,
  author    = {jdong-p},
  title     = {{Engineer Paper Radar: Automated Literature Intelligence, Verification Filtering, and Federated Curation}},
  year      = {2026},
  version   = {3.8.4},
  url       = {https://github.com/jdong-p/engineer-paper-radar},
  license   = {MIT},
  note      = {Contributors: Daidingxx}
}`;
function citeModal() {
  modal('📖 Cite Paper Radar', h('div', {}, h('p', {class: 'small'}, 'If the radar helped your research, a citation (or a ⭐) is the best thanks. GitHub also offers “Cite this repository” from CITATION.cff.'),
    h('pre', {class: 'bib'}, BIBTEX)),
    [h('button', {class: 'btn primary', onclick: () => { navigator.clipboard && navigator.clipboard.writeText(BIBTEX).then(() => toast('BibTeX copied'), () => toast('Copy failed: select the text')); }}, '📋 Copy BibTeX'),
     h('button', {class: 'btn', onclick: () => { $('#modal').hidden = true; }}, 'Close')]);
}

function renderAll() { renderStatus(); renderProfile(); renderPreset(); renderVenues(); renderRepo(); renderSchedule(); renderPlan(); renderThemes(); renderPeople(); renderTopic(); renderSearch(); renderAdvanced(); renderDeploy(); renderSteps(); lockRun(); }
window.addEventListener('beforeunload', e => { if (isDirty()) { e.preventDefault(); e.returnValue = ''; } });

// ---------- v3.2.0: update banners + ⏰ Friday schedule ----------
let UPD = null, UPD_BUSY = false;
async function checkUpdates(force) {
  if (!API || UPD_BUSY) return; UPD_BUSY = true;
  if (force) toast('🔍 Asking GitHub…', 2500);
  let r; try { r = await call('GET', '/api/check_updates' + (force ? '?force=1' : '')); } catch (e) { r = null; } finally { UPD_BUSY = false; }
  if (!r || !r.ok) { if (force) toast('Could not check for updates' + (r && r.error ? ': ' + r.error : '')); return; }
  UPD = r; renderUpdates();
  if (force) { const n = updCount(); toast(n ? `${n} update${n === 1 ? '' : 's'} available` : '✅ Everything is up to date' + (r.code.state === 'offline' ? ' (GitHub not reachable)' : ''), 4000); }
}
function updCount() { return UPD ? (UPD.code.state === 'behind' || UPD.code.state === 'zip' ? 1 : 0) + UPD.repos.filter(x => x.state === 'behind').length + (UPD.pr_watch || []).length : 0; }
const PR_WORD = {needs_review: 'needs your review', already_fixed: 'already fixed in main: close it', audit_failed: 'failed PR audit', merge_failed: 'auto-merge failed'};
function renderUpdates() {
  const el = $('#updbanner'); if (!el) return;
  if (!UPD) return fill(el);
  const c = UPD.code, behind = UPD.repos.filter(x => x.state === 'behind'), out = [];
  const when = h('span', {class: 'muted small'}, `checked ${String(UPD.checked || '').replace('T', ' ')}`, UPD.cached ? ' (cached)' : '');
  if (c.state === 'behind')
    out.push(h('div', {class: 'updb'}, h('b', {}, `🚀 New Radar Version Available (${c.behind ? c.behind + ' new commit' + (c.behind === 1 ? '' : 's') : 'new commits'} on GitHub)`),
      runBtn('self_update', null, true), when));
  else if (c.state === 'zip')
    out.push(h('div', {class: 'updb'}, h('b', {}, '📦 This copy came from a ZIP and cannot see new versions'),
      runBtn('self_update', null, true, '⬆️ Update Radar Now (turn it into a git clone)'),
      h('span', {class: 'muted small'}, 'config.json, your paper store and output/ are kept as they are')));
  const ch = UPD.claude_health;
  if (ch && ch.alert)  // v3.5.1/v3.5.2: CLI missing, sign-in expired or a failed call → 0-token drafts meanwhile
    out.push(h('div', {class: 'updb repo'}, h('b', {}, '🟡 ' + (ch.detail || 'Claude AI needs attention').replace(/^⚠️ /, '')),
      h('span', {}, ch.kind === 'cli_missing' ? 'Hybrid / Full need the claude CLI on the radar computer\'s PATH (reinstall: npm install -g @anthropic-ai/claude-code, then restart the radar server)'
        : 'new papers get 🧮 0-token drafts until Claude works again; they are upgraded automatically'),
      ch.kind === 'cli_missing' ? null : runBtn('check_claude', null, true, '🔄 Re-test Sign-In & Upgrade Drafts'),
      h('a', {class: 'btn', href: '#c-advanced', onclick: e => { e.preventDefault(); openTo('#c-advanced'); }}, '🔑 How to fix (Step 5)')));
  if ((UPD.pr_watch || []).length)  // v3.2.2: pr_watcher.py's state (Minisforum radar only)
    out.push(h('div', {class: 'updb repo'}, h('b', {}, '🔀 Pull requests waiting for you'),
      UPD.pr_watch.map(p => h('a', {class: 'btn pill', href: p.url, target: '_blank', rel: 'noopener'}, `PR #${p.number} · ${PR_WORD[p.status] || p.status}`)),
      h('span', {class: 'muted small'}, UPD.pr_watch.map(p => `#${p.number} ${p.title} (${p.author})`).join(' · '))));
  if (behind.length)
    out.push(h('div', {class: 'updb repo'}, h('b', {}, `🔔 Shared Repo Update Available (${behind.map(x => x.label).join(', ')} ${behind.length === 1 ? 'has' : 'have'} new commits)`),
      runBtn('pull_data_repo', null, true, '📥 Pull Updates Now'), when));
  fill(el, out);
  lockRun();
}
function renderSchedule() {
  const el = $('#c-schedule'); if (!el) return;
  const sc = S.schedule = S.schedule || {auto_update_local: true, update_time: '07:00', auto_upload_repo: true, upload_time: '12:00'};
  const tasks = (ST.schedule && ST.schedule.tasks) || [], tn = slot => (tasks.find(t => t.slot === slot) || {});
  const warn = h('p', {class: 'warn small', id: 'schedwarn'});
  const chk = () => { warn.textContent = sc.auto_update_local && sc.auto_upload_repo && sc.upload_time <= sc.update_time
    ? `⚠️ The upload (${sc.upload_time}) should come after the local update (${sc.update_time}), or it carries last week’s marks.` : ''; };
  const slot = (key, tkey, title, desc, task) => {
    const box = h('input', {type: 'checkbox', checked: !!sc[key], onchange: e => { sc[key] = e.target.checked; chk(); changed(); }});
    const tm = h('input', {class: 'in', type: 'time', value: sc[tkey], step: 60, 'aria-label': title + ' time',
      oninput: e => { if (e.target.value) { sc[tkey] = e.target.value; chk(); changed(); } }});
    return h('div', {class: 'slot'}, h('label', {}, box, ' ', h('b', {}, title)), tm,
      h('div', {class: 'small muted'}, desc, task.name ? h('span', {}, ' · task ', h('code', {}, task.name), task.daily ? ' (every day; Fridays as below)' : '') : null));
  };
  fill(el, h('h2', {}, '⏰ Friday Schedule ', h('span', {class: 'daybadge'}, '📅 Every Friday')),
    howBox('Two slots, so the upload carries the marks you make on Friday morning. Slot 1 pulls the latest shared corpus and peer overlays (if a shared repo or read repos are set up), then builds the Friday report locally: nothing is pushed then. Slot 2 runs --sync (imports offline “Save Marks” files) and then --sync-data-repo: the clean corpus' + (S.data_repo.share_tags !== false ? ' and your tags (peers/<peer_id>.json)' : '') + ' go to your private shared repo. “Save & Apply” registers the tasks with the OS (Windows Task Scheduler: runs when available, also on battery; macOS / Linux: crontab). Unticked slots are disabled.'),
    slot('auto_update_local', 'update_time', 'Slot 1 · Local update & pull shared repo', 'pull shared repos, then the Friday briefing (briefing.py --friday); no upload', tn('update')),
    slot('auto_upload_repo', 'upload_time', 'Slot 2 · Upload to private shared repo', 'briefing.py --sync, then --sync-data-repo (clean corpus' + (S.data_repo.share_tags !== false ? ' + Friday marks' : '') + ')', tn('upload')),
    warn,
    h('div', {class: 'runbar'}, runBtn('apply_schedule', null, true),
      h('span', {class: 'muted small'}, (ST.schedule && ST.schedule.os === 'cron') ? 'writes your crontab (lines marked # paper-radar:)' : 'registers / updates Windows scheduled tasks for your user')));
  chk();
}

// ---------- saving ----------
function setPath(o, path, v) { for (const k of path.slice(0, -1)) { if (typeof o[k] !== 'object' || o[k] === null) o[k] = {}; o = o[k]; } o[path[path.length - 1]] = v; }
async function save() {
  const u = collect();
  if (STARTER && u.pillars.some(x => !x)) return alert('Every pillar needs a name.');
  if (API) {
    let r; try { r = await call('POST', '/api/config', {config: u}); } catch (e) { alert('The radar server did not answer: ' + e); return false; }
    if (!r.ok) { alert('Not saved: ' + r.error); return false; }
    ST = r.status; S = r.editable; buildKW(); renderAll(); baseline = snapshot(); changed();
    toast(r.changed.length ? 'Saved config.json: ' + r.changed.join(', ') : 'No changes to save');
    if (r.clone_needed) { toast('📦 Cloning your shared repo next to the radar folder…', 5000); run('clone_data_repo'); }
    return true;
  }
  const raw = clone(D.raw);
  for (const [k, v] of Object.entries(u)) {
    if (k === 'data_repo' || k === 'arxiv' || k === 'schedule' || k === 'topic') for (const [kk, vv] of Object.entries(v || {})) setPath(raw, [k, kk], vv);
    else if (k === 'ai4ic') for (const [kk, vv] of Object.entries(v || {})) setPath(raw, kk === 'categories' ? ['ai4ic', 'arxiv', 'categories'] : ['ai4ic', kk], vv);
    else setPath(raw, D.paths[k], k === 'positive_keywords' ? Object.fromEntries(v) : v);
  }
  for (const [path, v] of PRESET_PENDING || []) if (path.join('.') !== 'domain_preset') setPath(raw, path, v);
  const text = JSON.stringify(raw, null, 4) + '\n';
  if (window.showSaveFilePicker) {
    try {
      const fh = await showSaveFilePicker({suggestedName: 'config.json', types: [{description: 'JSON', accept: {'application/json': ['.json']}}]});
      const w = await fh.createWritable(); await w.write(text); await w.close();
      baseline = snapshot(); changed();
      return toast(`Saved. It must be the config.json in ${D.here}`, 6000);
    } catch (e) { if (e.name === 'AbortError') return; }
  }
  const a = h('a', {href: URL.createObjectURL(new Blob([text], {type: 'application/json'})), download: 'config.json'});
  document.body.append(a); a.click(); a.remove();
  baseline = snapshot(); changed(); PRESET_PENDING = null;
  toast(`Downloaded config.json: move it into ${D.here} (replace the old one), then run the radar.`, 8000);
}

// ---------- connect: the page's own server (--gui / sync server), else the radar's sync hosts ----------
async function tryBase(base) {
  try {
    const hd = {}; if (base === location.origin) hd['X-Radar-GUI'] = '1';
    if (D.sync && D.sync.token) hd['X-Radar-Token'] = D.sync.token;
    // v3.3.1: this computer answers at once; a LAN / Tailscale host gets more time (a sleepy Wi-Fi or a relayed tailnet)
    const local = base === location.origin || /\/\/(127\.0\.0\.1|localhost)(:|$)/.test(base);
    const r = await fetch(base + '/api/config', {headers: hd, credentials: 'same-origin', cache: 'no-store', signal: AbortSignal.timeout(local ? 3000 : 6000)});
    if (!r.ok) return null; const j = await r.json(); return j.ok ? j : null;
  } catch (e) { return null; }
}
async function reconnect() {
  const m = $('#mode'); m.textContent = '⏳ Connecting…'; m.onclick = null;
  await connect(true);
  if (!API) toast('Still not reachable: is the radar server running on that computer (and the same network / Tailscale)?', 6000);
}
async function connect(again) {
  const bases = [];
  if (/^https?:$/.test(location.protocol)) bases.push(location.origin);
  for (const host of (D.sync && D.sync.hosts) || []) bases.push(`http://${host}:${D.sync.port}`);
  const uniq = [...new Set(bases)], got = await Promise.all(uniq.map(tryBase));  // v3.3.1: all at once
  for (const [i, b] of uniq.entries()) {
    const j = got[i];
    if (j) {
      API = b; ST = j.status; S = j.editable; buildKW(); renderAll(); AUTO = false; baseline = snapshot(); changed();
      const m = $('#mode'); m.textContent = '🟢 Live'; m.title = 'Connected to ' + b + ': buttons run on the radar computer';
      if (j.job && j.job.running) { JOB = {id: j.job.id, next: 0, running: true}; showConsole(`⏳ ${j.job.label}…`, []); poll(); }
      else if (j.active) streamActive(j.active);
      setTimeout(() => checkUpdates(false), 300);  // after the page is drawn: never holds the load
      return;
    }
  }
  AUTO = false;
  const m = $('#mode'); m.textContent = '⚪ Static · 🔄 Reconnect';
  m.title = (location.protocol === 'file:' ? 'Opened as a file' : 'The radar server did not answer') +
    ': edits are saved as a downloaded config.json and the run buttons (↺ Restore, 🗑, 🏺 …) show their terminal command. Click to try the server again.';
  m.onclick = () => reconnect();
  if (again) renderAll();
  if (location.protocol === 'file:' && STARTER) {
    try {
      const r = await fetch(`http://127.0.0.1:${D.gui_port}/ping`, {signal: AbortSignal.timeout(1200)});
      if (r.ok) { m.textContent = '🟡 GUI running'; m.title = 'The Control Center server is running: open it from its window, or this link'; m.onclick = () => { location.href = `http://127.0.0.1:${D.gui_port}/STARTUP.html`; }; }
    } catch (e) {}
  }
}
buildKW(); renderAll(); baseline = snapshot(); changed(); connect();
if (/^#(c-[a-z0-9]+|s[1-6])$/.test(location.hash)) setTimeout(() => openTo(location.hash), 50);  // #c-topic → Step 4, #c-advanced → Step 5, #c-ai4ic → Step 6
// v3.0.7: the dashboard's ＋ Add Pillar / ＋ New Topic Dive pills land in the guided flows
if (location.hash === '#add-theme') setTimeout(() => { openTo('#c-plan'); addPillarWizard(); }, 300);
if (location.hash === '#topic-dive') setTimeout(() => openTo('#c-topic', '#topicq'), 300);
if (location.hash === '#ai4ic') setTimeout(() => openTo('#ai4ic'), 300);  // v3.6.0: DASHBOARD → ⚙️ Tune AI4IC Focus
"""


# ---------- the --gui server (127.0.0.1 only, a key per launch) ----------

PAGE_TYPES = {".html": "text/html; charset=utf-8", ".bib": "text/plain; charset=utf-8", ".md": "text/plain; charset=utf-8"}


def page_file(cfg, path, default=PAGE):
    """URL path → a .html/.bib/.md file in the output folder or its Weekly_Briefings / Topic_Dives / Peers folders."""
    root = Path(cfg["paths"]["onedrive_root"]).resolve()
    allowed = {root, Path(cfg["paths"]["weekly_dir"]).resolve(), Path(cfg["paths"]["topic_dir"]).resolve(),
               (root / "Peers").resolve()}
    rel = urllib.parse.unquote(path).lstrip("/") or default
    if "\\" in rel or ":" in rel or "\0" in rel:
        return None
    try:
        f = (root / rel).resolve()
    except (OSError, ValueError):
        return None
    if f.parent not in allowed or f.suffix.lower() not in PAGE_TYPES or not f.is_file():
        return None
    return f


class GuiHandler(BaseHTTPRequestHandler):
    server_version = "RadarGUI"

    def _send(self, code, body, ctype, headers=()):
        body = body if isinstance(body, bytes) else body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        for k, v in headers:
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def _json(self, code, obj):
        self._send(code, json.dumps(obj, ensure_ascii=False), "application/json; charset=utf-8")

    def _host_ok(self):
        port = self.server.server_address[1]
        return self.headers.get("Host", "") in {f"{a}:{port}" for a in getattr(self.server, "allowed", ("127.0.0.1", "localhost"))}

    def _cookie_ok(self):
        c = http.cookies.SimpleCookie(self.headers.get("Cookie", ""))
        return "radar_gui" in c and secrets.compare_digest(c["radar_gui"].value, self.server.key)

    def _api_ok(self):
        return self._cookie_ok() and self.headers.get("X-Radar-GUI") == "1"

    def do_GET(self):
        if not self._host_ok():
            return self._send(403, "Forbidden", "text/plain; charset=utf-8")
        u = urllib.parse.urlsplit(self.path)
        if u.path == "/ping":  # lets a page opened as a file see that the GUI is running; no data
            return self._send(200, '{"ok": true, "gui": true}', "application/json",
                              [("Access-Control-Allow-Origin", "*"), ("Access-Control-Allow-Private-Network", "true")])
        q = urllib.parse.parse_qs(u.query)
        if q.get("k"):
            if not secrets.compare_digest(q["k"][0], self.server.key):
                return self._send(401, "Wrong key: use the link printed in the Control Center window.", "text/plain; charset=utf-8")
            self.send_response(303)
            self.send_header("Set-Cookie", f"radar_gui={self.server.key}; Path=/; HttpOnly; SameSite=Strict")
            self.send_header("Location", "/" + (u.path.lstrip("/") or PAGE))
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        if not self._cookie_ok():
            return self._send(401, f"{NAME} Control Center: open the link printed in its window (it holds this "
                                   "launch's key), or start it again with Start_Radar_GUI / python briefing.py --gui.",
                              "text/plain; charset=utf-8")
        if u.path.startswith("/api/"):
            if not self._api_ok():
                return self._json(403, {"ok": False, "error": "missing X-Radar-GUI header"})
            code, obj = api_get(u.path, q, self.server.jobs)
            return self._json(code, obj)
        cfg = load_cfg()
        if u.path in ("", "/", "/" + PAGE):
            try:
                write_startup(cfg, log=lambda m: None)
            except Exception:
                pass
        f = page_file(cfg, u.path)
        if not f:
            return self._send(404, "Not found.", "text/plain; charset=utf-8")
        self._send(200, f.read_bytes(), PAGE_TYPES[f.suffix.lower()])

    def do_POST(self):
        if not self._host_ok():
            return self._send(403, "Forbidden", "text/plain; charset=utf-8")
        path = urllib.parse.urlsplit(self.path).path
        if not self._api_ok():
            return self._json(403, {"ok": False, "error": "not authorized"})
        if not (self.headers.get("Content-Type") or "").startswith("application/json"):
            return self._json(415, {"ok": False, "error": "expected application/json"})
        try:
            n = int(self.headers.get("Content-Length") or 0)
            if n > 2_000_000:
                return self._json(413, {"ok": False, "error": "too large"})
            req = json.loads(self.rfile.read(n) or b"{}")
        except ValueError:
            return self._json(400, {"ok": False, "error": "invalid JSON"})
        code, obj = api_post(path, req, self.server.jobs)
        self._json(code, obj)

    def log_message(self, *args):
        pass


def serve_gui(cfg, port=None, open_browser=True):
    """python briefing.py --gui [PORT]: the Control Center on http://127.0.0.1 until Ctrl+C. In the 🌐 mesh_lan
    deployment it also listens on the private-LAN / Tailscale IPs listed in sync_server.hosts (only such
    addresses, never 0.0.0.0), each behind the same per-launch key. The key links also go to
    _system/gui_link.txt (for a server started at logon without a console). Returns 0."""
    write_startup(cfg, log=lambda m: None)
    srv = None
    for p in ([port] if port else [GUI_PORT, 0]):
        try:
            srv = ThreadingHTTPServer(("127.0.0.1", p), GuiHandler)
            break
        except OSError:
            continue
    if srv is None:
        raise SystemExit(f"[ERROR] port {port} on 127.0.0.1 is in use: choose another one (--gui PORT)")
    srv.key, srv.jobs, srv.allowed = secrets.token_urlsafe(24), Jobs(), ("127.0.0.1", "localhost")
    servers = [srv]
    if deployment(cfg) == "mesh_lan":
        for h in (cfg.get("sync_server") or {}).get("hosts") or []:
            if not _lan_ip(h):
                continue
            try:
                extra = ThreadingHTTPServer((h, srv.server_address[1]), GuiHandler)
            except OSError as e:
                print(f"[WARN] --gui: can't listen on {h}: {e}", file=sys.stderr)
                continue
            extra.key, extra.jobs, extra.allowed = srv.key, srv.jobs, (h,)
            threading.Thread(target=extra.serve_forever, daemon=True).start()
            servers.append(extra)
    links = [f"http://{s.server_address[0]}:{s.server_address[1]}/?k={srv.key}" for s in servers]
    url = links[0]
    try:
        import curation
        (curation.system_dir(cfg) / "gui_link.txt").write_text(
            f"{NAME} Control Center (this launch only; don't share these links):\n" + "\n".join(links) + "\n",
            encoding="utf-8")
    except Exception:
        pass
    if sys.stdout is None:  # pythonw at logon: the links are in _system/gui_link.txt
        try:
            srv.serve_forever()
        finally:
            for s in servers:
                s.server_close()
        return 0
    print(f"{NAME} — Setup & Control Center\n"
          + "".join(f"  {u}\n" for u in links)
          + ("Opening it in your browser. " if open_browser else "Open this link in your browser. ")
          + "Keep this window open while you use the page; Ctrl+C (or closing it) stops it.\n"
          + ("The links work until this window is closed. The LAN / Tailscale ones hold this launch's key: "
             "don't share them." if len(links) > 1 else
             "The link works only on this computer, and only until this window is closed."), flush=True)
    if open_browser:
        webbrowser.open(url)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("Stopped.")
    finally:
        for s in servers:
            s.server_close()
    return 0
