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

v3.6.0, on top of the unchanged gate (score() only ranks papers that passed it):
  Engineering Focus Tracks (config.json ai4ic.tracks; TRACKS = the defaults): 🎛️ sizing, 📐 schematic,
  🔄 migration, 🧱 layout. A matched track adds its weight (0 = off, 0–10) once, +2 when one of its keywords is in
  the title, and records 'track:<key>' in hits (DASHBOARD.html badges and the Tier-2 track filter).
  custom_keywords [[kw, w], …] (−20…20, once each), vip_authors (+vip_boost, fetcher.vip_match), the AI4IC taste
  model (scorer.ai4ic_taste: −2…+4 once ≥ 4 positive and ≥ 4 negative AI4IC marks exist) and anchors
  (pins.sync_anchors: 🏛️ pinned on the board, outside the board_size quota).

v3.8.0:
  Track 5 ⚡ Mixed-Signal, Custom-Cell & ULV Synthesis ('mixed_signal'), and a surgical bridge through
  exclude_digital (ms_bridge()): an AI method aimed at a transistor / AMS-grounded problem (mixed-signal / AMS
  co-design, synthesizable analog (OpenFASoC, synthesizable SAR / TDC / digital LDO), transistor-level and custom-cell
  synthesis (NVCell, logic-to-layout), ULV / NTV / sub-threshold library characterization, LVF, non-Gaussian
  variation, SPICE-accurate timing) passes the digital rules; a title naming a CPU / GPU / RISC-V / processor / SRAM,
  or Verilog-generation benchmarks (VerilogEval, RTLLM), still vetoes it, and exclude_any / title_exclude (CIM,
  accelerators, FPGA, NoC) still apply first. GATE_VER bump → scan_store re-scans archive / skipped rows.
  Per-track board quota (replenish()): per_track_size (default 5) undocumented papers per active track (weight > 0),
  5 × 5 = 25; each paper fills the slot of its primary track (largest weight + title bonus; ties → the track with more
  open slots), stored in meta 'ai4ic_slots' so the board report lists it under that track; a track whose pool runs
  dry borrows papers that carry its badge as a secondary track. board_size is an optional ceiling: a value above
  per_track_size × active tracks adds that many flexible slots; a config with only board_size (no per_track_size)
  keeps its total, split evenly (ceil(board_size / active tracks) per track).
