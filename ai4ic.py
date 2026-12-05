"""🤖 AI4IC board (v3.5.0): AI / LLM methods for analog & mixed-signal IC design automation.

A rolling board like 🌍 Beyond IEEE (status 'pool' → best board_size on the board), grp='ai4ic', next to your pillars.
It is NOT a pillar: pillar scoring (fetcher.score) never sees these papers, so your pillars stay clean.

Sources (0 IEEE API calls, 0 tokens):
  1. arXiv (arxiv_source.py, cs.AR / eess.SP / eess.SY / cs.AI / cs.LG, ≥ 3 s between calls): daily over the last
     lookback_days, and once per pool_refresh_days back pool_days (the pool).
  2. OpenAlex, once per pool_refresh_days: AI4IC searches over pool_days, kept only from the venues in
     config.json ai4ic.venues (TCAD, DAC, ICCAD, DATE, ICLAD, ISEDA, MLCAD, NeurIPS, ICLR, ICML).
  3. The radar's own IEEE papers: a new IEEE paper that misses the pillar gate but passes the AI4IC gate moves to
     the board's pool (fetcher.collect), and one scan of the existing store (scan_store, once per GATE_VER)
     moves the unmarked archive / skipped ones there.
A preprint whose journal DOI is in the store is skipped; an arXiv row whose title matches a stored paper too.

The gate (v3, gate()): an AI method (Key 1) AND an IC-design task (Key 2), with hyphenated compounds
('LLM-based', 'RL-driven', 'GNN-based', 'agent-based'); a chip that RUNS AI (CIM, accelerators) is excluded;
exclude_digital drops RTL / Verilog / logic synthesis / SAT / SRAM / CIM / accelerator work unless an
analog / transistor / SPICE / schematic / custom-layout cue is present.
Rigour (score()): gate strength + SPICE +2, PDK / process node +2, silicon +2, open code / weights +2,
benchmark (Pass@k …) +1. No simulation_only penalty: almost every AI4IC paper is simulation-based by design.
"""

from __future__ import annotations

import json
import re
import time
import urllib.parse
from datetime import date, timedelta

import fetcher

GATE_VER = "ai4ic-gate-v3.1"
SUFFIX = r"(?:-(?:based|driven|powered|assisted|guided|enabled|aided|generated|empowered|in-the-loop))?"
CASE_KEEP = {"SLM", "GNN", "GNNs", "GPT", "RAG", "PEX", "PDK", "EDA", "DRC", "CIM", "PIM", "NPU", "RL", "LLM", "LLMs",
             "RTL", "HLS", "SRAM", "OTA", "LDO", "ADC", "PLL", "VCO", "AMS", "RF", "FPGA", "NoC", "MAC"}

