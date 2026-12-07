# 📡 Engineer Paper Radar (v3.8.4)

**A free, local radar for new engineering and science papers, tuned to your own research.**

**一个免费、在本地运行、按你自己的研究方向定制的工程与科研论文雷达。**

Engineer Paper Radar started as **IC Paper Radar**, one PhD student's radar for integrated circuits. Since
v3.0, pluggable **Domain Presets** run the same engine for **IC / ECE**, **Robotics, Control & General
Engineering**, **BioMed (PubMed / bioRxiv / medRxiv)** and **Chemistry & Materials**. It is pure Python
standard library: no `pip install`, no paid API, and no AI or terminal needed to set it up.

Engineer Paper Radar 起源于 **IC Paper Radar**（一名博士生为集成电路方向打造的论文雷达）。从 v3.0 起，可插拔的
**领域预设**（Domain Presets）让同一引擎服务于 **IC / 电子工程**、**机器人、控制与通用工程**、**生物医学（PubMed /
bioRxiv / medRxiv）** 以及 **化学与材料**。纯 Python 标准库：无需 `pip install`、无需付费 API，配置也不需要 AI 或命令行。

## 🧭 At a glance
*一览*

| | |
|---|---|
| **What it does** | Collects new papers from your field's journals and conferences (Crossref, OpenAlex; optionally IEEE, PubMed, bioRxiv, arXiv), scores each one against your research **pillars** (weighted keywords), and keeps a ranked, searchable dashboard plus a weekly report. |
| **Where it runs** | On your own computer: Windows, macOS or Linux, Python 3.8+ standard library only. No server, no account, no paid API. Paper digests are drafted locally at 0 tokens; the Claude CLI is an optional upgrade. |
| **How you use it** | `output/STARTUP.html` (the Control Center: setup, runs, sync, schedule; start it with `Start_Radar_GUI.cmd` / `.command` or `python briefing.py --gui`) and `output/DASHBOARD.html` (read, search, ✅ Select / ⭐ Cite / 🗄️ Archive, 🏷️ notes). |
| **Your data** | `config.json` (your settings), `paper_store.sqlite` (every paper seen, with your marks) and `output/` stay on your computer and are never in Git, so `git pull` never touches them. |
| **Team sharing (optional)** | A private GitHub **data repo** holds a clean copy of the corpus (no marks) and, if you allow it, `peers/<you>.json` (your ✅ / ⭐ / pillars) so colleagues see your radar read-only. |
| **The weekly rhythm** | Any day: 🌐 Fetch New Papers Now (or a daily task) adds the week's papers. **Friday** (⏰ Friday Schedule): 07:00 pulls the shared repo and finalizes the weekly report locally; you curate in the morning; 12:00 uploads the corpus and your marks. |
| **Install / check** | One command (see [Quick Start](#one-command-install)); `python install.py --doctor` checks Python, Git, the folder and the network and prints exact fixes. |
| **Main code** | `briefing.py` → `briefing_main.py` (every run), `control_center.py` (STARTUP.html and its local API), `data_repo.py` (shared repos), `fetcher.py` / `scorer.py` (collection and scoring), `html_renderer.py` (pages). Full list: [Project layout](#project-layout). |

在本机运行的论文雷达：按你的研究方向（pillars，加权关键词）为新论文打分，生成可搜索的面板和每周报告。用
`STARTUP.html` 配置和运行，用 `DASHBOARD.html` 阅读和标记。`config.json`、数据库和 `output/` 只在你的电脑上，不进 Git。
团队可选用私有数据仓库共享干净语料和各自的标记。每周五：07:00 拉取并在本地生成周报，上午整理，12:00 上传。

## ✨ What's new in v3.8.1
*v3.8.1 亮点*

> **v3.8.4:** the Control Center's job runner calls an optional `Jobs.on_idle(action)` when its last job (for
> example the ✨ AI Refine queue) ends, so a server that also rebuilds pages on clicks can rebuild once from the
> newest store instead of overwriting a just-refined page. No change for the Starter's own pages.\
> v3.8.4：任务结束时的回调（`Jobs.on_idle`），避免点击触发的页面重建覆盖刚精炼的结果。
>
> **v3.8.3 (fix):** **✨ AI Refine works again and queues.** Since v3.4.0 the server dropped the paper's DOI, so
> the dashboard button ran `--refine=<doi>` and stopped at once. Now each click joins a queue on the radar server
> (up to 20 papers, one after another; a click while the 07:00 run or another job runs waits for it instead of
> "busy"), and the button follows its paper: ⏳ queued #2 → ⏳ refining → ✅ refined (reload) or ❌ with the reason
> and a retry, also after a reload or from another tab. ⏹ Stop empties the queue.\
> v3.8.3 修复：✨ AI Refine 恢复可用，并支持排队（多篇论文依次精炼，按钮显示排队位置与结果）。
>
> **v3.8.2 (hotfix):** the 🤖 AI4IC collection (daily run and `--ai4ic-scan`) no longer stops with
> `KeyError: 'weight'` under the v3.8.1 track format (the ⚡ Mixed-Signal searches now follow the track's
> `enabled` box; a legacy `"weight"` still works). 🎛️ Sizing gains the keyword `sizing` (+3): a longer matched
> phrase such as `circuit sizing` masks it, so nothing counts twice, and sizing papers whose title says only
> "…Sizing" file under 🎛️ Sizing. The 📖 Cite dialog shows the current version.\
> v3.8.2 修复：AI4IC 每日采集在 v3.8.1 新格式下不再报错；🎛️ Sizing 增加关键词 `sizing`（+3）。

1. **🎯 A concise, selective 🤖 AI4IC board (v3.8.1):** each paper now belongs to **one primary track**, the enabled
   track with the most keyword points (ties: more title hits, then track order), like a Weekly Report pillar. The
   dashboard's Tier-2 bar (All AI4IC · 🎛️ Sizing · 📐 Schematic · 🔄 Migration · 🧱 Layout · ⚡ Mixed-Signal)
   filters and counts by that track only, so the track counts add up to All AI4IC; a row shows one track badge and
   the other matched tracks appear only in its expanded details ("🤖 Also matches …"). `ai4ic.max_per_track`
   (default 5) is a **ceiling, never a forced quota**: a paper joins the board only with `min_score` (default 10)
   and at least `min_track_score` (default 4) raw keyword points (track keywords + positive custom keywords; rigour
   points such as SPICE or open code alone never promote an off-topic paper). No borrowing and no padding: a scarce
   track shows only what passes (`2 / max 5`). Every run sends over-cap and below-floor unreviewed candidates back to
   the pool; ✅ / ⭐ / 🗄️ lets the next eligible paper of that same track in, like 🌍 Beyond IEEE. A formal venue
   version found for a board preprint follows the same cap and floors. 🏛️ anchors stay outside the cap (dashboard
   stage 🏛️ Anchors & Pinned). Legacy `per_track_size` / `board_size` settings are read as the cap.\
   每篇 AI4IC 论文只归入一个主方向；每个方向最多 5 篇（上限而非配额），且须达到 `min_score` 与关键词下限，不足时不再借调或补齐。
2. **⚖️ Per-keyword weights (+1 … +5), like the Weekly Report pillars (v3.8.1):** `ai4ic.tracks.<key>` is now
   `{"enabled": true, "keywords": {"transistor sizing": 5, "PVT": 4, …}}`. A track scores the sum of its matched
   keywords (a keyword in the title counts 1.5×; a phrase inside a longer matched one, or a hyphen / space / plural
   variant, counts once). The seed weights are recalibrated: +5 core bullseye, +4 specific method / target,
   +3 mechanism / constraint, +2 supporting term, +1 broad context (never enough alone). A v3.8.0
   `{"weight": W, "keywords": [...]}` track still loads (weight 0 = off, each keyword at its seed weight, else +3).
   `STARTUP.html` Step 6 uses the Step 3 chip editor: click a weight to cycle it (+5 → +1), ⇄ moves a keyword to
   another track, ✕ removes it, ＋ Add with a +5 … +1 picker, an on / off box per track, and at the top
   📏 Max candidates per track, 🎯 Minimum score and 🧭 Keyword floor with a live board preview
   (e.g. `🎛️ 5 · 📐 5 · 🔄 2 · 🧱 4 · ⚡ 3 (19 total ≤ 25 max)`). The AI4IC gate also turns away chemistry papers
   ("synthesizable analogs" of a molecule).\
   各方向关键词可单独设权重（+1 至 +5），第 6 步沿用第 3 步的加权关键词编辑器，并实时预览每个方向可上榜的论文数。

Earlier v3.8.0 highlights: *v3.8.0 亮点：*

1. **⚡ Track 5: Mixed-Signal, Custom-Cell & ULV Synthesis (v3.8.0):** the 🤖 AI4IC board gains a fifth Engineering
   Focus Track, `mixed_signal` (badge **⚡ Mixed-Signal**, weight 5), for AI work on sensor and mixed-signal chips
   where plain RTL + P&R is not enough: mixed-signal / synthesizable AMS co-design (OpenFASoC, synthesizable SAR /
   TDC / digital LDO), transistor-level and custom-cell synthesis (logic-to-layout cells), and ultra-low-voltage /
   near- or sub-threshold library characterization (Liberty Variation Format, non-Gaussian delay and hold-time
   variation, SPICE-accurate timing). `exclude_digital` still drops pure digital work (Verilog / RTL generation and
   its benchmarks, CPUs, RISC-V, GPUs, NoCs, logic synthesis / SAT, SRAM macros, CIM and accelerators); a narrow
   bridge (`ai4ic.ms_bridge`) now lets an AI method on one of those transistor / AMS-grounded problems through.
   While the track is on, extra arXiv and OpenAlex searches and the JSSC / TCAS-I / TVLSI venues feed the pool.\
   🤖 AI4IC 新增第 5 个工程方向 ⚡ 混合信号、定制单元与超低压综合：混合信号 / 可综合模拟协同设计、晶体管级与定制单元综合、
   近阈值 / 亚阈值单元库（LVF）表征。纯数字工作（Verilog / RTL 生成、CPU、RISC-V、GPU、SRAM、存算、加速器）仍被排除。
2. **🧮 5 per track × 5 tracks = 25 board slots (v3.8.0; v3.8.1 makes it a ceiling, see above):** `ai4ic.per_track_size` (default 5) replaces the flat
   `board_size` (10), so one busy track can no longer take the whole board. Each paper fills the slot of its strongest
   track (weight + title bonus; ties go to the track with more free slots) and still shows all its badges; a track
   whose pool runs dry borrows papers that carry its badge. ✅ / ⭐ / 🗄️ frees a slot for that same track.
   `AI4IC_BOARD.html` / `.md` list the board under one heading per track; the dashboard's 🤖 AI4IC bar has a
   ⚡ Mixed-Signal filter; `STARTUP.html` Step 6 edits `per_track_size` (shows "5 per track · 25 total") and the new
   track, with validated numbers. Digests run in batches of at most 10 papers per `claude -p` call (at most 3 calls a
   run; the rest keep 🧮 drafts until the next run). A config with only `board_size` keeps its total, split per track;
   `board_size` above `per_track_size` × active tracks adds flexible slots.\
   看板改为每个方向 5 篇、共 25 篇；每篇论文占其最强方向的名额，报告按方向分组；摘要每次最多 10 篇一批。

Earlier v3.7.1 highlights: *v3.7.1 亮点：*

1. **🤖 AI4IC gets its own report and its own setup step (v3.7.1):** the 🤖 AI4IC board is no longer part of the
   weekly report. `Weekly_Briefings/<week>.md` / `.html` and the Friday synthesis keep your pillars and
   🌍 Beyond IEEE only (no AI4IC section, cite.bib banner or "AI4IC Engineering Highlights"), and the dashboard's
   📅 Weekly Brief bar is All Weekly · P1…PN · 🌍 Beyond IEEE · 📄 Open Weekly Report. AI4IC papers have their own
   Tier-1 view, **🤖 AI4IC**, at the right end of the main bar; its bar gains **📄 Open AI4IC Report**, which opens
   the new standalone **`AI4IC_BOARD.html`** (and `AI4IC_BOARD.md`, both in `output/`). The report holds the
   📈 cite.bib upgrade note, the 🏛️ pinned anchors and the board with track badges, digests, Relations and
   📈 Preprint → Venue lines, and its own ✅ / ⭐ / 🗄️ boxes (synced like every other report). It is rewritten on
   every run, `--sync`, `--ai4ic-scan` / `--ai4ic-refresh` / `--ai4ic-lineage` and mark flag, whenever
   `ai4ic.enabled` is on; `INDEX.md` links it. In `STARTUP.html`, **Step 3 is now 📰 Weekly Report Setup
   (Pillars & Keywords)**, with a one-line link bar to 📚 Watched Venues (Step 1) and ⏰ Friday Report Schedule
   (Step 2), and the AI4IC card moved to a new **Step 6 · 🤖 AI4IC Engineering Side-Board (Optional)**, with a
   status pill (🟢 Active · N board / M pool, or ⚪ Optional (Off)) and a summary of tracks, VIPs, anchors and taste.
   `STARTUP.html#ai4ic` and ⚙️ Tune AI4IC Focus ↗ open Step 6.\
   🤖 AI4IC 不再出现在周报和周五综述中（周报只保留研究方向和 🌍 Beyond IEEE），改为独立报告 `AI4IC_BOARD.html` / `.md`
   （含锚点、看板论文、引用关系和 ✅ / ⭐ / 🗄️ 勾选框），面板 🤖 AI4IC 视图新增 “📄 Open AI4IC Report” 按钮。STARTUP.html
   第 3 步改为“📰 周报设置（方向与关键词）”，AI4IC 设置移至新的第 6 步。

Earlier v3.6.0–v3.7.0 highlights: *v3.6.0–v3.7.0 亮点：*

1. **🎯 AI4IC Engineering Focus Tracks & its own Tier-1 view (v3.6.0):** the 🤖 AI4IC board now ranks papers by
   four engineering tracks, **🎛️ Sizing**, **📐 Schematic**, **🔄 Migration** and **🧱 Layout**
   (`config.json` → `ai4ic.tracks`, generic keyword lists shipped). A matched track adds its weight (0–10) once, +2
   when a keyword is in the title, and tags the paper. Also `ai4ic.custom_keywords` (`[phrase, weight −20…20]`),
   `ai4ic.vip_authors` (+`vip_boost`), `ai4ic.anchors` (DOIs or arXiv ids, pinned as 🏛️ outside the board quota) and
   a separate AI4IC taste model trained by your ✅ / ⭐ / 📌 / 🗄️ marks on AI4IC papers. The dual-key gate (AI
   method AND IC-design task) is unchanged: these settings only rank what passed. `DASHBOARD.html` has a **🤖 AI4IC**
   view after 🔎 Topic Dives (All AI4IC / 🎛️ / 📐 / 🔄 / 🧱 with counts, then the stage bar) and track badges on
   every AI4IC row. `STARTUP.html` Step 3 (Step 6 since v3.7.1) edits tracks, keywords, VIPs and anchors, and **🔄 Save & Refresh AI4IC
   Board** re-ranks at 0 tokens (`--ai4ic-refresh`). `python briefing.py --add 2401.12345 --ai4ic [--cite]` pins a
   paper (bare arXiv ids work; the arXiv API is the fallback when OpenAlex doesn't know a preprint).\
   🤖 AI4IC 看板新增四个工程方向（尺寸优化、原理图、工艺迁移、版图），按权重排序并在面板上显示徽章和筛选；可设自定义关键词、
   VIP 作者、锚点论文（arXiv 号即可）和独立的偏好模型。面板新增 🤖 AI4IC 一级视图，STARTUP.html 第 3 步可一键重新排序。
2. **🧬 AI4IC academic lineage & citation tracking (v3.7.0):** 0 IEEE calls. OpenAlex fills references, cited-by
   counts and "key prior work" for AI4IC papers. When an arXiv preprint you keep (on the board, pinned, ✅ or ⭐)
   is later published at a venue (TCAD, DAC, ICCAD, DATE, NeurIPS, ICLR, ICML …), the radar links the two (store
   first, then one OpenAlex title search per preprint at most every 30 days), shows the venue version on the board
   instead of hiding it, and its digest gets a **📈 Preprint → Venue Delta** bullet (new PDK, post-layout or silicon
   results). A ⭐ preprint with a venue version gets a **📈 Formal venue version available for cite.bib** badge and a
   comment line before its `@misc` entry. A paper citing one of your anchors or ✅ / ⭐ AI4IC papers gets
   **+4 (`cites_ai4ic_anchor`)**, and report cards and dashboard details show its relations ("builds on … in your
   corpus", shared references, key prior work). `python briefing.py --ai4ic-lineage` runs it now; the daily run does
   it automatically.\
   AI4IC 学术谱系：OpenAlex 补全参考文献和被引；你关注的 arXiv 预印本正式发表后自动关联，摘要增加“预印本 → 正式版”差异，
   ⭐ 引用的预印本提示改用正式版 BibTeX；引用你锚点论文的新论文 +4 分，并显示引用关系。

Earlier v3.4.4–v3.5.3 highlights: *v3.4.4–v3.5.3 亮点：*

1. **🔒 Locked core concepts & Sonnet planning for Topic Deep-Dives (v3.4.4):** in `STARTUP.html` Step 4,
   **✨ AI (Sonnet)** concept planning is the default whenever Claude is on (the 🪄 0-token planner runs when AI is
   off, and never silently overwrites an AI plan). Each 🎯 core group has a **🔒 / 🔓** toggle; group 1, the concept
   that defines the topic, is always 🔒 required. A paper must match every 🔒 group and all but one of the others;
   overlapping or plural groups are folded together, generic boosters (cmos, silicon, measured …) are dropped,
   boosters add at most +1 while a core group is missed, and a relevance floor
   (`topic.min_rel` 10, `topic.min_rel_frac` 0.5 × the best score) leaves a slot empty rather than padding it.
   **✏️ Edit / Re-run** replaces the dive (`--replace-topic SLUG`); a new dive with an existing title is saved next to
   it as `<slug>-YYYYMMDD`. `claude.model` and `claude.plan_model` default to `sonnet`.\
   专题深挖默认用 ✨ Sonnet 规划核心概念；每个核心组可 🔒 锁定（第 1 组始终锁定），论文必须命中所有锁定组；相关度下限让名额
   宁缺毋滥；✏️ 编辑重跑会替换原专题。`claude.model` / `plan_model` 默认 `sonnet`。
2. **🤖 AI4IC rolling board (v3.5.0, off by default):** a side board like 🌍 Beyond IEEE for **AI / LLM methods for
   analog & mixed-signal IC design**, never a pillar. It keeps the best `ai4ic.board_size` (10) papers of a rolling
   pool from arXiv, OpenAlex (kept only from the listed `venues`) and your store's own off-pillar papers; a paper needs
   an AI method **and** an IC-design task (`exclude_digital` drops RTL / logic synthesis / SRAM / CIM / accelerator
   work without an analog cue). Each card gets a "System & Workflow Takeaway" (`ai4ic.takeaway_target` says for whom;
   empty = a generic analog-designer workflow). Switch it on in `STARTUP.html` Step 6 (v3.7.1) or `config.json` → `ai4ic`;
   `python briefing.py --ai4ic-scan` refills it now. Unselected, uncited arXiv / non-IEEE AI4IC papers stay out of the
   share database and `peers/<you>.json` unless `ai4ic.share` is true. See [The 🤖 AI4IC board](#the--ai4ic-board).\
   新增 🤖 AI4IC 滚动看板（默认关闭）：收集“用 AI / LLM 做模拟与混合信号 IC 设计”的论文，像 🌍 Beyond IEEE 一样独立于支柱，
   保留最好的 10 篇；未选中、未引用的 arXiv / 非 IEEE 论文默认不进入共享。
3. **🎚️ A 6-point topical floor (v3.4.4):** a non-pinned paper becomes a daily or catch-up candidate only with
   `min_topical` (6) raw keyword points of its own; VIP, taste, coupling, anchor and silicon boosts still rank papers
   but can no longer lift an off-topic paper onto the radar, and a VIP co-author counts only with `vip_min_topical`
   (3) points. Tutorials, corrections, errata, comments and replies (`catch_up.not_a_paper`) are filtered on every
   route; papers you marked or cited are never demoted.\
   论文须自身关键词得分 ≥ 6 才能成为候选，加分项只用于排序；VIP 合作者需 ≥ 3 分；勘误、评论、回复等一律过滤。
4. **🟡 SYNC Claude health & automatic backfill (v3.5.1–v3.5.3):** with `claude.mode` `hybrid` or `full`, a failed
   `claude -p` no longer stops a run: papers keep their 🧮 0-token drafts, and the dashboard's **SYNC** pill turns
   🟡 with **AI CLI missing**, **AI login expired** or **AI call failed** (a usage limit stays quiet and is retried
   after the reset). The weekly report notes the fallback. Once Claude works again (`claude auth login`, then
   `STARTUP.html` → Step 5 → **🔄 Re-test** or `python briefing.py --check-claude`), the fallback drafts are upgraded
   to full digests, at most `digests_per_day_max` a day. Error text is redacted and never stored.\
   Claude 调用失败时保留 🧮 草稿、运行继续，面板 SYNC 显示 🟡（未安装 / 登录过期 / 调用失败；额度用尽不报警）；恢复后
   自动把草稿升级为完整摘要。

Earlier releases below. *以下为早期版本亮点。*

### v3.4.2 and earlier
*v3.4.2 及更早*

1. **🎯 Planned Topic Deep-Dives (v3.4.2):** `STARTUP.html` Step 4 now asks for **① a short Topic Title** and
   **② a Scope paragraph** (plus optional seed DOIs). As you type, **🪄 Plan Concepts (0-Token)** turns the scope
   into three editable chip rows: **🎯 Core concepts** (a paper must match all but one), **🚀 Boosters** (power
   ceiling, seed DOIs and modifiers raise the ranking) and **🚫 Exclude** terms, with local hit counts and a
   🏛️ classic / 🚀 recent pool estimate. **✨ AI Extract Concepts (Haiku; Sonnet since v3.4.4)** does the same with one Claude call
   and handles Chinese or other non-English scopes; titles, keywords and reports are always English. Each dive has
   **✏️ Edit / Re-run**. On the command line: `--topic-title` and `--topic-spec` (JSON); plain `--topic` still works.
   **🗑 Delete** now removes the dive's report files and sends its uncurated papers back to the corpus, and deleting
   or retiring a pillar refreshes the current week's report (finished weeks are never rewritten).   专题深挖改为“标题 + 范围段落”：本地 0-token 规划或 Haiku 提取核心概念、加分项和排除词（可编辑，始终英文）；
   每个专题可 ✏️ 编辑重跑；🗑 删除会清理报告文件和未整理的论文；删除支柱时会刷新本周报告。
2. **🔎 Tidier Topic Dives & a typo guard (v3.4.1):** the dashboard's 🔎 Topic Dives bar is one line: **All Dives**,
   one drop-down with every dive's full question, date and paper count (🏺 retired dives in their own group) and a
   single **📄 Open Topic Report** (the selected dive, or the newest one). In `STARTUP.html` the dive preview shows
   how many papers in your store match each concept and flags a word with **⚠️ 0 local hits — check spelling?**;
   spellings like `lowpower` / `sub threshold` are normalised, and a dive that finds nothing is no longer saved.\
   面板的专题栏合并为一行下拉菜单和一个报告按钮；预览会提示本地 0 命中的拼写错误，找不到论文的专题不再保存为空条目。
3. **🧮 0-token digests with an optional 🔍 Claude audit (v3.4.0):** every paper on your radar now gets a
   structured digest (✅ silicon / ⚠️ simulation verdict, pillar, core innovation, key metrics, suggested focus)
   drafted **on your computer from its abstract, at 0 tokens** (`drafter.py`, pure Python). Pick a mode in
   `STARTUP.html` → Step 5 → 🔑 Optional boosters → **Claude AI** (`config.json` → `claude.mode`):
   - **🧮 0-Token Draft Only:** drafts only; also what you get without the Claude CLI.
   - **🔍 Hybrid Audit:** drafts + one small `claude -p --model haiku` JSON check of only the uncertain / ⚠️ drafts
     and each run's top 3 papers. In our benchmark on 118 IEEE papers this used about 60–85 % fewer tokens than
     Full, and every draft it left alone had the same silicon / simulation verdict as Claude's.
   - **🤖 Full Claude** (this template's default): every new paper digested by Claude, as before.
   - **✨ AI Refine** on a paper in `DASHBOARD.html` (or `python briefing.py --refine DOI`) writes one full Claude
     digest on request; each digest shows where it came from (🧮 draft, 🔍 audited, ✨ refined, 🤖 Claude).
   - `python briefing.py --draft-eval` checks the drafts against your stored Claude digests (0 tokens).\
   每篇论文都会在本机根据摘要**以 0 token 生成结构化摘要**（硅验证/仿真判定、方向、核心创新、关键指标）。在第 5 步 →
   Claude AI 选择模式：🧮 仅本地草稿；🔍 混合审核（只让 Claude haiku 检查不确定的草稿和每次的前 3 篇，我们的测试中省约
   60–85 % token）；🤖 全部由 Claude 撰写（本模板默认）。面板中的 ✨ AI Refine 可按需为单篇论文生成完整的 Claude 摘要。
4. **🧩 `STARTUP.html` in 5 steps (v3.4.0):** Steps 1–3 are the core setup. The old Step 4 is split in two:
   **Step 4 · Topic Deep-Dive & Store Search** (🔎 topic dives with Report / Promote / Retire / Restore / Delete,
   and the ⚡ FTS5 instant search; its header shows e.g. `🔎 2 Active Dives · ⚡ FTS5 Ready`) and
   **Step 5 · Advanced Settings & Boosters** (🔑 IEEE API key, Claude AI mode, taste model, 🖥️ deployment, and a
   one-line summary that links to your venues in Step 1 and your schedule and 🧪 arXiv feed in Step 2).
   `STARTUP.html#topic-dive` opens Step 4, `#c-advanced` opens Step 5.\
   `STARTUP.html` 现在分 5 步：第 1–3 步为核心设置；第 4 步为专题深挖与全文搜索；第 5 步为高级设置与增强（IEEE 密钥、
   Claude 模式、口味模型、部署方式，以及指向第 1 步期刊会议和第 2 步计划的一行链接）。
5. **🔑 Optional boosters you can switch on from the page (v3.3.3):** in `STARTUP.html` → Step 5 (Step 4 before v3.4.0),
   - **IEEE API → 🔑 Set / Update Key:** paste a free key from [developer.ieee.org](https://developer.ieee.org/).
     It is saved on the radar computer only (Windows: your user environment; macOS / Linux: a git-ignored `.env`
     next to `briefing.py`), never in `config.json`, and never shown again: the page only knows whether a key is set.
     **Clear** removes it. "💡 How to get & set" has the terminal commands for a page that isn't connected.
   - **Claude AI:** since v3.4.0 one 3-mode selector (item 1); the v3.3.3 `claude.enabled: false` still means
     🧮 0-Token Draft.
   - **Taste model → 📊 Review Marks in Dashboard:** the taste score (−2…+4) learns from your ✅ / ⭐ / 📌 and 🗄️
     marks; mark a few more papers and the next ▶ Run & Update uses them.\
   第 5 步（v3.4.0 之前为第 4 步）可直接设置 IEEE API 密钥（只保存在本机，页面与 config.json 中都不会出现）、选择 Claude 摘要模式（见第 1 条），并可跳转到面板查看用于口味模型的标记。
6. **⚡ Run & Update in seconds (v3.3.2):** re-scoring a 10,000-paper store takes about 3 s instead of about
   100 s (the same scores, checked paper by paper). **▶ Run & Update Dashboard** is one step that prints its
   progress as it goes, and finishes in about 6 s. A run can be ended with **⏹ Stop / Unlock** in its console, and
   the page unlocks its buttons by itself even when the server briefly stops answering.\
   重新评分 1 万篇论文从约 100 秒降到约 3 秒（结果完全相同）；▶ Run & Update 约 6 秒完成并实时显示进度，可用 ⏹ Stop / Unlock 中止。
7. **🏺 Full pillar life cycle (v3.3.1):** Step 3 lists every pillar with its label, keyword and paper counts and
   **🏺 Retire** / **🗑 Delete** buttons; retired pillars appear under **🏺 Retired / Antique Pillars** with
   **↺ Restore** (its label, keywords and papers come back as the last pillar, then a re-score fills it) and
   **🗑 Drop Antique Tag**. 🗑 Delete removes a pillar without an antique: unreviewed candidates go back to the
   corpus, papers you ✅ / ⭐ / 🏷️ / 📌 stay. Reordering, retiring or deleting keeps every paper with its pillar,
   cached digests included ([details](#retiring-a-pillar-or-a-topic-dive--nothing-is-lost)).
   A disconnected page now says so and offers **🔄 Reconnect**, and Step 5 (Step 4 before v3.4.0) shows how many
   of the 3 boosters are active.\
   第 3 步可直接 🏺 停用、🗑 删除任一方向；停用的方向可 ↺ 恢复或 🗑 去掉标记；重新排序时论文跟随原方向。
8. **📚 Watched Venues in Step 1 (v3.3.0):** `STARTUP.html` → Step 1 shows the journals and conferences the radar
   fetches as cards (📖 Journal + ISSN, or 🎤 Conf + its title pattern), each with a **⭐ Flagship** toggle and
   **✕ Remove** (your papers stay). Add venues from the **📋 Quick-Pick Catalog** (34 IC / ECE venues: RF / mmWave,
   power, digital / EDA, devices, sensors, MEMS, photonics) or look one up by ISSN, title or conference name.
   Before it is added, the radar checks it live with Crossref and OpenAlex (no key) and shows what it found:
   recent papers for a journal; for a conference, the ✅ matched and 🛡️ excluded proceedings titles, so a pattern
   for DAC can't pick up ASP-DAC ([details](#watched-venues)).\
   **第 1 步 · 📚 关注的期刊与会议**：以卡片显示，可设 ⭐ 旗舰、✕ 移除（已有论文保留）；可从 📋 精选目录（34 个 IC / ECE
   期刊会议）添加，或按 ISSN、刊名、会议名查找。添加前通过 Crossref / OpenAlex 实时核对并请你确认。
9. **🟢 SYNC ▾ and 📥 REF EXPO ▾ (v3.3.0):** the dashboard header is shorter. One **SYNC** pill covers the radar
   server, your shared data repo and updates, and turns 🟢 when all of them are in sync (with the age of your last
   repo pull, e.g. `🟢 SYNC 2 d`); its menu holds 💾 Save Marks, the last pull / sync time, each repo's newest
   commit and any new version or PR. **REF EXPO** holds both BibTeX exports. **📚 Switch Radar / Repo ▾** and
   each peer page show when every radar was last updated.\
   面板顶栏更紧凑：**SYNC** 合并了服务器、共享仓库与更新状态，全部同步时显示 🟢；**REF EXPO** 合并了两个 BibTeX 导出。
10. **📅 Your own year boundaries (v3.2.3):** the 🔎 Topic Deep-Dive card has compact inputs for the
   **earliest year** (papers before it are ignored by dives and recalls; blank = all years), the
   **🏛️ classics / 🚀 recent split year** (default 2023) and **how many** of each (default 6 + 8). Step 3 sets the
   **⏪ Weekly Catch-up & Seed earliest year** (`catch_up.since`, default 2025). From a terminal:
   `--min-year 2015 --split-year 2022` for one `--topic` / `--recall` run
   ([details](#catch-up-marks-and-topic-dives-from-the-terminal)).\
   专题深挖卡片可设置最早年份（更早的论文不参与专题和检索，留空 = 不限）、经典 / 近期分界年份和各自篇数；第 3 步可设置
   ⏪ 每周补录与种子的最早年份。命令行可用 `--min-year` / `--split-year` 临时调整。
11. **⚡ One-command install and an environment doctor (v3.2.1):** one line in PowerShell or Terminal installs
   what's missing (Git, Python), clones the radar, asks two optional questions and opens `STARTUP.html`; see
   [One-command install](#one-command-install). `python install.py --doctor` checks your setup and prints the
   exact fix for anything missing.\
   一行命令完成安装：自动安装缺少的 Git / Python、克隆项目、回答两个可选问题并打开 `STARTUP.html`。
   `python install.py --doctor` 检查环境，并给出缺失项的修复命令。
12. **🔔 Updates, auto-clone and a Friday schedule (v3.2.0):**
   - `STARTUP.html` tells you when GitHub has a **new radar version** (🚀 … **⬆️ Update Radar Now**: a
     `git pull`; a ZIP copy is turned into a Git clone and keeps your `config.json`, store and `output/`) and
     when a teammate pushed to your **shared repo** (🔔 … **📥 Pull Updates Now**). The dashboard shows a quiet
     one-line notice too. The check takes a few seconds at most and is cached for 15 minutes; 🔍 Check Updates
     asks again.
   - Type a `remote_url` in Step 2 and **Save**: the repo is cloned next to the radar folder (`../<repo name>`),
     with no `git clone` in a terminal.
   - **⏰ Friday Schedule** (Step 2): 07:00 pulls the shared repo and builds the Friday report locally; 12:00
     uploads the clean corpus and your Friday-morning marks. Both times are adjustable, and **⏰ Save & Apply**
     registers them with Windows Task Scheduler (or your crontab on macOS / Linux).
   - **🏷️ Share my curated tags** (on by default): untick it and your ✅ / ⭐ / 🔬 / pillar overlay
     (`peers/<id>.json`) is removed from the shared repo at the next sync, while clean papers keep syncing.\
   STARTUP.html 会提示 GitHub 上的新版本（⬆️ 一键更新；ZIP 副本会转换为 Git 克隆并保留你的配置、数据库和
   `output/`）以及共享仓库的新提交（📥 一键拉取）。在第 2 步填写 `remote_url` 并保存即自动克隆。**⏰ 周五计划**：
   07:00 拉取并在本地生成周报，12:00 上传干净语料和你周五上午的标记，时间可调，**⏰ Save & Apply** 写入系统计划任务。
   取消勾选 **🏷️ 共享标签** 后，下次同步会从共享仓库删除你的 `peers/<id>.json`，干净论文照常同步。
13. **🧩 A calmer `STARTUP.html` (v3.1.0):** a top **cockpit** groups the status into 🎯 Required Setup
   (`X/3 Ready`), 🤝 Shared Data Repo & Peers and ⚙️ Optional Boosters, next to the daily buttons (▶ Run &
   Update Dashboard, 🔄 Full Sync, 📥 Read / Pull, 📊 Open Dashboard, 💾 Save Config). Below it, setup is
   **4 numbered steps** (5 since v3.4.0) that fold away once they are complete, each with its own buttons. Larger type, and
   long explanations sit behind **💡 How this works**. v3.1.1 fixes phone widths: long paths now wrap. In v3.1.2, long inputs (folder paths, repo URLs, pillar names,
   anchor DOIs, seed words, Topic Dive and Search) wrap and grow as you type, with the label above the box; anchor
   DOIs can be pasted several at once, one per line or comma-separated.\
   更清爽的控制中心：顶部 “驾驶舱” 将状态分为三组，并放置常用按钮；下方是 4 个编号步骤（v3.4.0 起为 5 个），完成后自动折叠，每一步都有
   自己的按钮。字号更大，长说明收进 **💡 How this works**。v3.1.2 起，长输入（路径、仓库地址、方向名、DOI、种子词、查询）会自动换行并随内容增高，可一次粘贴多个 DOI。
14. **🐍 Python 3.8+ (v3.0.9):** the radar now runs on Python 3.8 and every newer version, and this is tested.
   **A correction:** v3.0 to v3.0.8 said "Python 3.11+", but `briefing.py` really needed **3.12**. On Python 3.11
   or older it stopped with a `SyntaxError`. If that happened to you, you don't need a new Python: update this
   folder (`git pull`) and it runs.
   On a Python older than 3.8 (or Python 2), the launchers and `python briefing.py` now say which version they
   found and give the one-line fix, `winget install Python.Python.3.12` (Windows) or `brew install python`
   (macOS).\
   现在支持 Python 3.8 及以上的所有版本（已测试）。**更正：** v3.0 至 v3.0.8 写的是 “Python 3.11+”，实际上
   `briefing.py` 需要 **3.12**，在 Python 3.11 及更低版本上会报 `SyntaxError`。如果你遇到过，无需更换 Python，
   只要更新本项目（`git pull`）即可。若 Python 低于 3.8（或为 Python 2），启动器和
   `python briefing.py` 会显示找到的版本，并给出一行安装命令。
15. **🏺 Retire as Antique (v3.0.8):** retire a pillar or a topic dive without losing anything. Its papers keep a
   🏺 badge with their marks, ⭐, notes and digests, and stay browsable in **🏺 Antiques ▾** and
   **🏺 Past / Antique Dives ▾**. A new pillar with the same number never mixes with them
   ([details](#retiring-a-pillar-or-a-topic-dive--nothing-is-lost)).\
   停用方向或专题而不丢失任何内容：论文保留 🏺 标记、标注、笔记和摘要，随时可在仪表盘中查看。
16. **＋ Add New Pillar (Guided) and 📌 Promote Dive to Weekly Pillar (v3.0.7):** add a research direction
   later in a few clicks. 🪄 plans keywords for the new pillar only, then it is seeded with its first papers;
   your existing pillars and digests stay as they are ([details](#adding-a-pillar-later)).\
   之后可随时用向导新增方向，或把专题直接升级为长期跟踪的方向；已有方向保持不变。
17. **🔎 Topic Deep-Dive in the Control Center (v3.0.6):** the **🔎 Topic Deep-Dive & Local Recall** card runs a
   dive (6 classics + 8 recent papers by default) or a local search with one click, previews how your question is split
   into concept groups, and has a **0-Token Fast Mode**. Dives use your domain preset's wording, and the BioMed
   preset adds PubMed ([details](#catch-up-marks-and-topic-dives-from-the-terminal)).\
   控制中心一键运行专题综述或本地检索，支持 0 token 快速模式，并按领域预设措辞（BioMed 预设加入 PubMed）。
18. **🪄 0-token Auto-Plan (v3.0.5):** keywords, weights and VIP authors planned from your anchors and seed words,
   with no AI call (`--plan-keywords`).\
   不调用 AI，根据锚点论文和种子词自动规划关键词、权重和重点作者。
### The v3.0 foundation (v3.0.2)
*v3.0 基础功能（v3.0.2）*

1. **🖥️ Zero-AI, zero-code Visual Control Center (`STARTUP.html` + `Start_Radar_GUI.cmd` / `.command`):**
   double-click the launcher, configure your pillars, weighted keywords, VIP authors, anchors and the
   deployment mode (💻 Single PC or 🌐 Virtual Mesh LAN) in the browser, then run updates with one click.\
   零 AI、零代码的可视化控制中心：双击启动器，在浏览器中配置方向、加权关键词、重点作者、锚点论文和部署模式
   （单机 / 虚拟局域网），并一键运行更新。
2. **🧭 4 domain cartridges (`presets.py`)**, switched with one click.\
   四种领域预设，一键切换。

   | Preset | Field | Evidence badge |
   |---|---|---|
   | `ic_ece` (default) | 🔬 IC & Solid-State Circuits | ✅ Silicon-Verified vs ⚠️ Simulation-Only |
   | `general_eng` | 🛠️ Robotics, Control & General Engineering | 🛠️ Hardware Tested vs ⚠️ Simulation-Only |
   | `bio_med` | 🧬 Biology, Biomedical & Medicine (PubMed / bioRxiv) | 🧬 Wet-Lab / In-Vivo vs 💻 In-Silico Only |
   | `chem_mat` | 🧪 Chemistry, Materials & ChemE | 🧪 Exp. Synthesized vs 💻 DFT / Sim Only |

   Each preset also brings starter venues and, with the Claude CLI, digests written in the field's own words.\
   每个预设自带起步期刊/会议，配合 Claude CLI 时 AI 摘要也会使用该领域的术语。
3. **🎯 v3.0 hybrid scoring and FTS5 search engine:** SQLite `FTS5` + `bm25()` search in milliseconds,
   OpenAlex lookups batched 40 DOIs per request, bibliographic coupling (`coupling:+3`), and a
   Karpathy-style Naive Bayes **personal taste classifier** (`taste:-2…+4`) that learns from your
   ✅ / ⭐ / 🗄️ clicks automatically.\
   混合打分与全文检索：FTS5 + bm25 毫秒级搜索、OpenAlex 每次批量查询 40 个 DOI、文献耦合加分，以及从你的
   ✅ / ⭐ / 🗄️ 点击中自动学习的朴素贝叶斯**个人口味分类器**。
4. **🔗 Decentralized, federated private data repos:** one click on **✨ Create / Init My Private Repo**
   creates your own private GitHub corpus repo; subscribe to colleagues' corpora with `read_repos` and browse
   their radars read-only in `Peers/DASHBOARD_<peer>.html`.\
   去中心化的私有数据仓库：一键创建你自己的私有 GitHub 论文库；通过 `read_repos` 订阅同事的论文库，并在
   `Peers/DASHBOARD_<peer>.html` 中只读浏览他们的雷达。

> The repository was renamed from `jdong-p/ic-paper-radar`. GitHub redirects old links and clones, so
> existing checkouts keep working (`git remote set-url origin <new URL>` is optional).
>
> 本仓库由 `jdong-p/ic-paper-radar` 更名而来；GitHub 会自动重定向旧链接和旧的克隆地址。

---

## 🚀 Quick Start: one command, then set up visually in `STARTUP.html`
*快速开始：一行命令安装，然后在 `STARTUP.html` 中可视化配置*

The installer (or the manual `git clone` below) gives you a **Git clone**, not a *Download ZIP* copy: a clone
updates with one click (**⬆️ Update Radar Now**) or `git pull`, and the same Git lets your team share one private
paper corpus. Everything after that is buttons in the browser: no `config.json` by hand, no AI agent.

安装脚本（或下面的手动 `git clone`）得到的是 **Git 克隆**而不是 *Download ZIP* 副本：克隆可一键更新（⬆️ Update
Radar Now 或 `git pull`），同样的 Git 也让团队共享同一个私有论文库。之后的一切都在浏览器中点按钮完成。

<a name="one-command-install"></a>
### ⚡ One-command install (Windows PowerShell & macOS / Linux Terminal)
*一行命令安装（Windows PowerShell 与 macOS / Linux 终端）*

**Windows** (PowerShell; open it from the Start menu):

```powershell
irm https://raw.githubusercontent.com/jdong-p/engineer-paper-radar/main/install.ps1 | iex
```

**macOS / Linux** (Terminal):

```bash
curl -fsSL https://raw.githubusercontent.com/jdong-p/engineer-paper-radar/main/install.sh | bash
```

What it does, step by step (nothing else on your computer is changed):

1. Installs **Git** and **Python 3.12** if they're missing (Windows: `winget`; macOS: Homebrew, or the Command
   Line Tools dialog), and makes them usable in the same window right away.
2. Clones the radar into `Documents/engineer-paper-radar` (already there? it runs `git pull`). Another folder:
   set `RADAR_DIR` first (PowerShell `$env:RADAR_DIR = 'D:\radar'`, Terminal `RADAR_DIR=~/radar`).
3. Asks two optional questions: the URL of a **private shared repo** a team invited you to (cloned next to the
   radar as `../<repo name>`), and your **e-mail** for Crossref / OpenAlex. Press Enter to skip either.
4. Opens the Control Center, `STARTUP.html`, in your browser.

Already have the folder? Double-click **`Install_Radar.cmd`** (Windows) or **`Install_Radar.command`** (macOS)
inside it for the same steps. Something wrong? Run the **doctor**: it shows ✔ / ⚠ / ✖ for Python, Git, the
folder, the network and the optional extras, with the exact command that fixes each problem:

```bash
python install.py --doctor        # Windows: py -3 install.py --doctor
```

The Claude CLI and an IEEE API key are **optional**: the free 0-token mode works out of the box.
Want to read the installer before running it? Open
[install.ps1](install.ps1) / [install.sh](install.sh) / [install.py](install.py), or set `RADAR_DRY_RUN=1`
to only print what it would do.

1. 自动安装缺少的 **Git** 和 **Python 3.12**（Windows 用 `winget`，macOS 用 Homebrew 或命令行工具），并在当前窗口立即生效。
2. 将项目克隆到 `Documents/engineer-paper-radar`（已存在则 `git pull`；可用 `RADAR_DIR` 指定其他文件夹）。
3. 询问两个可选问题：团队私有共享仓库的地址（自动克隆到 `../<仓库名>`）和用于 Crossref / OpenAlex 的邮箱，回车即可跳过。
4. 在浏览器中打开控制中心 `STARTUP.html`。

已有项目文件夹？双击其中的 **`Install_Radar.cmd`**（Windows）或 **`Install_Radar.command`**（macOS）。遇到问题时运行
`python install.py --doctor`，它会逐项检查并给出修复命令。Claude CLI 和 IEEE API Key 均为**可选**，免费的 0-Token 模式开箱即用。

**Prefer to do it by hand?** The manual steps below do the same with three `git` / `python` lines.

**想手动安装？** 下面的手动步骤用三行 `git` / `python` 命令完成同样的事。

### Step 1: Install Git and Python, clone, launch (manual alternative)
*第一步：安装 Git 和 Python，克隆，启动（手动方式）*

Skip this if the one-command install above worked: it already did all of Step 1.

如果上面的一行命令安装已成功，可跳过本步。

**Windows (PowerShell):**

```powershell
# 1. Check what you have; install what's missing, then open a NEW PowerShell window
git --version
py -3 --version
winget install --id Git.Git -e
winget install --id Python.Python.3.12 -e

# 2. Clone the radar (and, if a team invited you, its private data repo right next to it)
cd $HOME\Documents
git clone https://github.com/jdong-p/engineer-paper-radar.git
git clone https://github.com/<owner>/<private-data-repo>.git ic-paper-radar-data

# 3. Launch the Control Center (STARTUP.html opens in your browser)
cd engineer-paper-radar
py -3 briefing.py --gui
```

**macOS / Linux (Terminal):**

```bash
# 1. Check what you have; install what's missing
git --version
python3 --version
brew install git python          # macOS (Homebrew); Linux: sudo apt install git python3

# 2. Clone the radar (and, if a team invited you, its private data repo right next to it)
cd ~/Documents
git clone https://github.com/jdong-p/engineer-paper-radar.git
git clone https://github.com/<owner>/<private-data-repo>.git ic-paper-radar-data

# 3. Launch the Control Center (STARTUP.html opens in your browser)
cd engineer-paper-radar
python3 briefing.py --gui
```

- **The private data repo is optional.** Skip that line if nobody invited you. Replace
  `<owner>/<private-data-repo>` with the repo you were invited to (you need **write** access; with read
  access, add it later in Step 2 → 📚 Shared repos to read). Keep the folder name `ic-paper-radar-data`:
  the radar finds a clone in that sibling folder by itself. **Easier:** skip the line, paste the repo's URL in
  `STARTUP.html` → Step 2 → `remote_url` and click **💾 Save**: it is cloned next to the radar as
  `../<repo name>` for you. Git asks you to sign in to GitHub once (Windows
  opens a browser; on macOS / Linux run `gh auth login` first).\
  **私有数据仓库是可选的**：没人邀请你就跳过这一行。把 `<owner>/<private-data-repo>` 换成你被邀请的仓库（需要**写**
  权限；只有读权限时，之后在第 2 步 → 📚 Shared repos to read 中添加）。保持文件夹名 `ic-paper-radar-data`，雷达会
  自动找到这个同级文件夹中的克隆。更简单：跳过这一行，在 STARTUP.html 第 2 步填写 `remote_url` 并保存，会自动克隆到 `../<仓库名>`。Git 会要求登录 GitHub 一次（Windows 会打开浏览器；macOS / Linux 请先运行
  `gh auth login`）。
- **Next time**, start it the same way, or double-click **`Start_Radar_GUI.cmd`** (Windows) /
  **`Start_Radar_GUI.command`** (macOS; the first time, right-click → Open). Keep its window open while you
  use the page: it is a small server on `http://127.0.0.1:18766` (this computer only).\
  **以后**用同样的命令启动，或双击 **`Start_Radar_GUI.cmd`**（Windows）/ **`Start_Radar_GUI.command`**（macOS，
  首次需右键 → 打开）。使用期间请保持该窗口打开：它是只在本机 `127.0.0.1` 上运行的小服务器。
- **Update** any time: `STARTUP.html` shows **🚀 New Radar Version Available** when GitHub has one, and
  **⬆️ Update Radar Now** pulls it; or run `git pull` in the `engineer-paper-radar` folder. Your settings, store
  and `output/` are not in Git, so an update never touches them.\
  **更新**：有新版本时 `STARTUP.html` 会显示 🚀 提示，点 **⬆️ Update Radar Now** 即可；也可运行 `git pull`。你的设置、
  数据库和 `output/` 不在 Git 中，不会被改动。
- Python **3.8 or newer** works. If yours is older (or missing), the launcher and `briefing.py` say which
  version they found and show the one-line install command.\
  支持 Python **3.8 及以上**；版本过旧或未安装时，启动器和 `briefing.py` 会显示找到的版本和一行安装命令。

### Step 2: Work through the 6 steps in `STARTUP.html`
*第二步：在 `STARTUP.html` 中完成 6 个步骤*

At the top, the **cockpit** shows **🎯 Required Setup** (`X/3 Ready`: 📚 Paper Store, 🧭 Pillars,
✉️ Contact Email), **🤝 Shared Data Repo & Peers**, and **⚙️ Optional Boosters** (IEEE API, Claude AI, Taste
Model: missing ones are fine, the radar runs in 0-token mode). Click a status pill to jump to the step that
sets it. Below, six numbered steps (1–3 core setup, 4–6 optional) open by themselves while they still need you, and fold into one line with
**✅ Complete** when they are done (**⊞ Expand All** opens them all).

页面顶部的 **驾驶舱** 显示 **🎯 必需设置**（`X/3 Ready`：论文库、方向、联系邮箱）、**🤝 共享数据仓库与同伴** 和
**⚙️ 可选增强**（IEEE API、Claude AI、口味模型：缺少也没关系，雷达以 0 token 模式运行）。点击状态标签可跳到对应步骤。
下方的六个编号步骤（1–3 为核心设置，4–6 可选）在需要你处理时自动展开，完成后折叠为一行并显示 **✅ Complete**。

1. **Step 1 · Basic Profile & Discipline Preset (required):** type your **✉️ Contact E-mail** (Crossref and
   OpenAlex answer faster with it) and **💾 Save Step 1**; then click **Apply** on your discipline: 🔬 IC &
   Solid-State Circuits, 🧬 Biology, Biomedical & Medicine, 🧪 Chemistry, Materials & ChemE, or 🛠️ Robotics,
   Control & General Engineering. Below it, **📚 Watched Venues** lists the journals and conferences the radar
   fetches; add your field's venues there ([Watched venues](#watched-venues)).\
   **第 1 步 · 基本信息与学科预设（必需）**：填写 **✉️ 联系邮箱** 并点 **💾 Save Step 1**，然后在你的学科卡片上点 **Apply**。
2. **Step 2 · Private Shared Repo & Team Sync (recommended for teams):** paste a team repo's URL in
   `remote_url` and **💾 Save**: it is cloned next to the radar (`../<repo name>`). Then
   **📥 Read / Pull Shared Repos** loads every paper; **📦 Clone / Init** creates your own private repo instead
   (**✨ Create / Init My Private Repo**). **🔄 Full Sync with Primary Repo** pulls and pushes.
   **🏷️ Share my curated tags & peer radar** (on by default) decides whether your ✅ / ⭐ / 🔬 / pillars go to the
   repo as `peers/<you>.json`; your 🏷️ text notes go only while "share my 🏷️ notes" is also ticked.
   **⏰ Friday Schedule** sets the two Friday times (07:00 local update & pull, 12:00 upload) and
   **⏰ Save & Apply** registers them with your OS. Solo use works without any repo.\
   **第 2 步 · 私有共享仓库与团队同步（推荐团队使用）**：在 `remote_url` 填写团队仓库地址并保存即自动克隆到
   `../<仓库名>`；**📥 Read / Pull** 载入全部论文；**📦 Clone / Init** 可创建自己的私有仓库。**🏷️ 共享标签**（默认开启）
   决定是否把你的标记写入 `peers/<你>.json`。**⏰ 周五计划** 设置周五两个时间（07:00 本地更新并拉取、12:00 上传），
   **⏰ Save & Apply** 写入系统计划任务。单人使用无需任何仓库。
3. **Step 3 · 📰 Weekly Report Setup (Pillars & Keywords) (required):** everything that shapes the weekly
   report (a link bar at the top jumps to 📚 Watched Venues in Step 1 and ⏰ Friday Report Schedule in Step 2). Name 1–9 pillars (a pillar is one
   research direction, e.g. "Pipelined & Ring-Amp ADCs"), add **2–5 anchor DOIs** (papers you love) and a few
   **rough seed words** per pillar, click **🪄 Auto-Plan Keywords, Weights & VIPs (from Anchors + Seeds)**,
   review the preview and **✅ Apply Selected to My Config**. **＋ Add New Pillar (Guided)** adds one more
   later. Every keyword stays editable under **🎛️ Fine-tune keywords & weights per pillar** (click a weight to
   change it).\
   **第 3 步 · 📰 周报设置（方向与关键词，必需）**：命名方向、添加 2–5 篇锚点论文 DOI 和几个粗略的种子词，点击
   **🪄 Auto-Plan**，在预览中勾选后点 **✅ Apply Selected to My Config**。所有关键词都可在 **🎛️ Fine-tune** 中修改。
4. **Step 4 · Topic Deep-Dive & Store Search (optional):** 🔎 Topic Deep-Dive & Local Recall (a query, year and
   count controls, `0-Token Fast Mode`, and your existing dives with Report / Promote / Retire / Restore / Delete)
   and **🔎 Search the store** (SQLite FTS5, results while you type).\
   **第 4 步 · 专题深挖与全文搜索（可选）**：专题综述与本地检索（已有专题可报告、提升为方向、停用、恢复、删除）以及 FTS5 全文搜索。
5. **Step 5 · Advanced Settings & Boosters (optional):** 🔑 Optional boosters (🔑 Set / Update IEEE API Key,
   the **Claude AI** digest mode 🧮 / 🔍 / 🤖, the taste model), 🖥️ Deployment (💻 Single PC / Standalone or
   🌐 Virtual Mesh LAN Hub), and one line linking to your venues (Step 1) and schedule (Step 2).\
   **第 5 步 · 高级设置与增强（可选）**：IEEE 密钥、Claude 摘要模式、口味模型、部署方式，以及指向期刊会议（第 1 步）和计划（第 2 步）的链接。
6. **Step 6 · 🤖 AI4IC Engineering Side-Board (optional, v3.7.1):** the [🤖 AI4IC board](#the--ai4ic-board) switch,
   five Engineering Focus Tracks (v3.8.0: ⚡ Mixed-Signal added; v3.8.1: +1 … +5 keyword chips, ⇄ between tracks,
   on / off), 📏 max candidates per track (5), 🎯 minimum score (10) and 🧭 keyword floor (4) with a live board
   preview, custom keywords, VIPs, anchors, takeaway target, arXiv categories and **🔄 Save & Refresh AI4IC Board**. Its pill reads 🟢 Active · N board / M pool or ⚪ Optional (Off).\
   **第 6 步 · 🤖 AI4IC 工程侧板（可选）**：AI4IC 开关、五个工程方向（关键词权重 +1 至 +5，每个方向最多 5 篇）、最低分与关键词下限（实时预览）、自定义关键词、VIP、锚点和一键重新排序。

**🎯 How keyword weights work (min_score = 5).** A paper becomes a candidate when the weights of the keywords
in its title, abstract and index terms add up to `min_score`:

**🎯 关键词权重说明（min_score = 5）**：论文标题、摘要和索引词中命中的关键词权重之和达到 `min_score` 时，论文成为候选。

| Weight | Meaning | Examples |
|---|---|---|
| **+5** | Core target phrase: one hit alone passes `min_score`<br>核心目标短语：命中一次即可达到 `min_score` | `ring amplifier`, `noise-shaping SAR` |
| **+4** | Specific topology or acronym (rare in the store, frequent in your field)<br>特定结构或缩写 | `MDAC`, `NTF`, `residue amplifier` |
| **+3** | Key mechanism, or a metric regex (`re:…`)<br>关键机制或指标正则 | `comparator`, `re:fJ-energy` |
| **+2** | Supporting circuit or method term<br>辅助电路或方法术语 | `gain error`, `calibration scheme` |
| **+1** | Broad context word: never passes `min_score` alone<br>宽泛的上下文词，单独永远达不到 `min_score` | `low power`, `sensor`, `CMOS` |

The planner reads only your own paper store (and OpenAlex for anchors it lacks). It weights each term by how
much more often it appears in your seed papers than in the whole store, caps terms that are common anyway, and
checks that the full set doesn't flood your radar: words found in more than 5 % of the store stay at +1.

规划器只读取你自己的论文库（以及 OpenAlex 上你的库中没有的锚点论文）。它按一个词在种子论文中比在整个库中常见多少来定权重，
对本来就常见的词设上限，并检查整套关键词不会让雷达被大量论文淹没：出现在 5 % 以上论文中的词最多 +1。

Every change stays on the page until you click **💾 Save Config** (only the settings you changed are written;
the previous file is backed up in `output/_system/config.backup.json`). The run buttons save for you too.

页面上的修改在点击 **💾 Save Config** 后写入 `config.json`（只写入改动的设置，旧文件备份在
`output/_system/config.backup.json`）。运行按钮也会自动保存。

### Step 3: Click `▶ Run & Update Dashboard`
*第三步：点击 `▶ Run & Update Dashboard`*

Click the green **▶ Run & Update Dashboard** in the cockpit (also at the end of Step 3 and in the bar at the
bottom). It saves your settings, scores every paper in your store against your pillars, fills each pillar with
its best papers, and rebuilds **`DASHBOARD.html`**. The output streams into the page; then click
**📊 Open Dashboard ↗**.

点击驾驶舱中绿色的 **▶ Run & Update Dashboard**（第 3 步末尾和页面底部栏中也有）：它会保存设置、按你的方向给全部论文打分、
为每个方向挑选最佳论文，并重建 **`DASHBOARD.html`**。运行输出会实时显示在页面上；完成后点击 **📊 Open Dashboard ↗**。

The cockpit's other buttons work any time:

驾驶舱中的其他按钮随时可用：

- **🔄 Full Sync (Pull + Push):** applies your dashboard marks, then syncs and pushes your corpus.\
  应用面板上的标记，然后同步并推送你的论文库。
- **📥 Read / Pull Shared Repos:** reads your data repo and every repo you subscribe to (never pushes).\
  拉取你的数据仓库和你订阅的所有仓库（从不推送）。
- **🌐 Fetch New Papers Now:** collects the latest papers from every venue and updates this week's report.\
  抓取所有期刊/会议的最新论文，并更新本周报告。
- **🔍 Check Updates:** asks GitHub for a new radar version and your shared repos for new commits. The page also
  checks by itself after it loads (cached 15 minutes; a slow or offline network never holds it up) and shows
  **🚀 New Radar Version Available → ⬆️ Update Radar Now** or **🔔 Shared Repo Update Available →
  📥 Pull Updates Now** at the top.\
  检查 GitHub 上的新版本和共享仓库的新提交；页面加载后也会自动检查，并在顶部显示 🚀 / 🔔 提示与一键按钮。

Only one run happens at a time: a button pressed while another run is going (a scheduled task, a second
window, a double click) starts nothing and shows that run's output instead.

同一时间只运行一个任务：其他任务运行时按下按钮不会重复启动，而是显示正在运行的任务输出。

`STARTUP.html` is rewritten with the dashboard on every run, and **⚙️ Setup & Manage** in the dashboard's
header opens it. Opened as a plain file (without the launcher) it still shows everything and lets you edit:
**💾 Save** then downloads a new `config.json` to put in this folder, and each button shows its command.

每次运行都会与面板一起重写 `STARTUP.html`，面板顶部的 **⚙️ Setup & Manage** 可以打开它。直接以文件方式打开
（不经启动器）时也能查看和编辑：保存会下载新的 `config.json`，按钮会显示对应的命令。

### Where the papers come from
*论文从哪里来*

The radar keeps every paper it has seen in `paper_store.sqlite` (in this folder; not in the repository).
An empty store shows a `[TIP]` on the dashboard. Pick one:

雷达把见过的所有论文存放在本目录的 `paper_store.sqlite` 中（不在仓库里）。数据库为空时面板会显示 `[TIP]`。
任选一种方式：

- **A. Request the pre-built IC database (instant start):** **[open a GitHub Issue](../../issues/new?title=Database%20request)**
  titled "Database request" (say briefly who you are, e.g. your university), and the author sends you
  `paper_store.sqlite` privately. Drop it next to `briefing.py`. Don't post your e-mail address in the issue
  (issues are public); the author replies there with a way to send the file.\
  **A. 索取预建的 IC 数据库（立即可用）**：在本仓库新建标题为 "Database request" 的 Issue（简单说明身份，例如所在
  学校），作者会私下发送 `paper_store.sqlite`，放到 `briefing.py` 同一目录即可。请不要在 Issue 中公开填写邮箱。
- **B. Build your own:** click **🌐 Fetch New Papers Now** (and come back to it, or schedule it). Each run
  adds the latest papers from all venues (Crossref + OpenAlex, free); with a free IEEE API key it also
  back-fills older months, so the store reaches 2024 within a few weeks.\
  **B. 自己建库**：点击 **🌐 Fetch New Papers Now**（可定期再点或设为定时任务）。每次运行都会抓取所有期刊/会议的
  新论文；设置免费 IEEE API key 后还会回填历史论文，几周内即可覆盖 2024 年以来的论文。
- **C. Read a collaborator's data repo:** see Step 2, item 4.\
  **C. 读取协作者的数据仓库**：见第二步第 4 项。

The pre-built database holds **2,500+ IC papers**, mostly published 2024 – 2026, about 90 % with abstracts:
TCAS-I (524), IEEE Sensors Letters (462), JSSC (447), ISSCC (359), TCAS-II (301), VLSI (262), CICC (179),
SSC-L (29), ESSERC and a few Nature / Science papers, with reference lists, citation counts and
conference ↔ journal links. About 50 papers carry a cached AI digest. All personal curation has been
reset, so your own pillars decide everything. It is shared privately for personal study: please don't
republish it.

预建数据库包含 2,500+ 篇 IC 论文（主要为 2024–2026 年，约 90 % 含摘要），附参考文献、被引次数和会议↔期刊关联；
约 50 篇带有缓存的 AI 摘要。所有个人标记均已清除，完全由你自己的方向决定排序。数据库仅供个人学习使用，请勿二次发布。

> Prefer a terminal, an AI assistant, or unattended daily runs? Everything above also works from the command
> line: see [⚙️ Optional: Command-Line (CLI) & Unattended Scheduling](#cli) below.
>
> 喜欢命令行、AI 助手或无人值守的定时运行？以上所有操作也都可以用命令行完成，见下方的"可选：命令行与定时运行"。

### Watched venues
*关注的期刊与会议*

`STARTUP.html` → Step 1 → **📚 Watched Venues** edits `config.json` → `venues` and `catch_up.flagship_venues`.

- **Cards:** short code, full title, **📖 Journal · ISSN** or **🎤 Conf** with its `container_regex` (the
  proceedings title must match it), **⭐ Flagship** (ranks higher in the weekly ⏪ catch-up) and **✕ Remove**.
  Removing a venue only stops future fetching and back-filling: its papers, marks and notes stay in your store.
- **📋 Quick-Pick Catalog:** 34 venues with checked ISSNs and strict title patterns, by field: solid-state
  (JSSC, SSC-L, TCAS-I/II, JETCAS, ISSCC, VLSI, CICC, ESSERC, A-SSCC, ISCAS), RF / mmWave (TMTT, MWTL, RFIC, IMS),
  power (TPEL, JESTPE, APEC), digital / EDA (TVLSI, TCAD, DAC, ICCAD), devices / sensors / MEMS (EDL, TED, IEDM,
  IEEE Sensors J. / Letters / Conference, JMEMS), and JLT, TBioCAS, TBME, TIM, Nature Electronics.
- **🔍 Custom venue:** an ISSN, a journal title or a conference name, an optional short code and, for a
  conference, an optional pattern (**🪄 Suggest regex** writes one from the name).
- **Confirmation:** every addition is first checked live with Crossref and OpenAlex (no API key, 5–30 s).
  A journal shows its official title, publisher, print / electronic ISSN, work count and 3 recent papers (plus
  other matches for a title search). A conference shows the **✅ matched** and **🛡️ excluded lookalike**
  proceedings titles and 3 recent matching papers; edit the pattern and **🔁 Re-test** until only the right
  conference matches, then **✅ Confirm & Add Venue**.
- **Safety:** a pattern must compile, be at most 200 characters, contain no nested repetition like `(a+)+`, and
  be specific. `.*`, `.+`, `IEEE`, a bare year or one generic word (`Circuits`) is refused, because it would
  pull in unrelated proceedings.
- **Fetching:** an IEEE venue added here works without a looked-up IEEE `publication_number`. The IEEE API is asked
  by the journal's ISSN or the conference title, and Crossref by ISSN or by proceedings title with the venue's
  DOI prefixes (`doi_prefix`, e.g. DAC's ACM volumes under 10.1145).

`STARTUP.html` 第 1 步的 **📚 关注的期刊与会议** 编辑 `config.json` 的 `venues` 与 `catch_up.flagship_venues`：卡片显示
简称、全称、ISSN 或会议标题匹配规则，可设 ⭐ 旗舰（每周补录中排名更高）或 ✕ 移除（只停止以后的抓取，已有论文保留）。
可从 📋 精选目录添加，也可按 ISSN、刊名或会议名查找；每次添加前都会通过 Crossref / OpenAlex 实时核对，显示近期论文、
✅ 匹配和 🛡️ 被排除的相似会议名称，确认后才加入。过宽（`.*`、`IEEE`、年份、单个通用词）或可能卡死的规则会被拒绝。

---

## Features
*功能*

- **Zero dependencies:** Python **3.8+** standard library only. No `pip install`.\
  **零依赖**：只需 Python 3.8+ 标准库，无需 `pip install`。
- **Runs anywhere:** Windows, macOS and Linux. Everything is written to `./output`.\
  **跨平台**：支持 Windows、macOS 和 Linux，所有输出写入 `./output`。
- **Visual Control Center (`output/STARTUP.html`):** setup, runs and syncing with buttons (see Quick Start).\
  **可视化控制中心**：用按钮完成配置、运行和同步（见快速开始）。
- **Interactive `output/DASHBOARD.html`:** three bars (view → pillar or topic → curation stage), search
  titles, authors, numbers (`nW`, `ENOB`, `fs`) and your own notes, read abstracts and digests, click
  ✅ Select / ⭐ Cite / 🗄️ Archive, and type a 🏷️ Tech note per paper.\
  **交互式面板**：三层导航（视图 → 方向或专题 → 整理状态），搜索标题、作者、数字和你的笔记，查看摘要，标记
  ✅ 选中 / ⭐ 引用 / 🗄️ 归档，并为每篇论文写一条 🏷️ 技术笔记。
- **BibTeX export:** `output/cite.bib` (⭐ papers, for Overleaf) and `output/selected_pool.bib` (✅ + ⭐),
  rewritten on every run and downloadable from the dashboard.\
  **自动导出 BibTeX**：每次运行都会重写，也可在面板中下载。
- **Weekly reports:** `output/Weekly_Briefings/<YYYY-Www>.md` with a ranked table, a citation map and
  (optionally) an AI synthesis.\
  **每周报告**：包含排序表、引用关系图和（可选的）AI 综述。
- **Lineage tracking:** links a journal paper to the ISSCC / VLSI / CICC / ESSERC paper it extends (📈), so
  you can see what the journal version adds.\
  **会议→期刊演进**：把期刊论文与其扩展自的会议论文关联起来（📈）。
- **Topic deep-dives:** the classics (by citations) and recent work on any topic, from STARTUP.html or the
  terminal, with or without AI (see below).\
  **专题综述**：收集任意主题的经典论文与近期进展，可在 STARTUP.html 或命令行中运行，有无 AI 均可（见下文）。
- **Grow and retire pillars:** add a pillar with a guided wizard, promote a topic dive to a pillar, and 🏺 retire
  a pillar or a dive with all its history kept.\
  **方向的增减**：向导新增方向、把专题升级为方向，以及 🏺 停用方向或专题并保留全部历史。
- **Evidence badges:** measured-silicon (or wet-lab, synthesized, hardware-tested) papers get a badge and a
  small bonus; simulation-only papers are flagged.\
  **验证标记**：有实测（流片、湿实验、合成、硬件测试）的论文获得标记和少量加分；仅仿真的论文会被标出。
- **Free data sources:** Crossref and OpenAlex (no key). A free IEEE API key and the Claude Code CLI are
  optional extras.\
  **免费数据源**：使用 Crossref 和 OpenAlex（无需 key）；免费 IEEE API key 和 Claude Code CLI 为可选项。

### The default IC / ECE preset
*默认 IC / ECE 预设*

With the default `ic_ece` preset, the radar follows the IEEE solid-state-circuits venues (JSSC, ISSCC, VLSI,
CICC, ESSERC, TCAS-I/II, SSC-L, TBioCAS, Sensors Letters) and, optionally, Nature / Science. It scores every
paper against **your research pillars**, writes a weekly report, and builds an interactive dashboard.

默认的 `ic_ece` 预设跟踪 IEEE 固态电路领域的主要会议和期刊（JSSC、ISSCC、VLSI、CICC、ESSERC、TCAS-I/II、SSC-L、
TBioCAS、Sensors Letters），并可选跟踪 Nature / Science。它按照**你的研究方向**（pillars）给每篇论文打分，
生成每周报告，并输出一个可交互的面板。

### v3.0 at a glance
*v3.0 概览*

- **🔎 Instant full-text search:** an SQLite FTS5 index (bm25: title ×5, your 🏷️ notes ×3, index terms,
  authors, abstract) powers the Control Center's **🔎 Search the store** box and the CLI's `--recall` /
  `--topic`. It is built once, in a second, and kept in sync automatically. Shared database files stay
  exactly as before.
- **⚡ Fewer API calls:** OpenAlex lookups go 40 DOIs per request. Feeds are fetched with `ETag` /
  `Last-Modified`, so an unchanged feed answers `304 Not Modified`.
- **🎯 Smarter scores** (each shown in a paper's hits; `config.json` → `scoring`):
  - `title_boost` (keywords in the title count 1.5×);
  - `coupling:+3` (the paper builds on the same references as your 🏛️ / 📌 / ✅ / ⭐ papers);
  - `taste:-2…+4`, a small classifier that learns from your own ✅ / ⭐ and 🗄️ marks. You need 8 ✅ / ⭐ / 📌;
    if you archive few papers, papers you left unmarked in finalized weeks count as half a 🗄️ each. The idea
    comes from Karpathy's arxiv-sanity-lite, done in plain Python.
- **🧭 Other fields:** the domain preset (`"domain_preset"`: `ic_ece`, `bio_med`, `chem_mat`, `general_eng`)
  sets the evidence badge and can load starter venues. With the Claude CLI, the AI digests and the weekly
  synthesis switch to the field's wording too (e.g. 💡 Biological / Translational Takeaway); IC digests stay
  exactly as before. A venue with `"source": "pubmed"` (`"query"`: a PubMed search term) or
  `"source": "biorxiv"` / `"medrxiv"` (`"categories"`) is fetched from those free APIs.
- **🖥️ Deployment** (the **🖥️ Deployment** card):
  - 💻 Single PC (127.0.0.1 only, the default);
  - 🌐 Virtual Mesh LAN: a mini-PC hub on your LAN / Tailscale (`"deployment": "mesh_lan"`). The Control
    Center server also listens on the private IPs in `sync_server.hosts`, behind its per-launch key; the
    links are in `output/_system/gui_link.txt`, and the card shows copyable Task Scheduler commands.

  (There is also a third card. Click it at your own risk. ☕)

v3.0 新增：FTS5 全文检索、更少的 API 调用、更智能的打分（标题加权、文献耦合、个人口味）、多领域预设，以及单机 /
虚拟局域网两种部署方式。

---

## Using the dashboard
*使用面板*

### Three bars
*三层导航*

1. **Views (top bar):** All · 📋 Candidate · ✅ Selected · ⭐ To Cite · **📅 Weekly Brief** ·
   **🔎 Topic Dives** · 📁 More Views (🔬 Silicon-Verified Only · 🏛️ Anchors & Pinned · 📈 Journal
   Extensions · 🗄️ Archived · ⚙️ Customize views).
2. **Inside 📅 Weekly Brief:** All Weekly · one pill per pillar · 🌍 Beyond IEEE · 🏺 Antiques ▾ (once a pillar
   is retired) · ＋ Add Pillar ↗, plus **📄 Open Weekly Report** (the latest week, with a week selector once
   there are several).
   **Inside 🔎 Topic Dives:** All dives · one pill per active dive · 🏺 Past / Antique Dives ▾ (once a dive is
   retired) · 📄 Open Topic Report · ＋ New Topic Dive ↗.
3. **Curation stage, under either:** All (everything but 🗄️ Archived) · 📋 Candidate · ✅ Selected ·
   ⭐ Cite · 📁 More (🏛️ Anchors & Pinned · 🗄️ Archived). The counts follow the pill above, and the stage
   stays set while you switch pillars (e.g. 📋 Candidate across Pillar 1 → 2 → 3).

第一层选视图；在 📅 Weekly Brief 里第二层按方向或 🌍 Beyond IEEE 筛选，在 🔎 Topic Dives 里按专题筛选；
第三层按整理状态筛选，切换方向时保持不变。拖动按钮或用 ⚙️ Customize views 调整顺序。

### Short pillar labels and the phone layout
*短标签与手机布局*

- **Short labels:** each pillar gets a short label such as `P1 · SAR ADC`. It is used on the 📅 Weekly Brief
  pillar buttons (full name on hover), as a pill in the Pillar column (`🌍 Beyond` for Beyond IEEE), and, on a
  touchscreen with a pillar selected, as a `📌 Pillar 1: …` line above the list. Set your own in `config.json`
  (`"pillar_short": ["SAR ADC", "PLL"]`, same order as `pillars`); a pillar without one gets the first 1–2 key
  words of its name (`All-Digital PLLs & Clock Generation` → `P2 · All-Digital PLLs`).
- **Phone (≤ 768 px; wider screens are unchanged):** each paper is a card (date · venue · score · Si · pillar,
  then the full-width title, note and key numbers, and 38 px ✅ Select / ⭐ Cite / 🗄️ Archive buttons); a
  `Sort: Date | Score | Venue` row replaces the table header; the header and the three bars swipe sideways;
  the `.bib` downloads, 🏷️ Tags and ◐ fold behind `⋯`; inputs use 16 px so iOS Safari doesn't zoom. Open
  `output/DASHBOARD.html` on the phone, or use Add to Home Screen.

每个方向有短标签（如 `P1 · SAR ADC`），可在 `config.json` 的 `pillar_short` 中设置，未设置时取名称的前 1–2 个关键词。

手机上（≤ 768 px）论文显示为卡片，按钮 38 px，顶部栏和三层导航可左右滑动，次要按钮收进 `⋯`；电脑上布局不变。

### Curation
*整理论文*

On the dashboard, click ✅ Select / ⭐ Cite / 🗄️ Archive. Clicks are kept in your browser; **SYNC ▾ →
💾 Save Marks** downloads `curation_marks.json` (to your Downloads folder), and the next run (any button in
`STARTUP.html`) applies it. **📥 REF EXPO ▾** exports your ⭐ papers (`cite.bib`) or ✅ + ⭐ (`selected_pool.bib`).

**🟢 SYNC ▾** in the header sums up three things: the radar server (live, or 🟡 offline with N clicks
queued), your shared data repo (when you last pulled or synced it and each repo's newest commit; 🟡 after
8 days) and updates (a new radar version, new shared commits, pull requests). It turns 🟢 when all of them are
in sync and shows how long ago you last pulled the repo.

顶栏的 **SYNC ▾** 汇总服务器、共享数据仓库（上次拉取 / 同步时间、各仓库最新提交）与更新状态，全部同步时显示 🟢。

在面板上点击按钮标记论文；点 **💾 Save Marks** 下载 `curation_marks.json`，下次运行（`STARTUP.html` 中任一按钮）时写入数据库。

**🏷️ Tech note:** expand a paper and type one short phrase in the **🏷️ Tech note** field below the
🔬 Silicon line (the key technique or takeaway, e.g. "split CDAC + kT/C cancellation"). Enter or leaving
the field saves it; Esc restores the old text. It's kept in your browser like a click, shows as a 🏷️ badge
under the title, and the search box finds it. 💾 Save Marks writes it into `curation_marks.json` next to the
marks, and the next run stores it in the database and in `MASTER_TABLE.md` (Key Numbers:
`🏷️ **note** · …`). One line, at most 200 characters; an empty note clears it.

**🏷️ 技术笔记**：展开论文，在 🔬 Silicon 下方的 **🏷️ Tech note** 输入一句话（回车或离开输入框即保存，Esc 撤销）；
💾 Save Marks 后，下次运行时写入数据库和 `MASTER_TABLE.md`。最多 200 字符，留空即清除。

```json
{"marks": {"10.1109/jssc.2026.1234567": "selected+cite"},
 "notes": {"10.1109/jssc.2026.1234567": "split CDAC + kT/C cancellation"}}
```

### Catch-up: older papers join your radar
*补录：旧论文进入雷达*

- **What it does:** papers already in the store (status `archive`) that were published since
  `catch_up.since` (2025-01-01) never appeared as "new", so no report showed them. Catch-up moves the
  best of them into the radar's 📋 Candidates and the report's Catch-up section. Flagship venues
  (`flagship_venues`: JSSC, ISSCC, VLSI, CICC, ESSERC, SSC-L) rank higher; ties go to the newest.\
  库中 2025 年以来、从未作为"新论文"出现过的论文，会按方向补进 📋 Candidates（旗舰会议/期刊优先）。
- **How many, per pillar:** the larger of two rules.
  - **Water mark:** keep `min_candidates_per_pillar` (10) unreviewed 📋 Candidates. Each ✅ Select,
    ⭐ Cite or 🗄️ Archive drops the pillar to 9, and the next run brings it back to 10.
  - **Weekly top:** at least `per_pillar` (3) new ones every week, even when the pillar is full.

  水位线：每个方向保持 10 篇待审论文，每整理一篇（✅/⭐/🗄️），下次运行就补一篇；每周至少新增 3 篇。
- **When it refills:** every run (all the `STARTUP.html` buttons, and the CLI commands that change marks or
  scores). Dashboard clicks count once you 💾 Save Marks and run. If a pillar prints
  `Pillar archive used up`, every matching paper is already on the radar.\
  每次运行都会补充；面板上的点击需先 💾 保存，下次运行时生效。
- **Not papers:** `catch_up.not_a_paper` (a regex on title + abstract) skips ISSCC/VLSI tutorials, short
  courses, forums and plenary talks, which IEEE lists like papers (about 24 in the shared database).
  Leave it in `config.json`; delete it only if you want those entries back.\
  `not_a_paper` 正则会跳过 IEEE 当作论文收录的教程、短课程、论坛和全体报告（共享数据库中约 24 条），请保留。
- **Settings** in `config.json` → `catch_up`: `since`, `per_pillar`, `min_candidates_per_pillar` (10 when
  missing), `flagship_venues`, `flagship_bonus`, `not_a_paper`. `since` is also in `STARTUP.html` → Step 3 →
  **⏪ Weekly Catch-up & Seed earliest year** (type `2024` or a date like `2024-06-01`; a year is stored as
  `2024-01-01`). It moves only the catch-up and `--seed-pillars` boundary: weekly runs always fetch the newest
  papers.\
  均可在 `config.json` 的 `catch_up` 中修改；`since` 也可在 STARTUP.html 第 3 步中设置（只影响补录与种子，不影响每周抓取新论文）。

---

## Sharing and private data repos
*共享与私有数据仓库*

### Your own private data repo
*你自己的私有数据仓库*

The data-repo protocol is defined by this public code, so anyone can **own** a private data repo and share
it with whoever they choose. Nobody has to host one for you.

数据仓库的协议由本公开代码定义，任何人都可以拥有并分享自己的私有数据仓库，无需他人托管。

Click **✨ Create / Init My Private Repo** in `STARTUP.html` (type `your-name/my-paper-radar-data` first):

在 `STARTUP.html` 中输入 `your-name/my-paper-radar-data` 后点击 **✨ Create / Init My Private Repo**：

1. With the [GitHub CLI](https://cli.github.com) signed in (`gh auth login`), it creates the private repo for
   you; without `gh`, create an **empty private** repo on github.com first.\
   已登录 GitHub CLI 时会自动创建私有仓库；否则请先在 github.com 上创建一个**空的私有**仓库。
2. It clones it into `paths.data_repo_dir` (default `../ic-paper-radar-data`) and writes the protocol files:
   `IC_PAPER_RADAR_DATA` (marks a data repo: only such clones are ever reset), `.gitattributes`, `README.md`,
   your clean `paper_store_clean_share.sqlite` and `peers/<peer_id>.json`.\
   克隆到 `data_repo_dir`（默认 `../ic-paper-radar-data`），并写入协议文件和你的干净论文库。
3. It pushes `main` and sets `"data_repo": {"remote_url": "…"}`. On a second computer (or for a colleague
   with write access), paste that URL in Step 2 → `remote_url` and **💾 Save**: it is cloned into
   `../<repo name>` and `paths.data_repo_dir` is set. 📥 Read, 🔄 Full Sync and the Friday runs clone it the same
   way if it is still missing.\
   推送 `main` 并设置 `remote_url`；在第二台电脑上，在第 2 步填写该地址并保存即自动克隆（Read、Full Sync 和周五任务也会自动克隆）。

**Sharing:** add a collaborator in the repo's GitHub settings. With **write** access they sync the same
corpus (**🔄 Full Sync**). With **read** access they add your repo to their `"read_repos"` list
(in `STARTUP.html`, or in `config.json`):

**共享**：在 GitHub 仓库设置中添加协作者。有**写**权限的协作者用 **🔄 Full Sync** 同步同一个论文库；只有**读**权限的
协作者把你的仓库加入自己的 `read_repos` 列表：

```json
"data_repo": {"read_repos": ["your-name/my-paper-radar-data",
                             {"repo": "otherlab/rf-radar-data", "merge_corpus": true}]}
```

**📥 Read / Pull Shared Repos** then fetches your repo and every read repo. It never pushes to them; the same
happens at the end of every Full Sync.

**📥 Read / Pull Shared Repos** 拉取你的仓库和所有订阅的仓库，从不向它们推送。

### Subscribed repos: isolated by default, with a domain check
*订阅的仓库：默认隔离，并自动检查领域*

**Every subscribed repo is an isolated dashboard by default.** Its papers and its peers' radars stay in that
repo's own folder (`<data_repo_dir>_peers/…`): **0 rows** enter your `paper_store.sqlite`, and nothing of it is
ever exported into your own private data repo. Each of its peers still gets a full read-only page,
`output/Peers/DASHBOARD_<peer>.html`, built straight from that repo, with that radar's title and its own
evidence badges (e.g. 🧬 Wet-Lab / In-Vivo vs 💻 In-Silico Only).

**每个订阅的仓库默认都是一个隔离的面板**。它的论文和同事雷达只留在该仓库自己的文件夹中：**0 条**记录进入你的
`paper_store.sqlite`，也不会被导出到你自己的私有数据仓库。它的每位同事仍有一个完整的只读页面，直接由该仓库生成，
使用该雷达自己的标题和验证标记。

**Domain Similarity Check.** On every 📥 Read, and in `STARTUP.html` under **🤝 Private Shared Repo & Peer
Sync**, each subscribed repo is compared with your radar: its `domain_preset` (from the repo's marker file or
its peers) and the share of its papers in venues you use.

**领域相似度检查**：每次 📥 Read 时（以及在 `STARTUP.html` 中），每个订阅的仓库都会与你的雷达比较：领域预设，以及
其论文中属于你所用期刊/会议的比例。

- **🟢 Similar / same domain** (the same preset, or ≥ 15 % venue overlap, e.g. another lab's IC repo): stays
  isolated unless you tick **Merge & Sync Corpus**. Then its papers are merged into your store and go into your
  own data repo like your primary corpus (`{"repo": …, "merge_corpus": true}`).\
  **🟢 相似领域**（预设相同或期刊重合 ≥ 15 %）：默认隔离；勾选 **Merge & Sync Corpus** 后才会并入你的论文库并同步。
- **🟠 Different discipline** (another preset and < 15 % venue overlap, e.g. BioMed vs. IC): locked to isolated
  mode. Ticking Merge asks you to confirm first (`"force_merge": true`).\
  **🟠 不同学科**（预设不同且重合 < 15 %）：锁定为隔离模式；如仍要合并，页面会先请你确认。

**📚 Switch Radar / Repo ▾** in the dashboard's header lists every dashboard by the private repo it comes
from: your primary repo (📡 My Radar and its peers), repos merged into your corpus, and each isolated external
repo, each with its field's icon, when you last synced the repo and when each peer last updated their radar.
Every peer page has a **← Back to My Radar** button and shows the same two times.

面板顶部的 **📚 Switch Radar / Repo ▾** 按来源私有仓库列出所有面板（你的主仓库、已合并的仓库、各个隔离的外部仓库），
每个同事页面都有 **← Back to My Radar** 按钮。

### Co-maintaining one corpus
*共同维护一个论文库*

If you and a colleague keep one paper corpus in a shared (private) Git repo whose single file is
`paper_store_clean_share.sqlite`, connect it in `STARTUP.html` (paste its URL in `remote_url` and Save, or use
**📥 Clone & Connect Private Data Repo**; either clones it next to this folder), and **🔄 Full Sync (Pull + Push)**
keeps both of you in sync:

如果你和同事用一个共享（私有）Git 仓库维护同一个论文库，在 `STARTUP.html` 中连接它，然后用
**🔄 Full Sync (Pull + Push)** 保持双方同步：

1. `git fetch` + `git reset --hard origin/main` in the clone: the shared file is taken exactly as it is,
   so Git never has to merge a binary file.
2. It is merged into your store (below): new papers arrive as `external`, your marks are never touched,
   and those that fit your pillars are adopted (`"data_repo": {"adopt_external": true}`). Empty fields are
   filled, including the date of the last lineage search, and a paper's first-seen date only ever moves
   earlier, to the first radar that saw it.
3. Your store is exported, cleaned, back over the shared file: every paper, the merged ones included.
   An empty field is always written as NULL (never `[]` or `''`), so every radar writes the same file.
4. It commits and pushes **only if** the remote gains something (new papers, missing abstracts or
   references, a lineage-search date, an earlier first-seen date, higher citation counts), so two radars
   never trade empty commits. If someone pushed in the meantime, it waits a random 2–5 s and starts again
   from step 1 (up to 3 times), so several radars syncing in the same minute take turns instead of failing.

With the **⏰ Friday Schedule** (Step 2, v3.2.0) it also runs every Friday at `upload_time` (12:00), after the
07:00 run has pulled and built the report locally, so the upload carries your Friday-morning marks. A Friday
finalize itself never uploads (`"friday_sync"` is no longer read). After both of you have run it, both stores
hold the same union of papers.

运行后双方的论文库包含相同的论文并集；开启 ⏰ 周五计划后，每周五 `upload_time`（12:00）自动上传。

### See each other's radar
*查看对方的雷达*

The shared `.sqlite` stays clean, but while **🏷️ Share my curated tags** is on (the default) each sync also
writes **your radar** next to it as `peers/<your id>.json`: your pillar names and, for every paper you curated,
its pillar, score, ✅ / ⭐ / 🗄️, Si call and status, plus its 🏷️ note when "share my 🏷️ notes" is ticked. It reads your colleague's file and builds a read-only copy of their dashboard,
**`output/Peers/DASHBOARD_<id>.html`**, listed in your dashboard's header under **📚 Switch Radar / Repo ▾**.
It's the same page (search, filters, row details, BibTeX download) with their pillars,
choices and domain preset (its evidence badges); nothing you click there changes your own radar.

每次同步还会把你的雷达（方向名称、标记、⭐、评分、笔记）写成 `peers/<id>.json`，并为对方生成只读面板
`output/Peers/DASHBOARD_<id>.html`，在面板顶部的 📚 菜单中即可打开。

In `config.json` → `"data_repo"`: `"peer_id"` is your name in `peers/` (empty = your Git `user.name`),
`"share_tags": false` (Step 2: **🏷️ Share my curated tags & peer radar**; older name `"share_curation"`) publishes
nothing and removes your `peers/<id>.json` at the next sync (clean papers still sync), `"share_notes": false`
keeps your 🏷️ text notes private (they are only ever shared while tags are shared). Everyone with access to the
shared repo can read what you publish.

### What a shared copy contains
*共享副本包含什么*

- **Every paper** with its abstract, references and AI digest, but none of your own state: all rows become
  unmarked `archive` papers (no ✅/⭐/🗄️, 🏷️ notes, pillars, scores or weekly state), the digests lose their
  "Pillar:" line, and the run log tables are emptied.\
  分享的副本包含全部论文、摘要、参考文献和 AI 摘要，但清除你的标记、笔记、方向、分数和运行记录。
- **Merging is safe:** one row per DOI, no duplicates. For a paper you already have, only empty objective
  fields (abstract, authors, references, a missing digest, higher citation counts) are filled in; your marks,
  notes, pillars, scores and weekly state are never touched. New papers arrive as `external` (searchable,
  used for conference ↔ journal links, never pulled into your pillars) until they fit your pillars and are
  adopted. Isolated subscribed repos never enter your store at all, so they can't end up in a copy you
  share.\
  合并他人的库：同一 DOI 只保留一条，只补空字段，从不改动你的标记；新论文标为 `external`，符合你的方向后才会收入。
- **Safety check:** before a share copy replaces the old one, it is checked for leftover marks or "Pillar:"
  lines and for local user paths (`C:\Users\…`, `/home/…`, `/Users/…`) or your sync token in any text. If
  anything is found, nothing is written and the previous copy stays.\
  写入前会检查残留标记、个人路径和令牌；发现问题时不会写入。

---

## Optional extras
*可选功能*

### Free IEEE API key
*免费 IEEE API key*

Without a key the radar prints one `[INFO]` line and uses OpenAlex + Crossref. With a key, new papers get
their abstracts and IEEE index terms sooner and older months are back-filled. The cockpit's ⚙️ Optional Boosters shows
whether a key is set (yes/no only: keys are never displayed).

没有 key 时打印一行 `[INFO]` 并使用 OpenAlex + Crossref；有 key 时新论文摘要更全，并会回填历史论文。
控制中心只显示是否已设置 key，从不显示 key 本身。

1. Register at <https://developer.ieee.org> (free plan, about 200 calls/day; activation can take a day).\
   在 developer.ieee.org 免费注册（约 200 次调用/天，激活可能需要一天）。
2. Store the key as an environment variable, never in `config.json`:\
   把 key 保存为环境变量，不要写进 `config.json`：
   - Windows (then open a new terminal):
     ```bat
     setx IEEE_API_KEY "your-key"
     ```
   - macOS (zsh):
     ```bash
     echo 'export IEEE_API_KEY="your-key"' >> ~/.zshrc && source ~/.zshrc
     ```

### A narrow arXiv feed
*arXiv 定向订阅*

Off by default. For a topic that lives on arXiv before (or instead of) IEEE, set `"arxiv": {"enabled": true}`
in `config.json` with one or more raw arXiv search queries in `queries` (syntax:
<https://info.arxiv.org/help/api/user-manual.html>), e.g.
`(abs:LLM OR abs:"reinforcement learning") AND (abs:"analog circuit" OR abs:RFIC)`. The weekly run runs each
query through arXiv's official API, newest first, page by page back to the lookback window (at most
`max_pages`), and keeps only papers whose title or abstract contains a term of **every** group in `must_all`
(e.g. `[["LLM", "reinforcement learning"], ["analog circuit", "RFIC"]]`) and none of `exclude_any`; everything
else is dropped, not stored. Keep `must_all` non-empty: an empty one lets every query result through. Kept
papers are scored like any other paper with venue `arXiv`, filed under `pillar` if set, and cited as `@misc`
with their arXiv id. A topic deep-dive adds an arXiv stage only when the topic itself matches every
`must_all` group. A preprint whose journal version is already in the store is skipped. They stay out of shared
copies unless `"share": true`, you selected / cited them, or the existing share file (e.g. the shared repo's)
already has them, so an export never drops a paper the remote has. arXiv allows one request every 3 s, so the
radar waits `min_interval_s` (at least 3); no key is needed.

默认关闭。适合主要先发在 arXiv 上的方向：在 `config.json` 里设 `"arxiv": {"enabled": true}`，在 `queries` 中写
arXiv 检索式。每周运行按时间倒序分页查询，只保留标题或摘要同时命中 `must_all` 每一组、且不含 `exclude_any`
的论文，其余直接丢弃、不入库。保留的论文与其他论文一样打分（venue 为 `arXiv`），可用 `pillar` 归到某个方向。
`must_all` 不要留空：留空时检索结果会全部保留。专题综述只有在主题本身满足 `must_all` 时才查 arXiv。除非
`"share": true`、你选中/引用过，或已有的共享文件里本来就有，否则不会进入共享数据库。

<a name="ai4ic-board"></a>
### The 🤖 AI4IC board
*🤖 AI4IC 看板*

Off by default (`config.json` → `ai4ic.enabled`, or `STARTUP.html` Step 6). Meant for the IC / ECE preset: a rolling
side board of **AI / LLM methods for analog & mixed-signal IC design**, shown as 🤖 AI4IC on the dashboard next to
🌍 Beyond IEEE and never counted as a pillar. Sources: arXiv (`ai4ic.arxiv`: its own `categories` and `queries`,
daily over `lookback_days`, the whole `pool_days` every `pool_refresh_days`), OpenAlex searches
(`openalex_queries`, kept only from `venues`) and the off-pillar papers already in your store. A paper needs an AI
method and an IC-design task; `exclude_digital` drops digital-only work. SPICE, a PDK / process node, silicon, open
code and benchmarks rank a paper higher, and at most `max_per_track` (5) papers per track stay on the board, each
under its one primary track and only with `min_score` (10) and `min_track_score` (4) keyword points (v3.8.1: a
ceiling, never padded; v3.8.0: 5 tracks × 5 = 25; before, a flat `board_size` of 10). Each card's digest ends
with a **System & Workflow Takeaway** written for `takeaway_target` (leave it empty for a generic analog-designer
workflow). `python briefing.py --ai4ic-scan` refills the board now and writes `AI4IC_BOARD.md`.

Since v3.7.1 the board is not in the weekly report or the Friday synthesis: it has its own report,
`output/AI4IC_BOARD.html` / `.md` (📄 Open AI4IC Report on the dashboard's 🤖 AI4IC bar; ✅ / ⭐ / 🗄️ boxes),
rewritten on every run while `ai4ic.enabled` is on. Since v3.8.0 it lists the board under one heading per track
(v3.8.1: each paper once, under its primary track, with "n / max 5").

**⚡ Mixed-Signal and the digital filter (v3.8.0).** `exclude_digital` (on by default) keeps pure digital work out:
Verilog / RTL generation and its benchmarks (VerilogEval, RTLLM), CPUs, RISC-V, GPUs, NoCs, logic synthesis / SAT,
SRAM macros, CIM and accelerators. An AI method aimed at a transistor / AMS-grounded problem passes anyway:
mixed-signal / synthesizable AMS co-design (OpenFASoC, synthesizable SAR / TDC / digital LDO), transistor-level and
custom-cell synthesis, or ULV / near- / sub-threshold library characterization (LVF, non-Gaussian variation,
SPICE-accurate timing). Such papers carry the ⚡ Mixed-Signal track.

Since v3.6.0 the board is ranked by the **Engineering Focus Tracks** (`ai4ic.tracks`: 🎛️ sizing, 📐 schematic,
🔄 migration, 🧱 layout and, since v3.8.0, ⚡ mixed_signal; since v3.8.1 each
`{"enabled": true, "keywords": {keyword: 1–5}}`, a sum of matched keyword weights),
`custom_keywords`, `vip_authors` / `vip_boost`, `anchors` (🏛️ pinned outside the cap) and its own taste model; the dashboard has a 🤖 AI4IC view
with one filter per track. Since v3.7.0 (`--ai4ic-lineage`, also in the daily run) OpenAlex adds references and key
prior work, an arXiv preprint you keep is linked to its later venue version (📈 Preprint → Venue Delta, a cite.bib
hint for ⭐ preprints), and a paper citing an anchor or a ✅ / ⭐ AI4IC paper gets +4 `cites_ai4ic_anchor`. With
`"share": false`
(default) unselected, uncited arXiv and non-IEEE AI4IC papers never enter the share database or `peers/<you>.json`;
AI4IC papers that are shared travel as ordinary IEEE-group papers.

默认关闭（`ai4ic.enabled` 或 STARTUP.html 第 6 步），适合 IC / 电子工程预设：面板上的 🤖 AI4IC 滚动看板收集“用 AI / LLM 做
模拟与混合信号 IC 设计”的论文，不算支柱。来源为 arXiv、OpenAlex（仅保留 `venues` 中的期刊会议）和库中支柱外的论文；必须同时
包含 AI 方法和 IC 设计任务，保留最好的 10 篇。`--ai4ic-scan` 立即刷新。v3.7.1 起不进入周报，独立报告为 `AI4IC_BOARD.html`。默认 `share: false`：未选中、未引用的 arXiv / 非 IEEE
论文不会进入共享。

### AI digests with the Claude Code CLI
*用 Claude Code 生成 AI 摘要*

Every paper gets a short English digest (verification, pillar, innovation, key metrics) even **without** the
CLI: `drafter.py` drafts it from the title and abstract on your computer at 0 tokens (🧮). If the `claude`
command is installed and signed in (<https://claude.com/claude-code>), `config.json` → `claude.mode` (or
Step 5 → Claude AI) decides how it is used:

| `claude.mode` | What Claude sees | Tokens |
|---|---|---|
| `draft` (🧮) | nothing | 0 |
| `hybrid` (🔍) | one `claude -p --model haiku` call per run with the uncertain / ⚠️ drafts and the top 3 papers (`highlights_per_run`), at most `audits_per_day_max`; it answers PASS or the corrected fields only, and a corrected number is kept only if it is in the abstract | about 60–85 % less than `full` in our benchmark |
| `full` (🤖, default) | the new papers' titles and abstracts, a full digest each | as before |

The weekly synthesis on Fridays needs `hybrid` or `full`. **✨ AI Refine** in the dashboard (or
`python briefing.py --refine DOI`) writes one full Claude digest for one paper. If `claude` isn't found, the radar
switches to `--no-claude` (= 🧮 draft) by itself and everything else still works.

Since v3.4.4 `claude.model` and `claude.plan_model` default to `sonnet` (digests, weekly synthesis, Topic Dive
planning). Since v3.5.1 a failed call in `hybrid` / `full` keeps the 🧮 drafts and turns the dashboard's **SYNC** pill
🟡 (**AI CLI missing**, **AI login expired** or **AI call failed**; a usage limit stays quiet). After
`claude auth login`, `python briefing.py --check-claude` (or Step 5 → 🔄 Re-test) makes one tiny test call and, if it
works, upgrades those drafts to full digests (≤ `digests_per_day_max` a day; the weekly run does the same by itself).

即使没有 `claude`，每篇论文也会在本机以 0 token 生成摘要草稿（🧮）。安装并登录后，用 `claude.mode` 选择：`draft` 不调用
Claude；`hybrid` 每次运行只用 haiku 检查不确定的草稿和前 3 篇（我们的测试中约省 60–85 % token）；`full`（默认）为每篇新论文
生成完整摘要。周五的周综述需要 `hybrid` 或 `full`。面板中的 ✨ AI Refine 可为单篇论文生成完整摘要。
v3.4.4 起默认模型为 `sonnet`；v3.5.1 起调用失败时保留草稿、面板 SYNC 显示 🟡，`--check-claude` 重新测试并自动升级草稿。

---

<a name="cli"></a>
## ⚙️ Optional: Command-Line (CLI) & Unattended Scheduling
*可选：命令行与无人值守定时运行*

**Everything in this section is optional.** `STARTUP.html` handles initialization, syncing and daily runs
with buttons. Use the terminal only if you prefer it, want an AI assistant to write your settings, or want
unattended scheduled runs (a server, a mini-PC, a cron job).

**本节内容全部可选。** `STARTUP.html` 已经用按钮完成配置、同步和日常运行。只有在你偏好命令行、希望让 AI 助手生成
设置，或需要无人值守的定时运行（服务器、迷你主机、cron）时才需要本节。

> On macOS use `python3` wherever this section says `python`. On Windows, `python` or `py` both work.
>
> macOS 上请把本节中的 `python` 换成 `python3`；Windows 上 `python` 或 `py` 均可。

### `config.json` by hand
*手动编辑 `config.json`*

**Your `config.json`** is created from the template `config.example.json` the first time you run any
command (e.g. `python briefing.py --help`, or the launcher), or copy it yourself:
`cp config.example.json config.json` (Windows: `copy config.example.json config.json`). Edit only
`config.json`: Git ignores it, so `git pull` never overwrites or conflicts with your settings, and new
settings in later versions reach you automatically (see "Updating"). Until `pillars` and keywords are
filled, `python briefing.py` stops with `[SETUP REQUIRED]` (only `--topic` and `--recall` work without
pillars).

**你的 `config.json`** 在首次运行任意命令（或启动器）时由模板 `config.example.json` 自动生成（也可手动复制）。只编辑
`config.json`：Git 会忽略它，`git pull` 不会覆盖或冲突，新版本新增的设置会自动生效。填写方向和关键词之前，
`python briefing.py` 会提示 `[SETUP REQUIRED]` 并停止。

### Keyword plan from the terminal (= 🪄 Auto-Plan)
*在终端中生成关键词方案（等同于 🪄 Auto-Plan）*

```bash
python briefing.py --plan-keywords "ring amplifier, pipelined ADC, low power; noise-shaping SAR"
```

Seed words of pillar 1, then `;` and those of pillar 2, and so on; the anchors and pillar names come from your
`config.json`. It prints the weighted keywords with their evidence, the calibration, a `negative_override`, VIP
authors and a `positive_keywords` fragment to paste, and saves the full plan in
`output/_system/keyword_plan.json`. It changes nothing by itself.

依次写出方向 1 的种子词、`;`、方向 2 的种子词……锚点论文和方向名称取自 `config.json`。它会输出加权关键词及依据、校准结果、
`negative_override`、重点作者，以及可直接粘贴的 `positive_keywords` 片段，本身不修改任何文件。

### Setup with an AI assistant
*使用 AI 助手配置*

**With Claude Code (in this folder):**

**使用 Claude Code（在本目录中）：**

```bash
cd engineer-paper-radar
claude
```

Then type (replace the brackets):

然后输入（替换方括号内容）：

> Read README.md and configure `config.json` for my research: [your IC topics, e.g. "noise-shaping SAR
> ADCs and ADPLLs for IoT radios"], then run `--rescore` and `--seed-pillars 5`.

**With Web Claude / ChatGPT / Gemini:**

**使用网页版 Claude / ChatGPT / Gemini：**

1. Copy the **AI Setup Prompt** below into the chat.\
   复制下面的 **AI Setup Prompt** 到对话框。
2. Under it, describe your research, then paste the **whole current `config.json`**.\
   在其后描述你的研究方向，并粘贴**完整的当前 `config.json`**。
3. Replace your `config.json` with the file the AI returns, and check it's valid JSON
   (e.g. <https://jsonlint.com>).\
   用 AI 返回的文件替换 `config.json`，并确认它是合法 JSON。

#### AI Setup Prompt (copy the whole block)
*AI Setup Prompt（复制整个代码块）*

```text
You are configuring "Engineer Paper Radar" (IC preset), a local tool that scores new IEEE solid-state-circuits papers
(JSSC, ISSCC, VLSI, CICC, ESSERC, TCAS-I/II, SSC-L, TBioCAS, Sensors Letters) against a PhD student's
research pillars. Below my research description I paste my current config.json. Return the COMPLETE
config.json with ONLY the keys listed in SCHEMA filled in; keep every other key and value exactly as
it is. Output valid JSON only (no comments, no prose, no Markdown fences).

SCHEMA
"pillars": ["<Pillar 1 name>", "<Pillar 2 name>", ...]
    2-4 short names, most important first.
"positive_keywords": {
    "_pillar1_<slug>": 0,          group heading: weight 0, N = position in "pillars" (1..4)
    "<keyword>": <weight>, ...,    keywords of pillar 1
    "_pillar2_<slug>": 0,
    "<keyword>": <weight>, ...     keywords of pillar 2, and so on up to _pillar4_
}
"negative_keywords": ["<off-topic term>", ...]          10-25 terms
"negative_override": "<regex>" or ""                    title regex that protects on-topic papers
"anchors": ["10.1109/JSSC.YYYY.NNNNNNN", ...]           0-20 DOIs of landmark papers
"vip_authors": ["<First Last>", ...]                    5-25 leading researchers in these pillars
"beyond_ieee": {..., "key1_themes": [...]}              0-20 application themes; keep the other beyond_ieee keys
"contact_email": "<e-mail>" or ""                       only if I give one

RULES FOR positive_keywords
- Every keyword belongs to the _pillarN_ heading above it. 15-40 keywords per pillar.
- Weights: 5-6 = a defining term that alone makes a paper relevant ("noise-shaping SAR", "ADPLL",
  "compute-in-memory"); 3-4 = a strong architecture / technique term ("redundant DAC", "DTC",
  "time-interleaved"); 1-2 = a generic term that only helps in combination ("calibration", "low power").
  A paper is shown when its total reaches 5 (min_score).
- Matching is whole-word and case-insensitive; a space and a hyphen are interchangeable and plural
  -s/-es is automatic, so list each concept once ("SAR ADC" also matches "SAR-ADCs").
- ALL-CAPS keys are case-sensitive acronyms ("ADPLL", "LDO", "TDC", "CIM"). Avoid acronyms that are
  common words or ambiguous across fields (e.g. "SOC").
- Regex keys for units and patterns: "re:<label>::<python regex>", e.g.
  "re:fs-jitter::\\d+(\\.\\d+)?\\s?fs\\b": 3 or "re:sub-µW::(?i)\\bsub-?(µ|u)W\\b": 4.
  Escape backslashes for JSON.
- Never repeat a keyword in two pillars. Don't use words every circuits paper contains ("circuit",
  "CMOS", "design", "chip", "measured"). Silicon (+1) / simulation-only (-4) is scored automatically.

RULES FOR THE OTHER KEYS
- negative_keywords: neighbouring fields that are NOT wanted (for an ADC student e.g. "power amplifier",
  "phased array", "GaN", "LiDAR"). A negative keyword zeroes a paper with no positive hit and costs -5
  otherwise.
- negative_override: a case-insensitive Python regex such as "(?i)ADC|analog-to-digital", or "".
- anchors: only DOIs you are certain exist; fewer correct DOIs beat many guessed ones. A paper citing an
  anchor gets +5.
- vip_authors: "First Last" matches that exact given name + surname, "F. Last" matches authors listed by
  initial, a surname alone matches any author with that surname (use only for rare surnames). +3.
- beyond_ieee.key1_themes: application themes ("wearable", "implantable", "6G", "quantum computing") used
  to pick Nature / Science papers that also mention circuits; [] turns that board off.

MY RESEARCH:
<describe your 2-4 IC research directions, the circuits you design, the metrics you care about, and the
groups you follow>

MY CURRENT config.json:
<paste the whole file here>
```

**What the filled keys look like (an ADC + PLL student):**

**填写后的示例（ADC + PLL 方向）：**

```json
{
  "pillars": ["Noise-Shaping & Hybrid SAR ADCs", "All-Digital PLLs & Clock Generation"],
  "positive_keywords": {
    "_pillar1_sar_adc": 0,
    "noise-shaping SAR": 6, "SAR ADC": 5, "successive approximation": 4, "pipelined-SAR": 5,
    "redundant DAC": 3, "dynamic comparator": 3, "kT/C": 2, "Schreier FoM": 3, "ENOB": 1,
    "_pillar2_adpll": 0,
    "ADPLL": 6, "all-digital PLL": 6, "fractional-N": 4, "DTC": 4, "digital-to-time": 4,
    "re:fs-jitter::\\d+(\\.\\d+)?\\s?fs\\b": 3, "phase noise": 2, "DCO": 3
  },
  "negative_keywords": ["power amplifier", "phased array", "GaN", "LiDAR", "optical receiver"],
  "negative_override": "(?i)ADC|PLL|analog-to-digital",
  "anchors": [],
  "vip_authors": ["Robert Bogdan Staszewski", "Nan Sun"]
}
```

With the pre-built database, this example puts ten noise-shaping / pipelined SAR ADC papers and ten
fractional-N PLL papers (JSSC, TCAS-I/II, CICC, ISSCC) on the radar.

使用预建数据库时，该示例会筛出 10 篇噪声整形/流水线 SAR ADC 论文和 10 篇小数分频 PLL 论文。

### Score and seed the dashboard (= ▶ Run & Update Dashboard)
*打分并生成面板（等同于 ▶ Run & Update Dashboard）*

```bash
python briefing.py --rescore
python briefing.py --seed-pillars 5 --no-claude
```

- `--rescore` scores every paper in the store against your pillars (0 API calls, seconds).\
  按你的方向给库中全部论文打分（0 次 API 调用，几秒完成）。
- `--seed-pillars 5` fills each pillar with its best papers (published since 2025, flagship venues
  first): at least 5, and up to 10 unreviewed 📋 Candidates. It writes `output/DASHBOARD.html` and
  `output/MASTER_TABLE.md`.\
  为每个方向选出最相关的论文（2025 年以来，旗舰会议/期刊优先；至少 5 篇，并补足到 10 篇待审），生成面板和总表。

Not happy with the picks? Edit the keywords and run both commands again; it costs nothing.

不满意？修改关键词后重新运行这两条命令即可，不产生任何费用。

### Weekly radar and scheduled runs (= 🌐 Fetch New Papers Now)
*每周雷达与定时运行（等同于 🌐 Fetch New Papers Now）*

```bash
python briefing.py
```

Collects the last 7 days of papers (Crossref + OpenAlex), scores them, and updates this week's report in
`output/Weekly_Briefings/`. On Friday (`report_day`) the report is finalized. Put your e-mail in
`"contact_email"` so Crossref and OpenAlex serve you from their faster "polite pool".

抓取最近 7 天的新论文并打分，更新本周报告，周五定稿。建议在 `"contact_email"` 填写邮箱以获得更快的 API 响应。

**The Friday schedule** (`config.json` → `"schedule"`, set in `STARTUP.html` → Step 2 → **⏰ Friday Schedule**):

| When | Setting (default) | What runs | What it does |
|---|---|---|---|
| Friday morning | `auto_update_local`, `update_time` (`07:00`) | `briefing.py --friday` | Pulls your shared repo and `read_repos` (if any), then collects, scores and **finalizes** the weekly report. Nothing is pushed. |
| Friday morning, by hand | | | You read the report and click ✅ / ⭐ / 🗄️ on the dashboard. |
| Friday noon | `auto_upload_repo`, `upload_time` (`12:00`) | `briefing.py --friday-upload` | `--sync` (applies 💾 Save Marks files), then `--sync-data-repo`: the clean corpus and, with 🏷️ tag sharing on, your marks go to your private shared repo. |

**⏰ Save & Apply** (or `python briefing.py --apply-schedule`) registers both with your OS: Windows tasks
`IC_Paper_Radar_FridayUpdate` / `IC_Paper_Radar_FridayUpload` (they also start when the computer was off at that
time, and on battery), or crontab lines marked `# paper-radar:` on macOS / Linux. An unticked slot is disabled.
If a daily task below also runs on Friday, the week is still finalized only once, and a Friday finalize never
uploads by itself (`"friday_sync"` is no longer read).

**周五计划**：07:00 拉取共享仓库并在本地定稿周报（不上传）；上午在面板上整理标记；12:00 上传干净语料和你的标记。
在 STARTUP.html 第 2 步点 **⏰ Save & Apply**（或 `python briefing.py --apply-schedule`）写入系统计划任务。

For new papers on the other days too, add a daily run (optional):

如需其他日子也自动抓取新论文，可另加每日任务（可选）：

- **Windows** (Task Scheduler; in 🌐 Virtual Mesh LAN mode the **🖥️ Deployment** card shows ready-made
  commands):
  ```bat
  schtasks /Create /TN PaperRadar /TR "cmd /c cd /d C:\path\to\engineer-paper-radar && python briefing.py >> radar.log 2>&1" /SC DAILY /ST 07:00
  ```
- **macOS / Linux** (`crontab -e`; the computer must be awake):
  ```text
  0 7 * * * cd "$HOME/engineer-paper-radar" && /usr/bin/python3 briefing.py >> radar.log 2>&1
  ```

Every run takes the lock file `.run.lock` (`run_lock.py`): a run started from a terminal while another is
going waits for it (up to 30 min), and `STARTUP.html` shows the running one's output.

每次运行都会占用锁文件 `.run.lock`：从终端启动时如有其他任务在运行，会等待其结束（最多 30 分钟）。

### Catch-up, marks and topic dives from the terminal
*在终端中补录、标记和专题综述*

```bash
python briefing.py --sync                       # after 💾 Save Marks: apply your clicks, refill each pillar
python briefing.py --archive "<DOI or title>"   # a mark from the terminal refills that pillar too
python briefing.py --cite "<DOI or title words>"   # also --select, --uncite, --unselect, --unarchive
python briefing.py --seed-pillars 15            # want more now? 15 this week instead of 10
python briefing.py --topic "noise-shaping SAR ADC with passive integrator"
python briefing.py --recall "ring oscillator"   # local store only, 0 calls
python briefing.py --topic "ring amplifier" --min-year 2015 --split-year 2022   # years for this run only
```

`--topic` combines the local store, OpenAlex, PubMed (BioMed preset) and, with a key, the IEEE API: 6
classics by relevance and citations plus 8 recent papers, written to `output/Topic_Dives/`. A classic is published
before `topic.recent_from_year` (2023), a recent paper in or after it; `topic.min_year` (0 = all years) drops
older papers from every source (OpenAlex, IEEE and PubMed get it as a filter) and from `--recall`;
`topic.n_classic` / `topic.n_recent` set the counts (1–20). `--min-year` / `--split-year` override the first
two for one run. The synthesis uses
your domain preset's wording and evidence badges. Without the Claude CLI (or with `--no-claude`) you still get
the dive, at 0 tokens: ranked tables with key numbers from the abstracts and the citation map. It works even
before you configure pillars. `--retire-topic <slug>` moves a dive to 🏺 Past / Antique Dives (everything kept,
`--unretire-topic` brings it back); `--drop-topic <slug>` deletes it.

`--topic` 结合本地库、OpenAlex、PubMed（BioMed 预设）和 IEEE API（如有 key），输出 6 篇经典与 8 篇近期论文；\
综述按你的领域预设措辞。没有 Claude CLI 时同样生成专题（0 token：排序表格、摘要关键数字和引用图）。

**In the Control Center:** the **🔎 Topic Deep-Dive & Local Recall** card runs both with one click (a
0-Token Fast Mode toggle included) and shows, as you type, how your question is split into concept groups.
Its **📅 Earliest year**, **🏛️ / 🚀 split year**, **🏛️ classics** and **🚀 recent** boxes are saved with the run. It
lists your dives with 📄 Report, 🏺 Retire / ↺ Restore and 🗑 Delete, and **📌 Promote Dive to Weekly Pillar** turns a dive into a permanent
pillar. On the dashboard, 🔎 Topic Dives ends with **＋ New Topic Dive ↗**.

**在控制中心：** “🔎 Topic Deep-Dive & Local Recall” 卡片一键运行专题或本地检索，输入时预览检索概念组，\
管理已有专题，并可用 📌 Promote Dive to Weekly Pillar 把专题变成长期跟踪的研究方向。

### Adding a pillar later
*之后新增研究方向*

Already set up and want a new research direction? Click **＋ Add New Pillar (Guided)** in STARTUP.html (or
**＋ Add Pillar** at the end of the dashboard's 📅 Weekly Brief bar). Give it a name, a few anchor DOIs and
seed words; 🪄 plans keywords for the new pillar only (keywords your existing pillars own are left as they
are); ✅ Create Pillar & Seed Papers saves it, re-scores your store and fills it with its first candidates.

已经配置好、想增加新方向？在 STARTUP.html 点 **＋ Add New Pillar (Guided)**（或仪表盘 📅 Weekly Brief 末尾的\
**＋ Add Pillar**）：填写名称、几篇锚点论文和关键词，🪄 只为新方向规划关键词（不改动已有方向），\
✅ Create Pillar & Seed Papers 保存并为它填充首批候选论文。

### Retiring a pillar or a topic dive (🏺 nothing is lost)
*停用研究方向或专题（🏺 历史全部保留）*

**🏺 Retire** (STARTUP.html, or `--retire-pillar N` / `--retire-topic <slug>`) takes a pillar or a dive out of
active duty without deleting anything:
- Its papers keep a 🏺 badge with all their marks, ⭐, 🏷️ notes and digests. Browse them anytime in the
  dashboard's **🏺 Antiques ▾** (📅 Weekly Brief) or **🏺 Past / Antique Dives ▾** (🔎 Topic Dives).
- A retired pillar's unreviewed candidates go back to the corpus. Its keywords leave `config.json` (a copy is
  kept in `output/_system/retired_pillars_config.json`), and the pillars after it move up one number.
- A pillar you add later with the same number never mixes with the old papers. A retired dive comes back with
  ↺ Restore (`--unretire-topic`).
- **↺ Restore a pillar** (Step 3 → 🏺 Retired / Antique Pillars, or
  `--unretire-pillar KEY --rescore --seed-pillars 5 --no-claude`): it comes back as the last pillar with its label,
  saved keywords and papers. **🗑 Drop Antique Tag** (`--drop-antique-pillar KEY`) forgets the 🏺 tag instead.
- **🗑 Delete a pillar** (`--delete-pillar N`): like Retire, but without an 🏺 Antiques collection. Unreviewed
  candidates go back to the corpus; papers you ✅ selected, ⭐ cited, 🏷️ noted or 📌 pinned stay (Selected and Cite
  views), without a pillar. Its keywords are copied to `output/_system/deleted_pillars_config.json`.
- **Every pillar can be retired, deleted, renamed or moved** (at least one stays). When numbers change, papers
  filed by a digest's "Pillar:" line keep their pillar, so nothing is re-digested.

**🏺 Retire**（STARTUP.html，或 `--retire-pillar N` / `--retire-topic <slug>`）停用方向或专题，不删除任何内容：\
论文保留 🏺 标记及全部标注、笔记和摘要，可在仪表盘的 🏺 Antiques ▾ / 🏺 Past / Antique Dives ▾ 中随时查看；\
之后新增的同编号方向不会与旧论文混在一起。专题可用 ↺ Restore 恢复。

### Sharing and data repos from the terminal
*在终端中共享与同步数据仓库*

```bash
python briefing.py --export-share                       # output/paper_store_clean_share.sqlite
python briefing.py --export-share D:/share/radar.sqlite    # or any path (also: "share_db" under "paths")
python briefing.py --init-data-repo your-name/my-paper-radar-data   # = ✨ Create / Init My Private Repo
python briefing.py --pull-data-repo                     # = 📥 Read / Pull Shared Repos
python briefing.py --sync-data-repo                     # the sync half of 🔄 Full Sync
python briefing.py --clone-data-repo                    # clone data_repo.remote_url into ../<repo name> if missing
python briefing.py --friday-upload                      # Friday slot 2: --sync, then --sync-data-repo
python briefing.py --merge-store classmate.sqlite --peer alice   # bring in someone else's store file
python briefing.py --adopt-external                     # later: take the ones that fit your pillars
```

- `--export-share` writes a clean copy (also every Friday, when the weekly report is finalized);
  `--include-curation` keeps your marks, notes, pillars and scores, for a co-maintainer who should see them
  (the text check still runs). A classmate puts the file in their folder as `paper_store.sqlite`.\
  `--export-share` 写出干净的共享副本（每周五也会自动更新）。
- `--merge-store` opens the other file read-only; with `--peer NAME` it also builds that person's read-only
  dashboard page, and their marks are kept in a separate `peer_curation` table.\
  `--merge-store` 以只读方式打开对方的文件；加 `--peer NAME` 时会生成对方的只读面板。

### All commands
*全部命令*

| Command | What it does |
|---|---|
| `python briefing.py` | Weekly radar: collect, score, update this week's report |
| `python briefing.py --rescore` | Re-score every paper after a keyword change (0 calls) |
| `python briefing.py --seed-pillars N` | Put the best papers of each pillar on the radar now: at least N this week, and up to 10 unreviewed |
| `python briefing.py --topic "..."` | Topic deep-dive (local + OpenAlex [+ IEEE]) |
| `--replace-topic SLUG` | With `--topic`: replace that saved dive (✏️ Edit / Re-run); without it a dive whose title matches an older one is saved next to it |
| `python briefing.py --recall "..."` | Search the local store only |
| `--min-year YYYY` / `--split-year YYYY` | With `--topic` / `--recall`: ignore older papers / move the classics–recent boundary, this run only |
| `python briefing.py --retire-topic SLUG` / `--unretire-topic SLUG` | 🏺 Retire a topic dive (everything kept) / ↺ restore it |
| `python briefing.py --drop-topic SLUG` | Delete a topic dive (its papers, marks and report files stay) |
| `python briefing.py --retire-pillar N` | 🏺 Retire pillar N: papers keep a 🏺 badge, keywords backed up, later pillars move up one |
| `python briefing.py --unretire-pillar KEY` / `--drop-antique-pillar KEY` | ↺ Restore a retired pillar (add `--rescore --seed-pillars 5`) / 🗑 forget its 🏺 tag |
| `python briefing.py --delete-pillar N` | 🗑 Delete pillar N (no antique; ✅ / ⭐ / 🏷️ / 📌 papers stay) |
| `python briefing.py --add "<DOI or title>" [--pillar N] [--cite]` | Pin a paper you care about |
| `python briefing.py --cite / --select / --archive "<DOI or title words>"` | Mark papers from the terminal |
| `python briefing.py --sync` | Apply 💾 Save Marks exports, refill each pillar to 10, rewrite the dashboard |
| `python briefing.py --export-share [DST] [--include-curation]` | Write the clean share copy of your store now (also every Friday) |
| `python briefing.py --merge-store OTHER.sqlite [--peer NAME]` | Merge someone else's store: fill gaps, new papers as `external` |
| `python briefing.py --adopt-external` | Move external papers that fit your pillars into your archive |
| `python briefing.py --sync-data-repo` | Sync with a shared corpus repo: fetch, merge, export, push if the remote gains (Fridays at `upload_time` via `--friday-upload`) |
| `python briefing.py --clone-data-repo` | Clone `data_repo.remote_url` into `../<repo name>` if there is no clone yet, and set `paths.data_repo_dir` |
| `python briefing.py --init-data-repo OWNER/NAME` | Create (with `gh`) or clone your own private data repo, push the protocol files, set `remote_url` |
| `python briefing.py --pull-data-repo` | Read only: fetch your data repo and every `read_repos` entry, run the domain check, merge only your data repo and repos with `merge_corpus` (no push) |
| `python briefing.py --plan-keywords "SEEDS; SEEDS"` | 0-token keyword & weight plan from your anchors and seed words (prints it; 🪄 in `STARTUP.html` applies it) |
| `python briefing.py --gui [PORT]` | Setup & Control Center in your browser (`Start_Radar_GUI.cmd` / `.command` do the same) |
| `python install.py --doctor` | Environment health report (Python, Git, folder, network, optional extras) with fix commands |
| `python install.py --setup` | Two optional questions (shared repo URL, e-mail), clone the shared repo, open the Control Center |
| `python briefing.py --lineage` | Conference ↔ journal links for every catalog paper |
| `python briefing.py --finalize` | Finalize this week's report now |
| `python briefing.py --friday` | Friday slot 1: pull the shared repos, then finalize the week (no upload; only once per day) |
| `python briefing.py --friday-upload` | Friday slot 2: `--sync`, then `--sync-data-repo` |
| `python briefing.py --apply-schedule` | Register the Friday slots from `config.json` → `schedule` as OS tasks (= ⏰ Save & Apply) |
| `python briefing.py --check-updates` | Print whether GitHub has a new radar version and your shared repos new commits |
| `python briefing.py --self-update` | Update the radar code from GitHub (= ⬆️ Update Radar Now; refuses if your own edits are in the way) |
| `--no-auto-sync` | With a Friday run: don't pull the shared repos first |
| `--no-claude` | Add to any command: no AI calls (digests are 🧮 0-token drafts, no synthesis) |
| `--claude-mode draft\|hybrid\|full` | This run only: the digest mode (overrides `config.json` → `claude.mode`) |
| `python briefing.py --refine DOI` | ✨ AI Refine: one full Claude digest for this paper now |
| `python briefing.py --check-claude` | One tiny Claude test call; if it works, upgrade the 🧮 fallback drafts to full digests |
| `python briefing.py --ai4ic-scan` | 🤖 AI4IC board now: rescan the store, search arXiv / OpenAlex, refill and digest the board, write `AI4IC_BOARD.md` / `.html` |
| `python briefing.py --ai4ic-refresh` | 🤖 AI4IC: re-score with the tracks / keywords / VIPs, pin `ai4ic.anchors`, re-rank the board (0 tokens, no search) |
| `python briefing.py --ai4ic-lineage` | 🤖 AI4IC: OpenAlex references / key prior work, citation trail, arXiv preprint → venue links, then the refresh (0 IEEE calls) |
| `python briefing.py --add <DOI or arXiv id> --ai4ic [--cite]` | Pin a paper on the 🤖 AI4IC board (e.g. `2401.12345`) |
| `python briefing.py --draft-eval` | 0 tokens, changes nothing: the 🧮 drafts compared with your stored Claude digests (accuracy, routing, token estimate) |
| `--dry-run` | Work on a copy of the store, write to `output/_archive/_dryrun/` |

---

## Project layout
*目录结构*

| Path | What it is |
|---|---|
| `config.json` | Your settings: pillars, keywords, venues, anchors (not in Git, created from the template)<br>你的配置（不在仓库中） |
| `config.example.json` | The starter template and the defaults for any key your `config.json` lacks<br>模板与默认值 |
| `config_file.py` | Creates `config.json` from the template, merges it over the defaults |
| `briefing.py`, `briefing_main.py` | The command behind every button: `briefing.py` checks for Python 3.8+ (readable by any Python, even 2), `briefing_main.py` is the radar<br>运行入口 |
| `CITATION.cff` | Citation metadata (GitHub's "Cite this repository") |
| `scorer.py`, `presets.py` | v3.0 score boosters (coupling, taste) and domain presets |
| `keyword_planner.py` | 🪄 0-token keyword & weight planner (`--plan-keywords`, STARTUP.html Auto-Plan) |
| `drafter.py` | 🧮 0-token digest drafts, the 🔍 Hybrid audit (routing, prompt, checks) and `--draft-eval` (v3.4.0)<br>0 token 摘要草稿与混合审核 |
| `retire.py` | 🏺 Retire as Antique, ↺ Restore and 🗑 Delete: pillars (`--retire-pillar`, `--unretire-pillar`, `--delete-pillar`) and topic dives (`--retire-topic`) |
| `run_lock.py` | One run at a time: `.run.lock` and `.run.log` (not in Git)<br>运行锁 |
| `Start_Radar_GUI.cmd`, `Start_Radar_GUI.command`, `control_center.py` | The Setup & Control Center (`output/STARTUP.html`, `--gui`)<br>控制中心 |
| `install.ps1`, `install.sh`, `Install_Radar.cmd`, `Install_Radar.command`, `install.py` | One-command installer (Git, Python, clone, setup) and `--doctor`<br>一键安装与环境检查 |
| `fetcher.py`, `topic.py`, `relations.py`, `pins.py` | Collection, scoring, deep-dives, lineage, pinning |
| `venues.py` | 📚 Watched venues: the Quick-Pick Catalog, the venue / pattern checks, the live Crossref + OpenAlex check |
| `data_repo.py` | Private shared data repos: clone, pull, sync, peer overlays (`peers/<id>.json`), `read_repos` |
| `arxiv_source.py` | The optional arXiv feed (`config.json` → `arxiv`), also used by the 🤖 AI4IC board |
| `ai4ic.py` | 🤖 AI4IC rolling board (`config.json` → `ai4ic`, `--ai4ic-scan`; v3.5.0; Engineering Focus Tracks, anchors and the citation trail since v3.6.0–v3.7.0) |
| `claude_health.py` | Claude sign-in / call health, the 🟡 SYNC alert and the draft-upgrade backlog (v3.5.1) |
| `catalog.py`, `html_renderer.py`, `curation.py` | Master table, BibTeX, dashboard, ✅/⭐/🗄️ marks |
| `store.py`, `paths.py`, `env_guard.py` | Paper store, output paths (`./output`), portable mode |
| `vpn_checker.py` | Optional campus-VPN check for your own institution (`--require-vpn`, `--fetch-pdf`; set up in `config.json` → `vpn`) |
| `paper_store.sqlite` | The paper database (not in Git)<br>数据库（不在仓库中） |
| `output/` | Everything generated (not in Git)<br>生成的所有文件 |

## Updating
*更新*

```bash
git pull
```

Or click **⬆️ Update Radar Now** when `STARTUP.html` shows 🚀 New Radar Version Available (the same pull;
`python briefing.py --self-update` from a terminal). It refuses, changing nothing, when your own edits to the
code are in the way.

An old copy that isn't a Git folder (a ZIP download)? **⬆️ Update Radar Now** turns it into a clone in place
(your `config.json`, `paper_store.sqlite` and `output/` stay). Or `git clone` the repo once (see the Quick
Start) and move those three into the new folder.

Your `config.json`, store and `output/` are not in Git, so a pull never touches them. When a new version
adds a setting to `config.example.json`, the scripts use its default until you set it in your own
`config.json`. Nested sections merge key by key (your values win); lists, and your keyword, synonym and
conference maps, are always taken whole from your file.

（旧副本不是 Git 文件夹（例如 ZIP 下载）？先按快速开始 `git clone` 一次，再把 `config.json`、`paper_store.sqlite` 和
`output/` 移到新文件夹中。）
`config.json`、数据库和 `output/` 都不在 Git 中，`git pull` 不会改动它们；新版本在 `config.example.json` 中新增的
设置会以默认值自动生效，你的设置始终优先。

**One-time step for clones from before 2026-11-11** (when `config.json` was still in Git). The pull that
removes it from Git would otherwise stop with "Your local changes … would be overwritten", or delete your
file. Save your settings first, then put them back:

**2026-11-11 之前克隆的仓库需要一次性操作**（当时 `config.json` 还在 Git 中）：先备份，拉取后再恢复。

```bash
cp config.json config.local.json      # Windows: copy config.json config.local.json
git checkout -- config.json
git pull
cp config.local.json config.json      # Windows: copy config.local.json config.json
```

`config.local.json` is ignored too; keep it as a backup or delete it. If you had **committed** your
`config.json`, the pull reports a conflict on it instead; your file is still in the folder, so finish with
`git rm --cached config.json` and `git commit --no-edit`.

如果你曾提交过自己的 `config.json`，拉取时会提示冲突；文件仍在目录中，运行 `git rm --cached config.json` 和
`git commit --no-edit` 即可。

<a name="call-for-co-maintainers"></a>
## 🤝 Call for Co-Maintainers & Domain Leads
*招募共同维护者与领域负责人*

Engineer Paper Radar began as IC Paper Radar, one PhD student's radar for sensor interfaces and
ultra-low-power circuits. Since v3.0 it can follow any field. **We are looking for researchers who want to
own a domain**:

| Domain | What a lead would add |
|---|---|
| RF / mmWave / wireless | venues (IMS, RFIC, JSSC RF), keywords, an `rf_mmw` preset |
| Power management / PLLs & clocking | DC-DC / LDO / PLL keywords, flagship venues |
| Digital / AI accelerators / architecture | ISSCC digital, VLSI, ISCA / MICRO via OpenAlex, an architecture preset |
| BioMed / PubMed | better `bio_med` cues and PubMed terms, clinical-trial registries |
| Chemistry / materials | `chem_mat` venues, characterization cues, ChemRxiv as a source |
| Robotics / control | `general_eng` venues (ICRA, IROS, CDC), hardware-test cues |

**How to contribute:**
- **A domain preset** is one entry in `presets.py`: its badge words, evidence cues and starter venues, plus
  optional prompt passages.
- **A source connector** is one function in `fetcher.py` registered in `SOURCES` (see `pubmed_venue`,
  `biorxiv_venue`).
- **The workflow:** open a PR against `main` (see "Contributing" below). The required **PR audit** check
  compiles everything and keeps personal settings, paths, IPs and keys out of the repo, so a first PR is
  safe to send.

我们正在招募各领域的共同维护者（射频/毫米波、电源/PLL、数字/AI 加速器、生物医学、化学/材料、机器人）。新增一个领域
预设只需在 `presets.py` 中添加一项；新增一个数据源只需在 `fetcher.py` 的 `SOURCES` 中注册一个函数。欢迎提交 PR，
自动化的 PR audit 会帮你检查。

### 🏆 Contributors Hall of Fame
*贡献者名人堂*

| Contributor | Contribution |
|---|---|
| **[@Daidingxx](https://github.com/Daidingxx)** | PR #2: the optional arXiv feed (`arxiv_source.py`, merged as `2b1d73f`); PR #3: found and diagnosed the Python 3.11 `SyntaxError` (a 3.12-only f-string), which led to the v3.0.9 Python 3.8+ fix; and the first peer radar on the shared corpus |
| **[@jdong-p](https://github.com/jdong-p)** | Author and maintainer |

<a name="citation"></a>
## 📖 Citation
*引用*

If Engineer Paper Radar helps your research, please cite it. GitHub's **"Cite this repository"** button (from
`CITATION.cff`) gives APA and BibTeX, or copy this:

如果本工具对你的研究有帮助，欢迎引用：

```bibtex
@software{jdong_engineer_paper_radar_2026,
  author    = {jdong-p},
  title     = {{Engineer Paper Radar: Automated Literature Intelligence, Verification Filtering, and Federated Curation}},
  year      = {2026},
  version   = {3.8.4},
  url       = {https://github.com/jdong-p/engineer-paper-radar},
  license   = {MIT},
  note      = {Contributors: Daidingxx}
}
```

## Contributing
*参与开发*

`main` is protected: nobody pushes to it directly, and it can't be force-pushed or deleted. Every change
goes in through a **pull request with one approving review** from the maintainer.

`main` 分支受保护：不能直接推送、强制推送或删除；所有修改都通过 Pull Request，经维护者批准一次后合并。

- **Collaborators** (write access): push a branch and open a PR, no fork needed.
- **Everyone else:** fork the repo, push to your fork, and open a PR from there.
- **Your `config.json` can't end up in a PR:** Git ignores it. A new setting goes into
  `config.example.json` with a blank or neutral default, and the code should read it with that default.\
  你的 `config.json` 被 Git 忽略，不会进入 PR；新增设置写入 `config.example.json` 并给出空值或中性默认值。
- **PR audit** (required check, `.github/workflows/pr_audit.yml`): every `.py` file must compile;
  `config.example.json` must keep its personal settings blank (`pillars`, keywords, anchors,
  `data_repo.peer_id`, `paths.data_repo_dir`, VPN and sync hosts…); no `config.json` /
  `config.local.json` / `.sqlite` / `.db` / `.env` / key / log file, `output/` or `peers/`, no file over
  1 MB; no added line with a personal path (`C:\Users\<name>`), private IP, e-mail address or key-like
  string. Changes under `.github/` are merged by the maintainer only.\
  PR 审计（必需检查）：代码须能编译；`config.example.json` 的个人设置须保持为空；不得包含 `config.json`、
  数据库、密钥、日志、个人路径或邮箱。

```bash
git switch -c fix/short-description
git commit -am "Describe the change"
git push -u origin fix/short-description
gh pr create --base main --fill        # or open the PR on github.com
```

Using Claude Code? Ask it to work on a new branch and open a PR; it won't be able to push to `main`.
After the merge, `git switch main && git pull` before starting the next branch.

使用 Claude Code 时，让它在新分支上修改并创建 PR；合并后先 `git pull` 再开始下一个分支。

The shared corpus (`--sync-data-repo`) lives in a separate repo and isn't affected by this rule.

共享论文库（`--sync-data-repo`）在另一个仓库中，不受此规则影响。

## Notes
*说明*

- **No PDFs:** digests and scores use titles and abstracts only. Read the paper before citing its numbers.\
  不读取 PDF，摘要与评分只基于标题和摘要；引用数据前请阅读原文。
- **Reports are in English** (academic convention).\
  报告统一使用英文。
- **Reset:** delete `output/` and click **▶ Run & Update Dashboard** (or run `python briefing.py --rescore`);
  the store keeps every paper.\
  重置：删除 `output/` 后点击 **▶ Run & Update Dashboard**（或运行 `--rescore`），数据库中的论文不会丢失。
- **Dedicated machine (optional):** set `"portable_mode": false` and `"host_lock": "<hostname>"` in
  `config.json` to stop the scripts from running on other computers that sync the same folder.

## Troubleshooting
*常见问题*

| Symptom | Fix |
|---|---|
| `[SETUP REQUIRED] No research pillars configured in config.json!` | Add pillars and keywords in `STARTUP.html` (Quick Start, Step 2) |
| `[TIP] Local paper store is currently empty.` | See "Where the papers come from" (request the database, 🌐 Fetch New Papers Now, or a collaborator's repo) |
| `json.decoder.JSONDecodeError` | `config.json` isn't valid JSON (a missing comma or quote); 💾 Save Config in `STARTUP.html` always writes valid JSON |
| `[INFO] No IEEE_API_KEY set` | Not an error: the free OpenAlex + Crossref mode is in use |
| `HTTP Error 429` from OpenAlex | OpenAlex's daily free budget is used up; the run continues and retries next time. Setting `contact_email` helps |
| `python` not found / opens the Microsoft Store (Windows) | `winget install Python.Python.3.12`, or Python 3.8+ from python.org with "Add python.exe to PATH" (the launcher also tries `py`) |
| `needs Python 3.8 or newer. Found: Python 3.7…` | Install a current Python: `winget install Python.Python.3.12` (Windows) or `brew install python` (macOS), then open a new terminal |
| `SyntaxError` in `briefing.py` on Python 3.8–3.11 | Your copy is older than v3.0.9 (v3.0–v3.0.8 needed Python 3.12). Update it with `git pull` (an old ZIP copy: `git clone` once, see [Updating](#updating)); your Python is fine |
| `xcrun: error` (macOS) | Install Python from python.org, or run `xcode-select --install` once |
| No pillar pills under 📅 Weekly Brief | Click **▶ Run & Update Dashboard** after changing pillars |
| A 🏷️ note or click didn't reach `MASTER_TABLE.md` | 💾 Save Marks on the dashboard, then any run (or `python briefing.py --sync`) |
| `STARTUP.html` shows **⚪ Static** and the buttons only show commands | It was opened as a file: start `Start_Radar_GUI.cmd` / `.command` (or `python briefing.py --gui`) |
| macOS: "Start_Radar_GUI.command can't be opened" | Right-click → Open once; if it isn't executable, run `chmod +x Start_Radar_GUI.command` |
| Not sure what's missing or broken | `python install.py --doctor` (Windows: `py -3 install.py --doctor`) lists each check with its fix |
| PowerShell: `ParserError: Unexpected token` after a quoted path such as `"C:\Program Files\Python312\python.exe" briefing.py` | PowerShell reads a line starting with `"…"` as text. Put `& ` in front: `& "C:\Program Files\Python312\python.exe" briefing.py …` (or just use `py -3 briefing.py …`) |
| ⏰ Save & Apply: `FAILED … Access is denied` | That task was created from an Administrator terminal, so Windows only lets an Administrator change it. Run once in an Administrator PowerShell, in the radar folder: `py -3 briefing.py --apply-schedule` |
| ⬆️ Update Radar Now: "not updated: local changes or local commits are in the way" | You edited the code. `git status` shows what; `git stash`, update, then `git stash pop` (or keep your version). Nothing was changed |
| The 🔔 / 🚀 banner doesn't appear, or 🔍 Check Updates says "GitHub not reachable" | Offline, behind a proxy, or Git can't sign in to a private repo (sign in once with a 📥 Read). The radar works the same without it |
| Full Sync: `Please tell me who you are` (older versions) | Update; the sync now commits as your `peer_id` when Git has no name/e-mail set |