"""

from __future__ import annotations

import json
import re
import time
import urllib.parse
from datetime import date, timedelta

import fetcher

GATE_VER = "ai4ic-gate-v3.8"  # v3.8.0: the mixed-signal / transistor-level / ULV bridge (scan_store re-scans)
SUFFIX = r"(?:-(?:based|driven|powered|assisted|guided|enabled|aided|generated|empowered|in-the-loop))?"
CASE_KEEP = {"SLM", "GNN", "GNNs", "GPT", "RAG", "PEX", "PDK", "EDA", "DRC", "CIM", "PIM", "NPU", "RL", "LLM", "LLMs",
             "RTL", "HLS", "SRAM", "OTA", "LDO", "ADC", "PLL", "VCO", "AMS", "RF", "FPGA", "NoC", "MAC",
             "LVF", "ULV", "NTV", "TDC", "SAR", "DLDO", "CPU", "GPU", "SoC"}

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
                    "electronic design automation", "design automation",
                    # v3.8.0: transistor-level / custom-cell synthesis and ULV library characterization
                    "transistor-level synthesis", "custom cell", "cell generation", "cell synthesis",
                    "standard-cell layout", "library characterization", "cell characterization",
                    "Liberty Variation Format", "LVF", "synthesizable analog", "OpenFASoC", "digital LDO",
                    "SPICE-accurate", "sensor interface"],
    "key2_weak": ["sizing", "schematic", "placement", "routing", "DRC", "PEX", "parasitic extraction",
                  "design space exploration", "inverse design", "circuit topology", "circuit optimization",
                  "analog design", "optimization framework"],
    "scope": ["analog", "mixed-signal", "AMS", "RF", "RFIC", "mmWave", "amplifier", "op-amp", "OTA", "LDO", "ADC",
              "PLL", "VCO", "bandgap", "comparator", "transistor", "CMOS", "MMIC", "power amplifier", "filter",
              "oscillator", "circuit", "circuits", "schematic", "schematics", "netlist", "netlists",
              "integrated circuit", "integrated circuits", "standard cell", "cell library", "Liberty",
              "near-threshold", "subthreshold", "sub-threshold"],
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
    # v3.8.0 bridge: a title naming pure digital compute or an RTL-generation benchmark is never let through
    "ms_title_veto": ["RISC-V", "CPU", "CPUs", "GPU", "GPUs", "processor", "processors", "microprocessor",
                      "microcontroller", "SRAM", "VerilogEval", "RTLLM", "Verilog generation", "RTL generation",
                      "Verilog code generation", "RTL code generation", "hardware description language"],
    "ms_text_veto": ["VerilogEval", "RTLLM", "VerilogCoder", "Verilog code generation", "RTL code generation",
                     "RTL generation", "Verilog generation"],
    # v3.8.0 extra pool searches (added to openalex_queries / arxiv.queries while the mixed_signal track is on)
    "ms_openalex_queries": [
        "(\"library characterization\" OR \"cell characterization\" OR \"Liberty Variation Format\" OR \"near-threshold\" "
        "OR subthreshold OR \"ultra-low-voltage\" OR \"wide-voltage\" OR \"non-Gaussian\" OR \"transistor-level synthesis\" "
        "OR \"standard cell layout\" OR \"custom cell\") AND (\"machine learning\" OR \"neural network\" OR "
        "\"graph neural network\" OR \"large language model\" OR LLM OR \"reinforcement learning\" OR "
        "\"Bayesian optimization\")",
        "(\"mixed-signal\" OR \"analog mixed-signal\" OR \"synthesizable analog\" OR OpenFASoC OR \"synthesizable SAR\" "
        "OR \"digital LDO\" OR \"time-to-digital converter\") AND (\"large language model\" OR LLM OR agent OR "
        "\"reinforcement learning\" OR \"Bayesian optimization\" OR \"graph neural network\") AND "
        "(synthesis OR \"design automation\" OR \"co-design\" OR \"co-optimization\")"],
    "ms_arxiv_queries": [
        "(abs:\"library characterization\" OR abs:\"cell characterization\" OR abs:\"near-threshold\" OR "
        "abs:subthreshold OR abs:\"ultra-low-voltage\" OR abs:\"transistor-level\" OR abs:\"standard cell layout\" OR "
        "abs:\"synthesizable analog\" OR abs:OpenFASoC OR abs:\"mixed-signal\") AND (abs:LLM OR abs:\"language model\" "
        "OR abs:\"machine learning\" OR abs:\"neural network\" OR abs:\"reinforcement learning\" OR abs:\"Bayesian optimization\")"],
    # v3.8.0: JSSC / TCAS-I / TVLSI carry ULV characterization and mixed-signal co-design work
    "ms_venues": [{"short": "JSSC", "rx": "Journal of Solid-State Circuits"},
                  {"short": "TCAS-I", "rx": "Transactions on Circuits and Systems I\\b|Transactions on Circuits and Systems--I"},
                  {"short": "TVLSI", "rx": "Transactions on Very Large Scale Integration"}],
}
# v3.8.0 the bridge through exclude_digital: (label, regex) for transistor / AMS-grounded problems
MS_BRIDGE = [
    ("mixed-signal co-design", r"\b(analog[ /-]?)?mixed[ -]signal\b|\bAMS\b|\bdigital[ -]on[ -]top\b|"
                               r"\banalog[ -]digital co[ -]?(design|optimi[sz]ation|simulation)\b"),
    ("synthesizable AMS", r"\bsynthesi[sz]able (analog|AMS|mixed[ -]signal|SAR|ADCs?|TDCs?|PLLs?|LDOs?|DLDOs?|sensors?|"
                          r"temperature sensors?|data converters?|time[ -]to[ -]digital)|\bdigital LDOs?\b|\bDLDOs?\b|"
                          r"\bOpenFASoC\b|\bFASoC\b|\bhybrid (custom|analog)[ -]+(and |\+ ?)?standard[ -]cell"),
    ("transistor-level / custom-cell synthesis",
     r"\btransistor[ -]level (synthesis|design|layout|netlists?|cells?|optimi[sz]ation)|\bcustom[ -](standard[ -])?cells?\b|"
     r"\bstandard[ -]cell (layout|generation|synthesis|design|sizing|folding|transistor)|\bcell (layout )?(generation|synthesis)\b|"
     r"\bNVCell\b|\blogic[ -]to[ -]layout\b|\btransistor (folding|placement|sizing)\b"),
    ("ULV / LVF characterization",
     r"\b(near|sub)[ -]?threshold\b|\bultra[ -]low[ -]voltage\b|\bULV\b|\bNTV\b|\bwide[ -]voltage\b|"
     r"\blow[ -]supply[ -]voltage\b|\b(cell |timing )?library characteri[sz]ation|\bcell characteri[sz]ation|"
     r"\bLiberty (Variation )?Format\b|\bLVF\b|\bnon[ -]Gaussian\b|\bSPICE[ -](accurate|level|in[ -]the[ -]loop)"),
]
_MSRX = [(lab, re.compile(rx, re.I)) for lab, rx in MS_BRIDGE]
# v3.6.0 Engineering Focus Tracks: key → (icon, label, default weight, keywords); config.json ai4ic.tracks overrides
# a track's weight and / or its whole keyword list
TRACKS = {
    "sizing": ("🎛️", "Sizing & Optimization", 5,
               ["transistor sizing", "circuit sizing", "analog sizing", "device sizing", "sizing optimizer",
                "parameter optimization", "operating point", "gm/Id", "PVT", "Bayesian optimization", "surrogate model",
                "active learning", "iterating on circuits", "closed-loop sizing"]),
    "schematic": ("📐", "Schematic & Netlist", 5,
                  ["schematic generation", "schematic drawing", "netlist-to-schematic", "circuit schematic", "subcircuit",
                   "subgraph isomorphism", "graph isomorphism", "motif", "topology synthesis", "topology generation",
                   "topology understanding", "circuit topology"]),
    "migration": ("🔄", "Process Migration", 5,
                  ["process migration", "technology migration", "design migration", "layout migration", "circuit porting",
                   "retargeting", "cross-PDK", "cross-technology", "technology scaling", "node scaling",
                   "zero-shot transfer", "transfer learning"]),
    "layout": ("🧱", "Layout & PEX", 4,
               ["analog layout", "custom layout", "layout generation", "layout automation", "PCell", "SKILL", "Layout XL",
                "common-centroid", "symmetry constraint", "placement and routing", "floorplanning",
                "parasitic extraction", "PEX", "post-layout", "DRC", "LVS"]),
    # v3.8.0 Track 5: mixed-signal / synthesizable AMS, transistor-level & custom-cell synthesis, ULV characterization
    "mixed_signal": ("⚡", "Mixed-Signal, Custom-Cell & ULV Synthesis", 5,
                     ["mixed-signal", "analog-mixed-signal", "synthesizable analog", "synthesizable SAR", "OpenFASoC", "digital LDO",
                      "transistor-level synthesis", "custom cell", "standard-cell layout",
                      "cell library characterization", "library characterization", "Liberty Variation Format", "LVF",
                      "near-threshold", "subthreshold logic", "ultra-low-voltage", "wide-voltage", "non-Gaussian",
                      "hold-time", "SPICE-accurate timing"]),
}
TRACK_SHORT = {"sizing": "Sizing", "schematic": "Schematic", "migration": "Migration", "layout": "Layout",
               "mixed_signal": "Mixed-Signal"}
# v3.8.0: the board report's per-track headings (AI4IC_BOARD.md / .html)
TRACK_HEADING = {"sizing": "Sizing", "schematic": "Schematic", "migration": "Migration", "layout": "Layout",
                 "mixed_signal": "Mixed-Signal, Custom-Cell & ULV Synthesis"}
PER_TRACK_SIZE = 5  # v3.8.0 default ai4ic.per_track_size
TITLE_TRACK_BONUS = 2
CITES_CORE_PTS = 4  # v3.7.0 citation trail: a paper whose references cite a core AI4IC paper (anchor / ✅ / ⭐)
# v3.7.0: ref keys (doi:… / oa:W…) of the core AI4IC papers → their short titles, loaded by core_refs()
CORE = {"keys": {}, "loaded": False}
ARXIV_ID_RX = re.compile(r"(?i)^(?:arxiv:\s*|https?://(?:www\.)?arxiv\.org/(?:abs|pdf)/|10\.48550/arxiv\.)?"
                         r"(\d{4}\.\d{4,5})(?:v\d+)?(?:\.pdf)?/?$")
DOI_RX = re.compile(r"^10\.\d{4,9}/[^\s\"<>]+$")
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


def tracks_of(cfg):
    """v3.6.0: [{k, icon, label, weight, keywords}] in TRACKS order, config.json ai4ic.tracks laid over the defaults."""
    own = (cfg.get("ai4ic") or {}).get("tracks") or {}
    out = []
    for k, (icon, label, w, kws) in TRACKS.items():
        o = own.get(k) if isinstance(own.get(k), dict) else {}
        out.append({"k": k, "icon": icon, "label": label, "short": TRACK_SHORT[k], "heading": TRACK_HEADING[k],
                    "weight": o.get("weight", w),
                    "keywords": list(o["keywords"]) if isinstance(o.get("keywords"), list) else list(kws)})
    return out


def norm_id(x):
    """v3.6.0: an arXiv id in any form ('2401.12345', 'arXiv:2401.12345v2', an arxiv.org/abs or /pdf URL,
    '10.48550/arXiv.2401.12345') → '10.48550/arxiv.2401.12345'; a DOI (or doi.org URL) → lower case; else None."""
    x = re.sub(r"(?i)^https?://(dx\.)?doi\.org/", "", str(x or "").strip()).strip().rstrip(".,;")
    m = ARXIV_ID_RX.match(x)
    if m:
        return f"10.48550/arxiv.{m[1]}"
    return x.lower() if DOI_RX.match(x) else None


def anchors_of(cfg):
    return [d for d in (norm_id(x) for x in (cfg.get("ai4ic") or {}).get("anchors") or []) if d]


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


_TRX = {}


def _trx(kw):
    """v3.6.0, tracks and custom keywords: like _rx, and the phrase may sit inside a hyphenated compound
    ('cross-technology-node transfer', 'DRC-clean', 'PVT-aware', 'multi-PVT')."""
    r = _TRX.get(kw)
    if r is None:
        body = r"[\s-]".join(re.escape(w) for w in re.split(r"[\s-]+", kw))
        flags = 0 if kw in CASE_KEEP or (kw.isupper() and len(kw) <= 6) else re.I
        r = _TRX[kw] = re.compile(rf"(?<!\w){body}(?:e?s)?(?!\w)", flags)
    return r


def thits(kws, text):
    return [k for k in kws if _trx(k).search(text)]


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
    bridge = ms_bridge(p, cfg, k1s or k1w)  # v3.8.0: an AI method on a transistor / AMS-grounded problem
    if c.get("exclude_digital", True) and not bridge:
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
    why = f"AI {(k1s or k1w)[:3]} · task {(k2s or k2w)[:3]}" + (f" · bridge: {bridge}" if bridge else "") if ok else (
        "no AI method (Key 1)" if not (k1s or k1w) else "no IC-design task (Key 2)" if not (k2s or k2w) else
        f"too weak: AI {(k1s or k1w)[:2]} · task {(k2s or k2w)[:2]}")
    return ok, why, k1s or k1w, k2s or k2w


def ms_bridge(p, cfg, k1=None):
    """v3.8.0: the label of the first transistor / AMS-grounded problem (MS_BRIDGE) an AI method targets, else None.
    Needs a Key-1 AI hit; a title naming a CPU / GPU / RISC-V / processor / SRAM / an RTL benchmark, or an
    RTL-generation benchmark in the text, vetoes it."""
    c = cfg_of(cfg)
    t, txt = p.get("title") or "", f"{p.get('title') or ''} {p.get('abstract') or ''}"
    if k1 is None:
        k1 = hits(c["key1_strong"], txt) or hits(c["key1_weak"], txt)
    if not k1 or hits(c.get("ms_title_veto") or [], t) or hits(c.get("ms_text_veto") or [], txt):
        return None
    return next((lab for lab, rx in _MSRX if rx.search(txt)), None)


def score(p, cfg, force=False):
    """(passed, score, hits): gate strength + rigour bonuses; no simulation_only penalty (v3.5.0); v3.6.0: + the
    Engineering Focus Tracks, custom keywords, VIP authors and the AI4IC taste model. force=True scores a paper the
    gate turns away (an anchor or a --add --ai4ic pin), with 'gate:off' in its hits."""
    ok, why, k1, k2 = gate(p, cfg)
    if not ok and not force:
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
    br = ms_bridge(p, cfg)
    if br and c.get("exclude_digital", True) and hits(c["digital"], txt):  # v3.8.0: let through by the bridge
        h = h + [f"bridge:{br}"]
    for rx, label, pts in ((RX_SPICE, "SPICE", 2), (RX_PDK, "PDK/node", 2), (RX_SILICON, "silicon", 2),
                           (RX_CODE, "open code/weights", 2), (RX_BENCH, "benchmark", 1)):
        if rx.search(txt):
            s, h = s + pts, h + [f"rigour:{label}+{pts}"]
    s, h = _focus(p, cfg, t, txt, s, h)
    return True, s, h if ok else ["gate:off"] + h


def _num(v, lo, hi, default):
    return max(lo, min(hi, v)) if isinstance(v, (int, float)) and not isinstance(v, bool) else default


def _focus(p, cfg, t, txt, s, h):
    """v3.6.0: tracks (weight once + title bonus), custom keywords, VIP authors, the AI4IC taste model."""
    a = cfg.get("ai4ic") or {}
    tracks = []
    for tr in tracks_of(cfg):
        w = _num(tr["weight"], 0, 10, 0)
        if not w or not thits(tr["keywords"], txt):
            continue
        s, tracks = s + w, tracks + [f"track:{tr['k']}"]
        if thits(tr["keywords"], t):
            s, h = s + TITLE_TRACK_BONUS, h + [f"title:{tr['k']}+{TITLE_TRACK_BONUS}"]
    core = {k: v for k, v in CORE["keys"].items() if k not in _own_keys(p)}  # v3.7.0 citation trail
    cited_core = sorted({core[r] for r in p.get("refs") or [] if r in core})
    if cited_core:
        s, tracks = s + CITES_CORE_PTS, tracks + [f"cites_ai4ic_anchor+{CITES_CORE_PTS}"]
    h = tracks + h  # the track tags first: _record keeps only the first 10 hits
    for it in a.get("custom_keywords") or []:
        if isinstance(it, (list, tuple)) and len(it) == 2 and isinstance(it[0], str) and it[0].strip():
            w = _num(it[1], -20, 20, 0)
            if w and _trx(it[0].strip()).search(txt):
                s, h = s + w, h + [f"kw:{it[0].strip()}{w:+g}"]
    vips = a.get("vip_authors") or []
    if vips:
        vh = fetcher.vip_match(p.get("authors") or [], vips)
        if vh:
            b = _num(a.get("vip_boost", 3), 0, 10, 3)
            s, h = s + b, h + [f"vip:{vh[0]}+{b:g}"]
    try:
        import scorer
        ts = scorer.ai4ic_taste(p)
    except Exception:
        ts = 0
    if ts:
        s, h = s + ts, h + [f"taste:{ts:+d}"]
    return s, h


def _own_keys(p):
    return {f"doi:{p['doi']}"} | ({f"oa:{p['oa_id']}"} if p.get("oa_id") else set())


def core_refs(cfg, store, log=print, online=True):
    """v3.7.0 citation trail: the core AI4IC papers (config.json ai4ic.anchors + ✅ Selected / ⭐ Cited AI4IC papers)
    as ref keys doi:… and oa:W… (the OpenAlex id from the store row, else one cached OpenAlex lookup, meta
    'ai4ic_core_oa'; 0 IEEE calls). Sets CORE for score(); returns the number of core papers."""
    dois = {d for d in (norm_id(a) for a in anchors_of(cfg)) if d}
    dois |= {p["doi"] for p in store.where("grp='ai4ic' AND (user_mark='selected' OR cited=1)")}
    keys, cached = {}, store.meta("ai4ic_core_oa") or {}
    rows = {d: store.get(d) for d in dois}
    todo = [d for d in dois if not (rows[d] or {}).get("oa_id") and d not in cached]
    if todo and online:
        try:
            q = urllib.parse.urlencode({"filter": "doi:" + "|".join(todo[:40]), "select": "id,doi",
                                        "mailto": cfg["contact_email"]})
            for r in json.loads(fetcher._get(f"https://api.openalex.org/works?{q}", cfg))["results"]:
                cached[r["doi"].replace("https://doi.org/", "").lower()] = r["id"].rsplit("/", 1)[-1]
            cached.update({d: cached.get(d) or "" for d in todo})  # '' = not in OpenAlex (yet): no retry each run
            store.meta("ai4ic_core_oa", cached)
        except Exception as e:
            log(f"  [ai4ic/core] {e}")
    for d in dois:
        t = ((rows[d] or {}).get("title") or d)[:60]
        keys[f"doi:{d}"] = t
        oa = (rows[d] or {}).get("oa_id") or cached.get(d)
        if oa:
            keys[f"oa:{oa}"] = t
    CORE.update(keys=keys, loaded=True)
    return len(dois)


def _ensure_core(cfg, store):
    if not CORE["loaded"]:
        try:
            core_refs(cfg, store, online=False)
        except Exception:
            CORE["loaded"] = True


def cites_core(p):
    """The short titles of the core AI4IC papers that p's references cite (dashboard / report trail notes)."""
    core = {k: v for k, v in CORE["keys"].items() if k not in _own_keys(p)}
    return sorted({core[r] for r in p.get("refs") or [] if r in core})


