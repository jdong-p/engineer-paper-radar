"""Citation relations for a week's papers (0 tokens: Crossref + OpenAlex data already in the store).

- cites:      paper A's reference list contains paper B (same week)
- coupling:   A and B share >= SHARED_MIN references (likely competing approaches)
- corpus:     A cites a paper already in the local corpus (backfilled or earlier weeks)
- key prior:  A's most-cited references (OpenAlex), cached per paper in `keyrefs`
"""

from __future__ import annotations

import json
import re
import urllib.parse
from datetime import date
from difflib import SequenceMatcher

from env_guard import ensure_minisforum_env

ensure_minisforum_env()
import fetcher

SHARED_MIN = 3


def _keys(p):
    return {f"doi:{p['doi']}"} | ({f"oa:{p['oa_id']}"} if p.get("oa_id") else set())


def fill_keyrefs(papers, cfg, store, log=print):
    """Most-cited references per paper via OpenAlex; also adds their DOIs to `refs` for corpus matching."""
    for p in papers:
        if p.get("keyrefs") is not None:
            continue
        ids = [r[3:] for r in p.get("refs") or [] if r.startswith("oa:")]
        if not ids:
            continue  # references not indexed yet (typical for Early Access); retried next run
        try:
            works = fetcher.openalex_works(ids, cfg)
        except Exception as e:
            log(f"  [keyrefs] {p['doi']}: {e}")
            continue
        works.sort(key=lambda w: -(w.get("cited_by_count") or 0))
        top = []
        for w in works[:3]:
            first = ((w.get("authorships") or [{}])[0].get("author") or {}).get("display_name", "")
            src = ((w.get("primary_location") or {}).get("source") or {}).get("display_name", "")
            top.append({"title": w.get("display_name"), "year": w.get("publication_year"), "first_author": first,
                        "venue": src, "cited_by": w.get("cited_by_count"),
                        "doi": (w.get("doi") or "").replace("https://doi.org/", "")})
        refs = set(p.get("refs") or []) | {f"doi:{w['doi'].replace('https://doi.org/', '').lower()}" for w in works if w.get("doi")}
        store.update(p["doi"], {"keyrefs": top, "refs": sorted(refs)})
        p["keyrefs"], p["refs"] = top, sorted(refs)


def week_relations(papers, store):
    """Returns (edges, per-paper notes). Edges: (i, j, kind, label) with 1-based paper numbers."""
    edges, notes = [], {p["doi"]: [] for p in papers}
    num = {p["doi"]: i for i, p in enumerate(papers, 1)}
    for a in papers:
        ra = set(a.get("refs") or [])
        for b in papers:
            if a is b:
                continue
            if ra & _keys(b):
                edges.append((num[a["doi"]], num[b["doi"]], "cites", "cites"))
                notes[a["doi"]].append(f"cites #{num[b['doi']]}")
            if num[a["doi"]] < num[b["doi"]]:
                shared = len(ra & set(b.get("refs") or []))
                if shared >= SHARED_MIN:
                    edges.append((num[a["doi"]], num[b["doi"]], "shared", f"{shared} shared refs"))
                    notes[a["doi"]].append(f"shares {shared} references with #{num[b['doi']]}")
                    notes[b["doi"]].append(f"shares {shared} references with #{num[a['doi']]}")
    # corpus links: refs that point at papers already in the store
    for a in papers:
        dois = [r[4:] for r in a.get("refs") or [] if r.startswith("doi:") and r[4:] not in num]
        hits = []
        for i in range(0, len(dois), 400):
            chunk = dois[i:i + 400]
            hits += store.where(f"doi IN ({','.join('?' * len(chunk))})", chunk)
        for h in hits[:4]:
            notes[a["doi"]].append(f"builds on *{h['title']}* ({h['venue']}, {str(h['published'])[:4]}) — in your corpus")
    return edges, notes


# ---------- Conference ↔ journal lineage ----------