# defaults; config.json "ai4ic" overrides each list
DEFAULTS = {
    "key1_strong": ["LLM", "LLMs", "large language model", "language model", "small language model", "SLM",
                    "foundation model", "GPT", "agentic", "multi-agent", "LLM agent", "AI agent", "reinforcement learning",
                    "RL", "Bayesian optimization", "Bayesian optimisation", "graph neural network", "GNN",
                    "surrogate model", "in-context learning", "retrieval-augmented", "generative AI", "diffusion model",
                    "reinforcement fine-tuning", "vision-language model", "multimodal model"],
    "key1_weak": ["machine learning", "deep learning", "neural network", "surrogate", "fine-tuning", "fine-tuned",
                  "AI-assisted", "AI-enabled", "AI-driven", "learning-based", "model-based", "agent", "transformer"],
    "key2_strong": ["transistor sizing", "device sizing", "circuit sizing", "analog sizing", "sizing optimizer",
                    "netlist", "netlists", "SPICE", "ngspice", "Spectre", "HSPICE", "Virtuoso", "topology synthesis",
                    "topology generation", "analog layout", "layout automation", "analog design automation",
                    "analog circuit design", "analog circuit", "analog circuits", "analog IC", "AMS design",
                    "op-amp design", "operational amplifier design", "circuit generation", "Verilog-A", "PDK", "EDA",
                    "electronic design automation", "design automation"],
    "key2_weak": ["sizing", "schematic", "placement", "routing", "DRC", "PEX", "parasitic extraction",
                  "design space exploration", "inverse design", "circuit topology", "circuit optimization",
                  "analog design", "optimization framework"],
    "scope": ["analog", "mixed-signal", "AMS", "RF", "RFIC", "mmWave", "amplifier", "op-amp", "OTA", "LDO", "ADC",
              "PLL", "VCO", "bandgap", "comparator", "transistor", "CMOS", "MMIC", "power amplifier", "filter",
              "oscillator", "circuit", "circuits", "schematic", "schematics", "netlist", "netlists",
              "integrated circuit", "integrated circuits"],
    "exclude_any": ["compute-in-memory", "computing-in-memory", "computation-in-memory", "in-memory computing",
                    "processing-in-memory", "CIM macro", "CIM", "PIM", "DNN accelerator", "neural network accelerator",
                    "NN accelerator", "AI accelerator", "inference accelerator", "LLM accelerator",
                    "transformer accelerator", "NPU", "TOPS/W", "edge AI", "on-device inference", "keyword spotting",
                    "spiking neural network", "neuromorphic", "systolic array", "processing unit", "inference engine",
                    "energy-efficient inference", "MAC array", "binary neural network", "on-chip training",
                    "on-chip learning", "voice activity detector", "voice activity detection", "DCiM", "CiM",
                    "memristive", "memristor", "synapse", "synapses", "crossbar", "vector-matrix multiplication",
                    "on-chip neural network"],
    "title_exclude": ["FPGA", "NoC", "accelerator", "accelerators", "tutorial", "quantum", "Table of Contents",
                      "survey"],
    "strong_anchor": ["transistor sizing", "device sizing", "circuit sizing", "netlist", "SPICE", "Spectre", "ngspice",
                      "topology synthesis", "analog layout", "layout automation", "design automation", "EDA"],
    "digital": ["RTL", "Verilog", "SystemVerilog", "VHDL", "logic synthesis", "high-level synthesis", "HLS",
                "K-SAT", "SAT solver", "SAT solving", "Boolean satisfiability", "SRAM", "CIM", "compute-in-memory",
                "accelerator", "accelerators", "FPGA", "hardware description language", "HDL", "gate-level",
                "standard cell", "standard-cell", "timing closure", "static timing analysis", "logic optimization"],
    "analog_cues": ["analog", "analogue", "transistor", "transistors", "SPICE", "ngspice", "Spectre", "HSPICE",
                    "schematic", "schematics", "custom layout", "mixed-signal", "Verilog-A", "op-amp", "OTA"],
    # a digital term in the TITLE (an SRAM optimizer, an RTL agent) needs one of these in the title too
    "title_analog_cues": ["analog", "analogue", "mixed-signal", "AMS", "RF", "SPICE", "schematic", "op-amp", "OTA",
                          "amplifier", "LDO", "ADC", "PLL", "custom layout"],
}
RX_SPICE = re.compile(r"(?i)\b(ng)?spice\b|\bspectre\b|\bhspice\b|\bcadence\b")
RX_PDK = re.compile(r"(?i)\bPDKs?\b|\b\d{1,3}\s?-?\s?nm\b|\bsky ?130\b|\bgf ?180\b|\bfreepdk|\btsmc\b|\bbsim|\bfinfet\b")
RX_SILICON = re.compile(r"(?i)\bfabricated\b|\btaped[- ]out\b|\bsilicon[- ](measurement|measured|validat\w*|"
                        r"verif\w*|prototype|proven|results?)\b|\bmeasured (on|from|in) (a |the )?(chip|silicon|prototype)|"
                        r"\b(chip|test-?chip) (prototype|measurement)s?\b|\bmeasurement results\b")
RX_CODE = re.compile(r"(?i)github\.com|huggingface|hugging face|\bopen[- ]sourced?\b|\b(code|dataset|weights|models?|"
                     r"benchmark) (is|are|will be|has been|have been) (publicly |freely |made )?(available|released)|"
                     r"\b(we )?release (the |our |all )?(code|dataset|weights|model)")