# ---------- sources ----------

def _ms_on(cfg):
    return any(t["k"] == "mixed_signal" and _num(t["weight"], 0, 10, 0) for t in tracks_of(cfg))


def _venues(c):
    """ai4ic.venues + (v3.8.0) the mixed-signal venues not already there."""
    vs = list(c.get("venues") or [])
    have = {v.get("short") for v in vs}
    return vs + [v for v in c.get("ms_venues") or [] if v.get("short") not in have]


def _venue_of(name, c):
    for v in _venues(c):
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
    if _ms_on(cfg):  # v3.8.0: the mixed-signal / ULV search too
        ac = {**ac, "queries": list(ac["queries"]) + [q for q in c.get("ms_arxiv_queries") or [] if q not in ac["queries"]]}
    got = arxiv_source.weekly(cfg, store, since, log, ac=ac, keep=lambda p: gate(p, cfg)[0], max_pages=max_pages)
    return _not_dup(got, store)


def openalex_pool(cfg, store, today, log=print):
    """One OpenAlex search per ai4ic.openalex_queries over pool_days; kept only from ai4ic.venues. 0 IEEE calls."""
    c = cfg_of(cfg)
    since = (today - timedelta(days=c.get("pool_days", 365))).isoformat()
    out, seen = [], set()
    qs = list(c.get("openalex_queries") or [])
    if _ms_on(cfg):  # v3.8.0: ULV characterization, custom-cell synthesis, mixed-signal co-design
        qs += [q for q in c.get("ms_openalex_queries") or [] if q not in qs]
    for qi, query in enumerate(qs, 1):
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
    _ensure_core(cfg, store)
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
    core_refs(cfg, store, log)  # v3.7.0 citation trail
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
    """--rescore: re-gate every AI4IC row (a row that no longer passes stays, ranked 0, off the board). A 🏛️ / 📌 pin
    keeps its gate-free score (force), so a pinned paper never drops to 0."""
    core_refs(cfg, store, log, online=False)  # v3.7.0: ✅ / ⭐ marks change the citation trail
    n = 0
    for p in store.where("grp='ai4ic'"):
        ok, s, h = score(p, cfg, force=bool(p.get("pin")))
        s = s if ok else 0
        if (s, h) != (p.get("score"), p.get("hits")):
            store.update(p["doi"], {"score": s, "hits": h}, commit=False)
            n += 1
    store.db.commit()
    return n