MONTHS = {m: i for i, m in enumerate("jan feb mar apr may jun jul aug sep oct nov dec".split(), 1)}
METRIC = re.compile(r"(\d+(?:\.\d+)?)\s?-?\s?(nW|pW|µW|μW|uW|mW|nm|dB|ppm|°C|fJ|pJ|aF|fF|pF|bit|MHz|kHz|GHz|GS/s|MS/s|kS/s|"
                    r"mV|µV|μV|uV|nV|µA|μA|nA|pA|mm2|mm²|%)")
STOP = set("a an the of for with and in on to by via using based low high ultra circuit circuits cmos achieving "
           "featuring technique techniques".split())


def _ym(s):
    """Months since year 0 from '2026-10-21', 'Oct. 2026', '14-18 June 2026', '2026' (mid-year guess).
    The month is 0-based (Jan = 0), so `ym // 12` is the year and `ym % 12 + 1` the month: with a 1-based
    month every December paper came out as the following year (fixed 2026-10-27)."""
    s = str(s or "")
    y = re.search(r"(19|20)\d\d", s)
    if not y:
        return None
    m = re.search(r"(19|20)\d\d-(\d\d)", s)
    if m:
        return int(y[0]) * 12 + int(m[2]) - 1
    mn = next((v for k, v in MONTHS.items() if re.search(rf"\b{k}", s, re.I)), 6)
    return int(y[0]) * 12 + mn - 1


def _surnames(authors):
    return [fetcher._name_key(a)[1] for a in authors or [] if a]


def _metric_tokens(text):
    return {f"{float(n):g}{u.replace('μ', 'µ').replace('u', 'µ') if u in ('uW', 'uV') else u}"
            for n, u in METRIC.findall(text or "")}


def _words(t):
    return {w for w in fetcher._norm(t) if w not in STOP and len(w) > 2}


def lineage_signal(J, C, cfg):
    """'A' (cites it + shared authors), 'B' (author group + topic/metric fingerprint) or None, with a reason."""
    lc = cfg["lineage"]
    sj, sc = _surnames(J.get("authors")), _surnames(C.get("authors"))
    if not sj or not sc:
        return None, ""
    shared = set(sj) & set(sc)
    same_first, same_last = sj[0] == sc[0], sj[-1] == sc[-1]
    tj, tc = _ym(J.get("published")), _ym(C.get("published"))
    dt = tj - tc if tj and tc else None
    if dt is not None and not lc["min_months"] <= dt <= lc["max_months"]:
        return None, ""
    when = f"{dt} months earlier" if dt is not None else "date unknown"
    if _keys(C) & set(J.get("refs") or []) and (len(shared) >= 2 or same_first or same_last):
        return "A", f"journal cites it; {len(shared)} shared authors; {when}"
    if not (same_first or (len(shared) >= 2 and same_last)):
        return None, ""
    wj, wc = _words(J["title"]), _words(C["title"])
    jac = len(wj & wc) / max(1, len(wj | wc))
    sim = SequenceMatcher(None, " ".join(sorted(wj)), " ".join(sorted(wc))).ratio()
    mj = _metric_tokens(f"{J['title']} {J.get('abstract') or ''}")
    mc = _metric_tokens(f"{C['title']} {C.get('abstract') or ''}")
    common = mj & mc
    distinctive = {t for t in common if not t.endswith("nm")}
    if jac >= 0.35 or sim >= 0.6:
        return "B", f"same author group; similar title ({jac:.2f}); {when}"
    if len(common) >= 2 and distinctive:
        return "B", f"same author group; same numbers {', '.join(sorted(common)[:4])}; {when}"
    # renamed journal title (v2.9): same first author and a 2nd shared author (often the PI as last author),
    # plus shared circuit-topic words ("NPN", "temperature", "sensor" …)
    tech = (wj & wc) & set(lc.get("tech_words", []))
    if same_first and (same_last or len(shared) >= 2) and len(tech) >= lc.get("min_tech_shared", 2):
        return "B", f"same first + co-author; topic words {', '.join(sorted(tech)[:4])}; {when}"
    return None, ""