RX_BENCH = re.compile(r"(?i)\bpass@\s?(k|\d+)\b|\bbenchmark(s|ed|ing)?\b")
_RX = {}


def cfg_of(cfg):
    return {**DEFAULTS, **(cfg.get("ai4ic") or {})}


def enabled(cfg):
    return bool((cfg.get("ai4ic") or {}).get("enabled"))


def _rx(kw):
    r = _RX.get(kw)
    if r is None:
        body = r"[\s-]".join(re.escape(w) for w in re.split(r"[\s-]+", kw))
        flags = 0 if kw in CASE_KEEP or (kw.isupper() and len(kw) <= 6) else re.I
        r = _RX[kw] = re.compile(rf"(?<![\w-]){body}(?:e?s)?{SUFFIX}(?![\w-])", flags)
    return r


def hits(kws, text):
    return [k for k in kws if _rx(k).search(text)]


# Key-2 terms that only say "this is about IC design" (one concept between them); the weak-AI route needs a
# specific task (sizing, netlist, SPICE, topology, layout …) besides them
GENERIC_TASKS = {"analog circuit", "analog ic", "design automation", "eda", "electronic design automation",
                 "analog design automation", "analog circuit design"}


def _fold(k):
    k = re.sub(r"[\s-]+", " ", k.lower()).strip()
    return k[:-1] if k.endswith("s") and not k.endswith("ss") and len(k) > 3 else k


def concepts(ks):
    """Distinct concepts among hits: plurals folded, the generic IC-design terms counted once."""
    return {"<generic>" if _fold(k) in GENERIC_TASKS else _fold(k) for k in ks}


def _uniq(ks):
    """One hit per concept ('LLM', 'large language model', 'language model' → 'LLM'), the first one kept."""
    seen, out = set(), []
    for k in ks:
        c = _fold(k)
        c = "llm" if c in ("llm", "large language model", "language model", "small language model", "slm") else c
        if c not in seen:
            seen.add(c)
            out.append(k)
    return out


def specific(ks):
    return {c for c in concepts(ks) if c != "<generic>"}


def gate(p, cfg):
    """→ (passed, why, k1_strong, k2_strong). Key 1 (AI method) AND Key 2 (IC-design task), as one of:
    strong + strong; strong AI + ≥ 2 weak tasks + an analog/IC scope word; weak AI + ≥ 2 strong tasks + scope."""
    c = cfg_of(cfg)
    t, a = p.get("title") or "", p.get("abstract") or ""
    txt = f"{t} {a}"
    k1s, k1w = hits(c["key1_strong"], txt), hits(c["key1_weak"], txt)
    k2s, k2w, sc = hits(c["key2_strong"], txt), hits(c["key2_weak"], txt), hits(c["scope"], txt)
    ex_t = hits(c["exclude_any"] + c["title_exclude"], t)
    if ex_t:
        return False, f"exclude in title {ex_t[:3]}", k1s, k2s
    ex_a = hits(c["exclude_any"], a)
    if ex_a and not hits(c["strong_anchor"], txt):
        return False, f"exclude in abstract {ex_a[:3]}, no strong design-automation anchor", k1s, k2s
    if c.get("exclude_digital", True):
        dig = hits(c["digital"], txt)
        if dig and not hits(c["analog_cues"], txt):
            return False, f"digital-only {dig[:3]} (no analog / transistor / SPICE / schematic cue)", k1s, k2s
        dig_t = hits(c["digital"], t)
        if dig_t and not hits(c["title_analog_cues"], t):
            return False, f"digital topic in the title {dig_t[:3]}", k1s, k2s
    if not sc:  # every route needs a circuit / IC word ('SPICE' is also a molecular dataset)
        return False, "no circuit / IC scope word", k1s, k2s
    ok = bool((k1s and k2s) or (k1s and len(concepts(k2w)) >= 2)
              or (k1w and len(concepts(k2s)) >= 2 and specific(k2s)))
    why = f"AI {(k1s or k1w)[:3]} · task {(k2s or k2w)[:3]}" if ok else (
        "no AI method (Key 1)" if not (k1s or k1w) else "no IC-design task (Key 2)" if not (k2s or k2w) else
        f"too weak: AI {(k1s or k1w)[:2]} · task {(k2s or k2w)[:2]}")
    return ok, why, k1s or k1w, k2s or k2w