def quota(cfg):
    """v3.8.0 → (per_track, active track keys, total). per_track_size (default 5) per active track (weight > 0);
    a config with only board_size keeps its total, split evenly; board_size above per × active adds flex slots."""
    a = cfg.get("ai4ic") or {}
    act = [t["k"] for t in tracks_of(cfg) if _num(t["weight"], 0, 10, 0)]
    n = max(1, len(act))
    bs = a.get("board_size")
    bs = int(bs) if isinstance(bs, (int, float)) and not isinstance(bs, bool) and bs > 0 else None
    if isinstance(a.get("per_track_size"), (int, float)) and not isinstance(a.get("per_track_size"), bool):
        per = int(_num(a["per_track_size"], 1, 10, PER_TRACK_SIZE))
    elif bs:
        per = max(1, -(-bs // n))  # a legacy board_size-only config: the same total, split per track
    else:
        per = PER_TRACK_SIZE
    total = per * len(act)
    if bs and "per_track_size" in a and bs > total:
        total = bs
    return per, act, total


def track_points(p, cfg):
    """v3.8.0: {track: weight + title bonus} for the tracks p matched (from its hits)."""
    hs = p.get("hits") or []
    w = {t["k"]: _num(t["weight"], 0, 10, 0) for t in tracks_of(cfg)}
    return {k: w.get(k, 0) + (TITLE_TRACK_BONUS if f"title:{k}+{TITLE_TRACK_BONUS}" in hs else 0)
            for k in track_tags(hs) if w.get(k)}


def primary_track(p, cfg, free=None):
    """v3.8.0: the matched track with the most points; ties → the one with more free slots (free: {track: n}),
    then TRACKS order. None for a paper that matched no active track."""
    pts = track_points(p, cfg)
    if not pts:
        return None
    order = list(TRACKS)
    return max(pts, key=lambda k: (pts[k], (free or {}).get(k, 0), -order.index(k) if k in order else -99))


def slots(store):
    """v3.8.0 meta 'ai4ic_slots': {doi: track} = the track whose quota slot a board paper fills."""
    return dict(store.meta("ai4ic_slots") or {})


def slot_of(p, cfg, sl=None):
    sl = sl if sl is not None else {}
    k = sl.get(p["doi"])
    return k if k in TRACKS else primary_track(p, cfg)


def replenish(cfg, store, week, log=print, rerank=False):
    """Keep the board full: v3.8.0 per_track_size undocumented papers per active track (5 × 5 = 25 by default).
    The best 'pool' papers (score, then newest) become this week's candidates in the slot of their primary track;
    a track whose pool has run dry borrows papers carrying its badge as a secondary track. Returns how many were
    promoted. v3.6.0 rerank=True (🔄 Save & Refresh AI4IC Board): this week's untouched candidates (no mark, ⭐,
    note) go back to the pool first; reported papers of finalized weeks stay."""
    if not enabled(cfg):
        return 0
    if rerank:
        back = store.where("grp='ai4ic' AND status='candidate' AND pin IS NULL AND COALESCE(user_mark,'normal')='normal' "
                           "AND COALESCE(cited,0)=0 AND COALESCE(user_note,'')=''")
        for p in back:
            store.update(p["doi"], {"status": "pool"}, commit=False)
        store.db.commit()
        before = {p["doi"] for p in back}
    per, act, total = quota(cfg)
    sl = slots(store)
    open_ = store.where("grp='ai4ic' AND status IN ('candidate','reported') AND pin IS NULL "
                        "AND COALESCE(user_mark,'normal')='normal' AND COALESCE(cited,0)=0")
    live = {p["doi"] for p in open_}
    sl = {d: k for d, k in sl.items() if d in live}  # documented / gone papers free their slot
    cnt = {k: 0 for k in act}
    flex_used = 0
    for p in open_:
        k = sl.get(p["doi"]) if sl.get(p["doi"]) in cnt else primary_track(p, cfg, {k: per - v for k, v in cnt.items()})
        if k in cnt and cnt[k] < per:
            cnt[k] += 1
            sl[p["doi"]] = k
        else:
            flex_used += 1
            sl[p["doi"]] = k if k in TRACKS else "other"
    flex = max(0, total - per * len(act) - flex_used)
    if all(cnt[k] >= per for k in act) and not flex:
        store.meta("ai4ic_slots", sl)
        return 0
    pool = [p for p in store.where("grp='ai4ic' AND status='pool' AND COALESCE(user_mark,'normal')='normal' "
                                   "AND COALESCE(cited,0)=0") if (p.get("score") or 0) > 0]
    pool.sort(key=lambda p: str(p.get("published") or ""), reverse=True)
    pool.sort(key=lambda p: -(p["score"] or 0))
    # one card per work: a title already shown (any mark) is skipped, and a venue version beats its arXiv preprint
    shown = {_title_key(p["title"]) for p in board(store) + pinned(store)}
    venue_titles = {_title_key(p["title"]) for p in pool if not p["doi"].startswith("10.48550/")}
    ok = []
    for p in pool:
        k = _title_key(p["title"])
        if k in shown or (p["doi"].startswith("10.48550/") and k in venue_titles):
            continue
        shown.add(k)
        ok.append(p)
    picked, taken = [], set()

    def take(p, k):
        picked.append(p)
        taken.add(p["doi"])
        sl[p["doi"]] = k
        store.update(p["doi"], {"status": "candidate", "week": week if not rerank or p["doi"] not in before else p.get("week") or week})
        log(f"  AI4IC board +1 [{TRACK_SHORT.get(k, k)}]: {p['venue']} {p['published']} ({p['score']}) {p['title'][:64]}")

    # 1. every paper fills its primary track's slot, best first
    for p in ok:
        k = primary_track(p, cfg, {t: per - v for t, v in cnt.items()})
        if k in cnt and cnt[k] < per:
            cnt[k] += 1
            take(p, k)
    # 2. a track still short borrows papers that carry its badge as a secondary track (never another's slot)
    for t in act:
        for p in ok:
            if cnt[t] >= per:
                break
            if p["doi"] not in taken and t in track_points(p, cfg):
                cnt[t] += 1
                take(p, t)
    # 3. board_size above per × active: flexible slots, the best remaining papers
    for p in ok:
        if flex <= 0:
            break
        if p["doi"] not in taken:
            flex -= 1
            take(p, primary_track(p, cfg) or "other")
    short = [f"{TRACK_SHORT[t]} {cnt[t]}/{per}" for t in act if cnt[t] < per]
    if short:
        log(f"  AI4IC: pool too small for {', '.join(short)}")
    store.meta("ai4ic_slots", sl)
    if rerank:
        new = [p for p in picked if p["doi"] not in before]
        log(f"  AI4IC re-rank: {len(picked) - len(new)} kept, {len(new)} new, {len(before) - (len(picked) - len(new))} back to the pool")
        return len(new)
    return len(picked)


def board(store, cfg=None):
    """The board as shown: candidates / reported, whatever their mark (callers split by mark)."""
    return store.where("grp='ai4ic' AND status IN ('candidate','reported')")


def pinned(store):
    """v3.6.0: 🏛️ / 📌 AI4IC papers (ai4ic.anchors, --add --ai4ic): on the board's view, outside its quota."""
    return store.where("grp='ai4ic' AND pin IS NOT NULL")


def track_tags(hits_):
    """'track:sizing' hits → ['sizing', …] (DASHBOARD.html badges, Tier-2 filter, weekly report)."""
    return [h_[6:] for h_ in hits_ or [] if isinstance(h_, str) and h_.startswith("track:")]


def takeaway_target(cfg):
    t = str((cfg.get("ai4ic") or {}).get("takeaway_target") or "").strip()
    return t or ("an analog / mixed-signal IC designer's own design and verification workflow (how to reuse the "
                 "method, tool or dataset, and what it would take to trust it on a real tape-out)")
