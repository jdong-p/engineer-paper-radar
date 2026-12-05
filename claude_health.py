"""v3.5.1: Claude sign-in health for the web-only 🟡 SYNC alert (DASHBOARD.html pill, STARTUP.html banner, weekly note).

Every `claude -p` call records one of these states in store.meta('claude_health'):
  ok            the call worked (clears an earlier alert)
  auth_expired  the CLI said the sign-in / OAuth token expired or is missing (🟡 alert, 0-token draft fallback)
  quota_limit   a temporary usage cap: not an expired login, no alert
  error         anything else (timeout, network): an earlier auth_expired stays as it was

Zero secret exposure: only the state, timestamps, the matched keyword from the fixed lists below, and one boolean,
bool(CLAUDE_CODE_OAUTH_TOKEN), are kept. The CLI's stderr is never stored, and no token or credential file is read.
"""
from __future__ import annotations

import os
import re
import shutil
from datetime import datetime

AUTH_WORDS = ("failed to authenticate", "not logged in", "setup-token", "invalid_grant", "oauth", "expired",
              "time limit", "401", "invalid api key", "please run /login", "authentication_error")
QUOTA_WORDS = ("usage limit", "rate limit", "rate_limit", "429", "quota", "5-hour", "limit reached", "weekly limit",
               "limit will reset", "resets at")
_SECRET_RX = re.compile(r"(sk-ant-[A-Za-z0-9_\-]{4})[A-Za-z0-9_\-]+")


def has_claude(cfg):
    """True if the claude CLI (config.json claude.command) is on this process's PATH."""
    return shutil.which((cfg.get("claude") or {}).get("command") or "claude") is not None


def has_oauth_token():
    """True if CLAUDE_CODE_OAUTH_TOKEN is set in this process: the value itself is never read further."""
    return bool(os.environ.get("CLAUDE_CODE_OAUTH_TOKEN", "").strip())


def _has(text, word):
    if word.isdigit():  # 401 / 429 as a whole number only
        return re.search(r"(?<![0-9])" + word + r"(?![0-9])", text) is not None
    return word in text


def classify(text):
    """(state, keyword) for a failed call's message. A quota message wins unless it also names the login."""
    t = (text or "").lower()
    quota = next((w for w in QUOTA_WORDS if _has(t, w)), None)
    auth = next((w for w in AUTH_WORDS if _has(t, w)), None)
    login = any(w in t for w in ("login", "log in", "authenticat", "oauth", "invalid_grant", "setup-token", "api key"))
    if quota and not login:
        return "quota_limit", quota
    if auth:
        return "auth_expired", auth
    if quota:
        return "quota_limit", quota
    return "error", None


def redact(text):
    """Cut anything that looks like an Anthropic key out of an error message before it is logged."""
    return _SECRET_RX.sub(r"\1…", text or "")


def record(store, state, keyword=None):
    """Write meta['claude_health'] (store may be None: nothing is written) and return it."""
    now = datetime.now().isoformat(timespec="seconds")
    prev = (store.meta("claude_health") if store is not None else None) or {}
    if state == "error" and prev.get("state") == "auth_expired":
        state, keyword = "auth_expired", prev.get("matched")  # a timeout says nothing new about the sign-in
    h = {"state": state, "last_check": now, "last_ok": prev.get("last_ok"), "has_oauth_token": has_oauth_token()}
    if state == "ok":
        h.update(last_ok=now, since=None, matched=None)
    else:
        h.update(since=prev.get("since") if prev.get("state") == state and prev.get("since") else now, matched=keyword)
    if store is not None:
        store.meta("claude_health", h)
    return h


FALLBACK_SQL = ("SELECT COUNT(*) FROM papers WHERE digest_src='draft-fallback' OR "
                "(digest_src='draft-queued' AND grp='ieee')")


def view(health, mode, n_fallback, has_cli=True):
    """The page-facing summary (DASHBOARD PAGE / /api/check_updates / STARTUP status). v3.5.2: when claude.mode is not
    'draft' the 🟡 alert also fires for a missing CLI and a failed call; kind / label / detail say which (cli_missing
    beats auth_expired beats error); quota_limit stays quiet."""
    h = health or {}
    st = h.get("state") or "unknown"
    n = int(n_fallback or 0)
    since = str(h.get("since") or "").replace("T", " ")[:16] or "the last run"
    queued = f" · {n} fallback draft{'' if n == 1 else 's'} queued"
    kind = label = detail = None
    if mode != "draft":
        if not has_cli:
            kind, label, detail = ("cli_missing", "AI CLI missing",
                                   "⚠️ Claude CLI not found on PATH — running 0-token drafts" + queued)
        elif st == "auth_expired":
            kind, label, detail = ("auth_expired", "AI login expired",
                                   f"⚠️ Claude sign-in expired since {since}" + queued)
        elif st == "error":
            kind, label, detail = ("error", "AI call failed",
                                   f"⚠️ Last claude -p call failed ({since}) — running 0-token drafts" + queued)
    return {"state": st, "since": h.get("since"), "last_check": h.get("last_check"), "last_ok": h.get("last_ok"),
            "n_fallback": n, "mode": mode, "has_oauth_token": has_oauth_token(), "has_claude": bool(has_cli),
            "alert": kind is not None, "kind": kind, "label": label, "detail": detail}