def _conf_of(name, cfg):
    return next((k for k, rx in cfg["lineage"]["conferences"].items() if re.search(rx, name or "", re.I)), None)


def _from_oa(w, cfg):
    src = ((w.get("primary_location") or {}).get("source") or {}).get("display_name", "")
    return {"doi": (w.get("doi") or "").replace("https://doi.org/", "").lower(), "oa_id": w["id"].rsplit("/", 1)[-1],
            "title": w.get("display_name") or "", "venue": _conf_of(src, cfg),
            "published": w.get("publication_date") or str(w.get("publication_year") or ""),
            "authors": [(a.get("author") or {}).get("display_name", "") for a in w.get("authorships") or []],
            "abstract": fetcher._oa_abstract(w.get("abstract_inverted_index"))}


class SearchBudgetGone(Exception):
    """OpenAlex's daily budget for search requests (no API key) is used up; plain filters still work."""


OA_FIELDS = "id,doi,display_name,publication_year,publication_date,authorships,primary_location,abstract_inverted_index"


def _oa_query(params, cfg):
    params = {**params, "mailto": cfg["contact_email"], "select": OA_FIELDS}
    try:
        return json.loads(fetcher._get("https://api.openalex.org/works?" + urllib.parse.urlencode(params), cfg))["results"]
    except Exception as e:
        if fetcher._budget_gone(e):
            raise SearchBudgetGone(str(e)) from e
        raise


_AUTHORS = {}  # doi → OpenAlex ids of the first and last author, fetched in batches (v3.0)


def _prefetch_authors(papers, cfg, log=print):
    """One OpenAlex request per OA_BATCH (40) journal papers instead of one per paper (fetcher.openalex_by_doi)."""
    todo = [p["doi"] for p in papers if p["doi"] not in _AUTHORS]
    if not todo:
        return
    try:
        works = fetcher.openalex_by_doi(todo, cfg, "id,doi,authorships", log)
    except Exception as e:  # budget gone: the per-paper path below reports it the usual way
        log(f"  [lineage/authors] {e}")
        return
    for d in todo:
        au = (works.get(d.lower()) or {}).get("authorships") or []
        ids = [((a.get("author") or {}).get("id") or "").rsplit("/", 1)[-1] for a in (au[:1] + au[-1:])]
        _AUTHORS[d] = list(dict.fromkeys(i for i in ids if i))


def _author_ids(J, cfg):
    """OpenAlex author ids of J's first and last author (batched by _prefetch_authors, else one request)."""
    if J["doi"] in _AUTHORS:
        return _AUTHORS[J["doi"]]
    res = _oa_query({"filter": f"doi:{J['doi']}", "per-page": 1}, cfg)
    au = (res[0].get("authorships") or []) if res else []
    ids = [((a.get("author") or {}).get("id") or "").rsplit("/", 1)[-1] for a in (au[:1] + au[-1:])]
    return list(dict.fromkeys(i for i in ids if i))


def _oa_search(J, cfg, log, allow_search=True):
    """OpenAlex: conference papers that could be J's precursor, last N years.
    1) every work of J's first and last author (author-id filter: a plain request, not counted against the
       daily *search* budget, and it finds renamed titles); 2) if allowed, a title-word search by the first
       author's name, then by title words only. Raises SearchBudgetGone when 2) hits the daily budget."""
    y = (_ym(J.get("published")) or 0) // 12 or date.today().year
    years = f"publication_year:{y - cfg['lineage']['openalex_search_years']}-{y}"
    is_conf = lambda w: _conf_of(((w.get("primary_location") or {}).get("source") or {}).get("display_name", ""), cfg)
    out = []
    try:
        for aid in _author_ids(J, cfg):
            out += [w for w in _oa_query({"filter": f"{years},authorships.author.id:{aid}", "per-page": 200}, cfg) if is_conf(w)]
    except SearchBudgetGone:
        raise
    except Exception as e:
        log(f"  [lineage/author] {e}")
    if out or not allow_search:
        return [_from_oa(w, cfg) for w in out]
    words = " ".join(sorted(_words(J["title"]), key=len, reverse=True)[:5])
    author = f"raw_author_name.search:{fetcher._name_key((J.get('authors') or [''])[0])[1]}"
    for flt, n in ((f"{years},{author}", 25), (years, 25)):
        try:
            out += [w for w in _oa_query({"filter": flt, "search": words, "per-page": n}, cfg) if is_conf(w)]
        except SearchBudgetGone:
            raise
        except Exception as e:
            log(f"  [lineage/search] {e}")
            continue
        if out:
            break
    return [_from_oa(w, cfg) for w in out]