def score(p, cfg):
    """(passed, score, hits): gate strength + rigour bonuses; no simulation_only penalty (v3.5.0)."""
    ok, _, k1, k2 = gate(p, cfg)
    if not ok:
        return False, 0, []
    c = cfg_of(cfg)
    t, txt = p.get("title") or "", f"{p.get('title') or ''} {p.get('abstract') or ''}"
    s = 3 + 2 * min(len(concepts(hits(c["key1_strong"], txt))), 2) \
        + 2 * min(len(concepts(hits(c["key2_strong"], txt))), 3) + min(len(concepts(hits(c["key2_weak"], txt))), 2)
    h = [f"ai:{x}" for x in _uniq(k1)[:2]] + [f"task:{x}" for x in _uniq(k2)[:3]]
    if hits(c["key2_strong"], t):
        s, h = s + 2, h + ["title:task+2"]
    if hits(c["analog_cues"], txt):
        s, h = s + 1, h + ["analog+1"]
    for rx, label, pts in ((RX_SPICE, "SPICE", 2), (RX_PDK, "PDK/node", 2), (RX_SILICON, "silicon", 2),
                           (RX_CODE, "open code/weights", 2), (RX_BENCH, "benchmark", 1)):
        if rx.search(txt):
            s, h = s + pts, h + [f"rigour:{label}+{pts}"]
    return True, s, h


# ---------- sources ----------

def _venue_of(name, c):
    for v in c.get("venues") or []:
        if re.search(v["rx"], name or "", re.I):
            return v["short"]
    return None


def _title_key(t):
    return re.sub(r"[\W_]+", "", (t or "").lower())[:90]


def _pool_add(papers, cfg, store, today, log=None):
    """Gate-passing papers → status 'pool', grp 'ai4ic' (a known DOI keeps its row; an unmarked IEEE / pool row is
    re-scored). Returns #passed."""
    passed = 0
    for p in papers:
        ok, s, h = score(p, cfg)
        if not ok:
            continue
        passed += 1
        old = store.get(p["doi"])
        if old is None:
            store.upsert({**p, "grp": "ai4ic", "first_seen": today.isoformat()}, "pool")
            store.update(p["doi"], {"score": s, "hits": h})
        elif old.get("grp") == "ai4ic" and (s, h) != (old.get("score"), old.get("hits")):
            store.update(p["doi"], {"score": s, "hits": h})
    return passed


def _not_dup(papers, store):
    """Drop an arXiv preprint whose title is already in the store under another DOI (its journal version)."""
    out = []
    for p in papers:
        if p["doi"].startswith("10.48550/") and not store.get(p["doi"]):
            words = [w for w in re.findall(r"[A-Za-z0-9]{4,}", p["title"])][:6]
            if words:
                try:
                    q = " ".join(f'"{w}"' for w in words)
                    rows = store.db.execute("SELECT p.doi, p.title FROM papers_fts JOIN papers p ON p.rowid = papers_fts.rowid "
                                            "WHERE papers_fts MATCH ? LIMIT 5", (q,)).fetchall()
                except Exception:
                    rows = []
                if any(_title_key(t) == _title_key(p["title"]) and d != p["doi"] for d, t in rows):
                    continue
        out.append(p)
    return out


def arxiv_collect(cfg, store, since, log=print, max_pages=None):
    import arxiv_source
    c = cfg_of(cfg)
    ac = c.get("arxiv") or {}
    if not ac.get("enabled", True) or not ac.get("queries"):
        return []
    got = arxiv_source.weekly(cfg, store, since, log, ac=ac, keep=lambda p: gate(p, cfg)[0], max_pages=max_pages)
    return _not_dup(got, store)


def openalex_pool(cfg, store, today, log=print):
    """One OpenAlex search per ai4ic.openalex_queries over pool_days; kept only from ai4ic.venues. 0 IEEE calls."""
    c = cfg_of(cfg)
    since = (today - timedelta(days=c.get("pool_days", 365))).isoformat()
    out, seen = [], set()
    for qi, query in enumerate(c.get("openalex_queries") or [], 1):
        page, n, kept = 1, 0, 0
        while page:
            q = urllib.parse.urlencode({"filter": f"title_and_abstract.search:{query},from_publication_date:{since}",
                                        "per-page": 200, "page": page, "mailto": cfg["contact_email"],
                                        "select": "id,doi,title,authorships,publication_date,abstract_inverted_index,"
                                                  "primary_location,locations,cited_by_count"})
            time.sleep(1.5)
            try:
                r = json.loads(fetcher._get(f"https://api.openalex.org/works?{q}", cfg))
            except Exception as e:
                log(f"  [ai4ic/openalex] q{qi} page {page}: {e}")
                break
            for w in r.get("results") or []:
                n += 1
                doi = (w.get("doi") or "").replace("https://doi.org/", "").lower()
                if not doi or doi in seen or not w.get("title"):
                    continue
                names = [((l or {}).get("source") or {}).get("display_name") or "" for l in
                         [w.get("primary_location")] + (w.get("locations") or [])]
                ven = next((v for v in (_venue_of(nm, c) for nm in names) if v), None)
                if not ven:
                    continue
                seen.add(doi)
                kept += 1
                out.append({"doi": doi, "title": fetcher._clean(w["title"]), "venue": ven,
                            "venue_name": next((nm for nm in names if _venue_of(nm, c)), ven),
                            "authors": [(a.get("author") or {}).get("display_name", "") for a in w.get("authorships") or []],
                            "published": w.get("publication_date") or "",
                            "abstract": fetcher._oa_abstract(w.get("abstract_inverted_index")),
                            "oa_id": w["id"].rsplit("/", 1)[-1], "cited_by": w.get("cited_by_count"), "source": "openalex"})
            page = page + 1 if len(r.get("results") or []) == 200 and page < c.get("openalex_max_pages", 5) else None
        log(f"  [ai4ic/openalex] q{qi}: {n} works, {kept} from the AI4IC venues")
    return out


def scan_store(cfg, store, today, log=print, force=False):
    """Once per GATE_VER (meta 'ai4ic_scan'): every unmarked IEEE paper that is not on the radar (archive /
    skipped / pending, no pin, no ✅ / 🗄️ / ⭐ / note) and passes the AI4IC gate moves to the board's pool.
    'external' rows (merged from the shared corpus) count as ours once moved. Pillar candidates, reported and curated
    papers stay where they are. Returns #moved."""
    if not force and store.meta("ai4ic_scan") == GATE_VER:
        return 0
    moved = 0
    for p in store.where("COALESCE(grp,'ieee')='ieee' AND status IN ('archive','skipped','pending','external') AND pin IS NULL "
                         "AND COALESCE(user_mark,'normal')='normal' AND COALESCE(cited,0)=0 "
                         "AND COALESCE(user_note,'')='' AND retired_pillar IS NULL"):
        ok, s, h = score(p, cfg)
        if ok:
            store.update(p["doi"], {"grp": "ai4ic", "status": "pool", "score": s, "hits": h}, commit=False)
            moved += 1
    store.db.commit()
    store.meta("ai4ic_scan", GATE_VER)
    log(f"  AI4IC store scan ({GATE_VER}): {moved} IEEE corpus paper(s) moved to the AI4IC pool")
    return moved


def route(p, cfg, store):
    """fetcher.collect: an IEEE paper that missed the pillar gate but passes the AI4IC gate → the pool."""
    if not enabled(cfg):
        return False
    ok, s, h = score(p, cfg)
    if ok:
        store.update(p["doi"], {"grp": "ai4ic", "status": "pool", "score": s, "hits": h})
    return ok