def find_precursor(J, cfg, store, log=print, allow_search=True, online=True):
    """Best conference precursor of journal paper J: store → J's references → OpenAlex (author ids, then
    search if allowed); `online=False` uses the store only. Raises SearchBudgetGone when OpenAlex's daily
    budget is used up."""
    confs = cfg["lineage"]["conferences"]
    pools = [[c for c in store.where(f"venue IN ({','.join('?' * len(confs))}) AND doi != ?", (*confs, J["doi"]))]]
    oa_refs = [r[3:] for r in J.get("refs") or [] if r.startswith("oa:")] if online else []
    if oa_refs:
        try:
            pools.append([c for c in (_from_oa(w, cfg) for w in fetcher.openalex_works(oa_refs, cfg)) if c["venue"]])
        except Exception as e:
            if fetcher._budget_gone(e):
                raise SearchBudgetGone(str(e)) from e
            log(f"  [lineage/refs] {e}")
    if online:
        pools.append(lambda: _oa_search(J, cfg, log, allow_search))
    for pool in pools:
        pool = pool() if callable(pool) else pool
        best = None
        for C in pool:
            sig, why = lineage_signal(J, C, cfg)
            if sig and (best is None or sig < best[0]):
                best = (sig, why, C)
        if best:
            sig, why, C = best
            return {"type": "journal_extension_of", "doi": C["doi"], "venue": C["venue"],
                    "year": (_ym(C["published"]) or 0) // 12 or None, "title": C["title"], "signal": f"{sig}: {why}",
                    "abstract": (C.get("abstract") or "")[:2000]}
    return None