def collect(cfg, store, today, log=print, force_pool=False):
    """Daily: arXiv over lookback_days; every pool_refresh_days: arXiv over pool_days + the OpenAlex venue pool;
    once: the store scan. Returns {arxiv, openalex, scan, passed}."""
    if not enabled(cfg):
        return {}
    c = cfg_of(cfg)
    st = {"scan": scan_store(cfg, store, today, log)}
    last = store.meta("ai4ic_pool_searched")
    pool_due = force_pool or not last or (today - date.fromisoformat(last)).days >= c.get("pool_refresh_days", 7)
    days = c.get("pool_days", 365) if pool_due else c.get("lookback_days", 14)
    ax = arxiv_collect(cfg, store, today - timedelta(days=days), log,
                       max_pages=(c.get("arxiv") or {}).get("pool_max_pages", 10) if pool_due else None)
    st["arxiv"] = (len(ax), _pool_add(ax, cfg, store, today))
    if pool_due:
        oa = openalex_pool(cfg, store, today, log)
        st["openalex"] = (len(oa), _pool_add(oa, cfg, store, today))
        store.meta("ai4ic_pool_searched", today.isoformat())
    log(f"  AI4IC: arXiv {st['arxiv'][1]} gate-passing" + (f", OpenAlex venues {st['openalex'][1]}" if pool_due else "")
        + f" ({'pool refresh, ' + str(days) + ' d' if pool_due else str(days) + ' d'})")
    return st


def rescore(cfg, store, log=print):
    """--rescore: re-gate every AI4IC row (a row that no longer passes stays, ranked 0, off the board)."""
    n = 0
    for p in store.where("grp='ai4ic'"):
        ok, s, h = score(p, cfg)
        s = s if ok else 0
        if (s, h) != (p.get("score"), p.get("hits")):
            store.update(p["doi"], {"score": s, "hits": h}, commit=False)
            n += 1
    store.db.commit()
    return n


def replenish(cfg, store, week, log=print):
    """Keep board_size undocumented AI4IC papers on the board: the best 'pool' papers (score, then newest)
    become this week's candidates. Returns how many were promoted."""
    if not enabled(cfg):
        return 0
    open_ = store.where("grp='ai4ic' AND status IN ('candidate','reported') AND COALESCE(user_mark,'normal')='normal' "
                        "AND COALESCE(cited,0)=0")
    need = cfg_of(cfg).get("board_size", 10) - len(open_)
    if need <= 0:
        return 0
    pool = [p for p in store.where("grp='ai4ic' AND status='pool' AND COALESCE(user_mark,'normal')='normal' "
                                   "AND COALESCE(cited,0)=0") if (p.get("score") or 0) > 0]
    pool.sort(key=lambda p: str(p.get("published") or ""), reverse=True)
    pool.sort(key=lambda p: -(p["score"] or 0))
    # one card per work: a title already shown (any mark) is skipped, and a venue version beats its arXiv preprint
    shown = {_title_key(p["title"]) for p in board(store)}
    venue_titles = {_title_key(p["title"]) for p in pool if not p["doi"].startswith("10.48550/")}
    picked = []
    for p in pool:
        k = _title_key(p["title"])
        if len(picked) >= need or k in shown or (p["doi"].startswith("10.48550/") and k in venue_titles):
            continue
        shown.add(k)
        picked.append(p)
        store.update(p["doi"], {"status": "candidate", "week": week})
        log(f"  AI4IC board +1: {p['venue']} {p['published']} ({p['score']}) {p['title'][:70]}")
    return len(picked)


def board(store, cfg=None):
    """The board as shown: candidates / reported, whatever their mark (callers split by mark)."""
    return store.where("grp='ai4ic' AND status IN ('candidate','reported')")


def takeaway_target(cfg):
    t = str((cfg.get("ai4ic") or {}).get("takeaway_target") or "").strip()
    return t or ("an analog / mixed-signal IC designer's own design and verification workflow (how to reuse the "
                 "method, tool or dataset, and what it would take to trust it on a real tape-out)")