def update_lineage(papers, cfg, store, today, log=print, recheck_days=0):
    """Look for precursors of journal papers (until one is found), and mark conference papers that already
    have a journal extension in the store. Re-digest on a new link. A paper is re-checked once its last check
    is more than `recheck_days` old (0 = once a day). When OpenAlex's search budget runs out, the remaining
    papers still use the store, their references and the author-id lookup; a paper that found nothing
    without the search isn't marked checked, so the next run searches it."""
    journals, confs = set(cfg["lineage"]["journals"]), set(cfg["lineage"]["conferences"])
    found, search_ok, online = 0, True, True
    _prefetch_authors([p for p in papers if p["venue"] in journals and not p.get("lineage") and not (
        p.get("lineage_checked") and (today - date.fromisoformat(p["lineage_checked"])).days <= recheck_days)], cfg, log)
    for p in papers:
        last = p.get("lineage_checked")
        if p.get("lineage") or (last and (today - date.fromisoformat(last)).days <= recheck_days):
            continue
        link, searched = None, search_ok and online
        if p["venue"] in journals:
            # OpenAlex budget gone → no more searches; gone for plain requests too → store only (one log line
            # each, not one per paper)
            for _ in range(3):  # full → without search → store only (which can't fail)
                try:
                    link = find_precursor(p, cfg, store, log, allow_search=search_ok, online=online)
                    break
                except SearchBudgetGone:
                    searched = False
                    if search_ok:
                        search_ok = False
                        log("  [lineage] OpenAlex search budget used up: no more searches this run")
                    else:
                        online = False
                        log("  [lineage] OpenAlex budget used up for plain requests too: store only this run")
        elif p["venue"] in confs:
            for J in store.where(f"venue IN ({','.join('?' * len(journals))})", tuple(journals)):
                sig, why = lineage_signal(J, p, cfg)
                if sig:
                    link = {"type": "has_journal_extension", "doi": J["doi"], "venue": J["venue"],
                            "year": (_ym(J["published"]) or 0) // 12 or None, "title": J["title"], "signal": f"{sig}: {why}"}
                    break
        upd = {"lineage_checked": today.isoformat()} if link or searched or p["venue"] not in journals else {}
        if link:
            upd["lineage"] = [link]
            if p.get("digest"):
                upd["digest_ver"] = None  # re-digest with the lineage & delta bullet
            found += 1
            log(f"  lineage: {p['venue']} {p['doi']} ← {link['venue']} {link['year']} ({link['signal']})")
        store.update(p["doi"], upd)
        p.update(upd)
    return found


def catalog_lineage(cfg, store, today, log=print):
    """Lineage over every catalog paper (weekly candidates/reported incl. catch-up, 🏛️ anchors / 📌 pinned,
    ✅ selected, ⭐ cited), not only this week's: fills missing OpenAlex ids / reference lists first (plain
    requests), then update_lineage with lineage.recheck_days. Returns #new links."""
    papers = store.where("grp='ieee' AND (status IN ('candidate','reported','pinned') OR pin IS NOT NULL "
                         "OR user_mark='selected' OR cited=1)")
    missing = [p for p in papers if not p.get("oa_id") or not p.get("refs")]
    if missing:
        fetcher.openalex_enrich(missing, cfg, store, log)
        papers = [store.get(p["doi"]) for p in papers]
    return update_lineage(papers, cfg, store, today, log, recheck_days=cfg["lineage"].get("recheck_days", 30))


# ---------- v3.7.0 🤖 AI4IC: OpenAlex enrichment, arXiv preprint ↔ formal venue lineage, citation trail ----------

ARXIV = "10.48550/"
AI4IC_CURATED = ("grp='ai4ic' AND (status IN ('candidate','reported','pinned') OR pin IS NOT NULL "
                 "OR user_mark='selected' OR cited=1)")
ENRICH_RECHECK_DAYS = 7      # an AI4IC row OpenAlex has no references for is asked again after a week
VENUE_RECHECK_DAYS = 30      # a curated preprint without a formal version is searched again after 30 days
PUB_TYPES = ("published_version_of", "has_published_version")


def ai4ic_enrich(cfg, store, today, log=print):
    """OpenAlex id, references (oa:W…), cited-by count and missing abstracts for every 🤖 AI4IC row (board, pins,
    ✅ / ⭐ and the pool; 40 DOIs a request, a row without references at most once per ENRICH_RECHECK_DAYS, meta
    'ai4ic_oa_checked'), then 'key prior work' (keyrefs, + the references' DOIs) for the curated ones. 0 IEEE calls.
    Returns (#rows asked, #keyrefs filled)."""
    seen = store.meta("ai4ic_oa_checked") or {}
    fresh = lambda d: d in seen and (today - date.fromisoformat(seen[d])).days < ENRICH_RECHECK_DAYS
    todo = [p for p in store.where("grp='ai4ic'") if (not p.get("oa_id") or not p.get("refs")) and not fresh(p["doi"])]
    if todo:
        fetcher.openalex_enrich(todo, cfg, store, log)
        seen.update({p["doi"]: today.isoformat() for p in todo})
        store.meta("ai4ic_oa_checked", seen)
    cur = store.where(AI4IC_CURATED)
    before = sum(p.get("keyrefs") is not None for p in cur)
    fill_keyrefs(cur, cfg, store, log)
    return len(todo), sum(p.get("keyrefs") is not None for p in cur) - before


def preprint_signal(P, V):
    """arXiv preprint P ↔ formal venue paper V: 'A' same title + a shared author, 'B' shared first / last author (or
    ≥ 2 shared authors) + a similar title, or the same distinctive numbers with some title overlap; V no more than
    6 months before P (a later preprint of a published paper is ai4ic._not_dup's case)."""
    sp, sv = _surnames(P.get("authors")), _surnames(V.get("authors"))
    if not sp or not sv:
        return None, ""
    shared = set(sp) & set(sv)
    if not shared:
        return None, ""
    tp, tv = _ym(P.get("published")), _ym(V.get("published"))
    dt = tv - tp if tp and tv else None
    if dt is not None and dt < -6:
        return None, ""
    when = f"{dt} months after the preprint" if dt is not None and dt >= 0 else \
        f"{-dt} months before the preprint" if dt is not None else "date unknown"
    kp, kv = re.sub(r"[\W_]+", "", P["title"].lower()), re.sub(r"[\W_]+", "", V["title"].lower())
    if kp == kv:
        return "A", f"same title; {len(shared)} shared author(s); {when}"
    strong = sp[0] == sv[0] or sp[-1] == sv[-1] or len(shared) >= 2
    if not strong:
        return None, ""
    wp, wv = _words(P["title"]), _words(V["title"])
    jac = len(wp & wv) / max(1, len(wp | wv))
    sim = SequenceMatcher(None, kp, kv).ratio()
    if jac >= 0.5 or sim >= 0.75:
        return "B", f"same author group; similar title ({jac:.2f}); {when}"
    common = _metric_tokens(f"{P['title']} {P.get('abstract') or ''}") & _metric_tokens(f"{V['title']} {V.get('abstract') or ''}")
    distinctive = {t for t in common if not t.endswith("nm")}
    if jac >= 0.25 and len(common) >= 2 and distinctive:
        return "B", f"same author group; same numbers {', '.join(sorted(common)[:4])}; {when}"
    return None, ""


def _fts_titles(store, title, exclude):
    """Store rows whose title shares words with `title` (FTS5, OR over its distinctive words), never arXiv rows."""
    words = sorted(_words(title), key=len, reverse=True)[:8]
    if not words:
        return []
    q = "title : (" + " OR ".join(f'"{w}"' for w in words) + ")"
    try:
        rows = store.db.execute("SELECT p.doi FROM papers_fts JOIN papers p ON p.rowid = papers_fts.rowid "
                                "WHERE papers_fts MATCH ? ORDER BY rank LIMIT 40", (q,)).fetchall()
    except Exception:
        return []
    return [store.get(d) for (d,) in rows if d != exclude and not d.startswith(ARXIV)]


def _oa_venue(P, cfg, log):
    """OpenAlex title search for P's formal version (a non-arXiv DOI, from 6 months before P). Raises SearchBudgetGone."""
    import ai4ic
    t = re.sub(r"[^\w\s-]", " ", P["title"]).strip()
    ym = _ym(P.get("published"))
    since = f"{max(ym - 6, 0) // 12}-{max(ym - 6, 0) % 12 + 1:02d}-01" if ym else "2015-01-01"
    out = []
    for w in _oa_query({"filter": f"title.search:{t},from_publication_date:{since}", "per-page": 10}, cfg):
        doi = (w.get("doi") or "").replace("https://doi.org/", "").lower()
        src = ((w.get("primary_location") or {}).get("source") or {}).get("display_name") or ""
        if not doi or doi.startswith(ARXIV) or "arxiv" in src.lower() or not w.get("display_name"):
            continue
        out.append({"doi": doi, "oa_id": w["id"].rsplit("/", 1)[-1], "title": fetcher._clean(w["display_name"]),
                    "venue": ai4ic._venue_of(src, ai4ic.cfg_of(cfg)) or (src[:24].strip() or "venue"), "venue_name": src,
                    "published": w.get("publication_date") or str(w.get("publication_year") or ""),
                    "authors": [(a.get("author") or {}).get("display_name", "") for a in w.get("authorships") or []],
                    "abstract": fetcher._oa_abstract(w.get("abstract_inverted_index")), "source": "openalex"})
    return out


def _link(l, new):
    """`l` (a lineage list) with `new` added once per DOI."""
    return [x for x in l or [] if x["doi"] != new["doi"]] + [new]


def ai4ic_lineage(cfg, store, today, week, log=print, online=True):
    """arXiv preprint → formal venue version (TCAD / DAC / ICCAD / DATE / NeurIPS / ICLR / ICML …) for every curated 🤖
    AI4IC preprint (on the board, reported, 🏛️ / 📌, ✅ or ⭐): the store first (FTS on the title), then one OpenAlex
    title search per preprint (online, at most once per VENUE_RECHECK_DAYS). A match is linked both ways (preprint
    `has_published_version`, venue `published_version_of` with the preprint's abstract as the precursor, so its
    digest gets a '📈 Preprint → Venue Delta' bullet); a venue paper in the AI4IC pool joins the board, never hidden
    behind the old preprint row (v3.8.1: only under the board's own rule, ai4ic.admit: score ≥ min_score, ≥
    min_track_score keyword points and its primary track below max_per_track; else replenish picks it up later). A venue paper on a pillar keeps its own lineage (only the
    preprint is linked). Returns #new links."""
    import ai4ic
    found, search_ok = 0, online
    for P in store.where(AI4IC_CURATED + " AND doi LIKE '10.48550/%'"):
        if any(l["type"] == "has_published_version" for l in P.get("lineage") or []):
            continue
        last = P.get("lineage_checked")
        cands = _fts_titles(store, P["title"], P["doi"])
        found_ = sorted(((sig, V) for sig, V in ((preprint_signal(P, V), V) for V in cands if V) if sig[0]),
                        key=lambda x: x[0][0])  # 'A' (same title) before 'B'
        best = found_[0] if found_ else None
        searched = False
        if not best and search_ok and not (last and (today - date.fromisoformat(last)).days < VENUE_RECHECK_DAYS):
            try:
                for V in _oa_venue(P, cfg, log):
                    sig = preprint_signal(P, V)
                    if sig[0]:
                        best = (sig, V)
                        break
                searched = True
            except SearchBudgetGone:
                search_ok = False
                log("  [ai4ic/lineage] OpenAlex search budget used up: store only this run")
            except Exception as e:
                log(f"  [ai4ic/lineage] {P['doi']}: {e}")
        if not best:
            if searched:
                store.update(P["doi"], {"lineage_checked": today.isoformat()})
            continue
        (sig, why), V = best
        old = store.get(V["doi"])
        if old is None:  # found by OpenAlex: filed as an AI4IC pool paper (gate-free: it is the version of a curated one)
            _, sc, h = ai4ic.score(V, cfg, force=True)
            store.upsert({**V, "grp": "ai4ic", "first_seen": today.isoformat()}, "pool")
            store.update(V["doi"], {"score": sc, "hits": h})
            old = store.get(V["doi"])
        yv = (_ym(old.get("published")) or 0) // 12 or None
        store.update(P["doi"], {"lineage": _link(P.get("lineage"), {
            "type": "has_published_version", "doi": old["doi"], "venue": old.get("venue_name") or old["venue"], "year": yv,
            "title": old["title"], "signal": f"{sig}: {why}"}), "lineage_checked": today.isoformat()})
        if old.get("grp") == "ai4ic":
            upd = {"lineage": _link(old.get("lineage"), {
                "type": "published_version_of", "doi": P["doi"], "venue": "arXiv", "year": (_ym(P.get("published")) or 0) // 12 or None,
                "title": P["title"], "signal": f"{sig}: {why}", "abstract": (P.get("abstract") or "")[:2000],
                "cited": bool(P.get("cited"))})}
            if old.get("digest"):
                upd["digest_ver"] = None  # re-digest with the 📈 Preprint → Venue Delta bullet
                if str(old.get("digest_src") or "").startswith("draft"):
                    upd["digest"] = None  # a 🧮 draft is re-drafted with its 0-token delta line
            store.update(old["doi"], upd)
            if old["status"] == "pool" and ai4ic.admit(store.get(old["doi"]), cfg, store, week):  # v3.8.1: capped
                log(f"  AI4IC board +1 [{ai4ic.TRACK_SHORT.get(ai4ic.track_of(old, cfg), '-')}]: venue version "
                    f"{old['doi']} next to its preprint")
        found += 1
        log(f"  AI4IC lineage: arXiv {P['doi']} → {old.get('venue_name') or old['venue']} {old['doi']} ({sig}: {why})"
            + (" · ⭐ preprint: switch cite.bib to the venue version" if P.get("cited") else ""))
    return found


def ai4ic_links(cfg, store, today, week, log=print, online=True):
    """The v3.7.0 AI4IC relations step (0 IEEE calls): OpenAlex enrichment (online), the core-paper citation trail,
    a re-score so `cites_ai4ic_anchor` counts, and preprint → venue lineage. Returns a summary dict."""
    import ai4ic
    st = {"enriched": (0, 0)}
    if online:
        st["enriched"] = ai4ic_enrich(cfg, store, today, log)
    st["core"] = ai4ic.core_refs(cfg, store, log, online=online)
    st["rescored"] = ai4ic.rescore(cfg, store, log)
    st["links"] = ai4ic_lineage(cfg, store, today, week, log, online=online)
    st["trail"] = sum(1 for p in store.where("grp='ai4ic' AND hits LIKE '%cites_ai4ic_anchor%'"))
    log(f"  AI4IC relations: OpenAlex {st['enriched'][0]} row(s) asked, {st['enriched'][1]} key-prior-work list(s); "
        f"{st['core']} core paper(s); {st['trail']} citing one (+{ai4ic.CITES_CORE_PTS}); {st['links']} new preprint → venue link(s)")
    return st


def cite_upgrades(store):
    """⭐ Cited arXiv preprints that have a formal venue version: [(preprint, link)] (📈 switch cite.bib)."""
    return [(p, l) for p in store.where("cited=1 AND doi LIKE '10.48550/%' AND lineage IS NOT NULL")
            for l in p.get("lineage") or [] if l["type"] == "has_published_version"]


def trail_notes(papers, store):
    """Per-paper relation notes for the 🤖 AI4IC report / dashboard: week_relations with '#n' replaced by the other
    paper's short title, + 'cites your core AI4IC paper …' (citation trail) + key prior work."""
    import ai4ic
    _, notes = week_relations(papers, store)
    short = {i: p["title"][:60] for i, p in enumerate(papers, 1)}
    out = {}
    for p in papers:
        raw = notes.get(p["doi"], [])
        shared = sorted((x for x in raw if x.startswith("shares ")), key=lambda x: -int(x.split()[1]))[:3]  # 3 strongest
        raw = [x for x in raw if not x.startswith("shares ") or x in shared]
        n = [re.sub(r"#(\d+)", lambda m: f"*{short.get(int(m[1]), m[0])}*", x) for x in raw]
        n = [f"cites your core AI4IC paper *{t}*" for t in ai4ic.cites_core(p)] + n
        if p.get("keyrefs"):
            n.append("key prior work: " + "; ".join(f"{k['first_author']} — *{k['title']}* ({k['venue'] or 'n/a'}, "
                                                    f"{k['year']}, cited {k['cited_by']}×)" for k in p["keyrefs"]))
        out[p["doi"]] = n
    return out


def mermaid(papers, edges):
    if not edges:
        return ""
    used = sorted({i for e in edges for i in e[:2]})
    short = lambda t: re.sub(r'["\[\]()]', "", t)[:48]
    lines = ["```mermaid", "graph LR"]
    lines += [f'  P{i}["#{i} {papers[i - 1]["venue"]}: {short(papers[i - 1]["title"])}"]' for i in used]
    for i, j, kind, label in edges:
        lines.append(f"  P{i} -->|cites| P{j}" if kind == "cites" else f"  P{i} -.-|{label}| P{j}")
    return "\n".join(lines + ["```"])
