# PaperOrchestra (Google, arXiv 2604.05018, Apr 2026) — notes for Linkup agent

Source: .context/paper/paperorchestra.pdf (65 pages, read in full). Code: github.com/google-research/paper-orchestra

## Pipeline (5 steps; 2 and 3 run in parallel), ~60-70 LLM calls, ~40 min/paper
1. Outline agent (1 call) -> JSON plan: figure plan, literature search strategy (intro = broad context 10-20 papers, 3-5 queries; related work = 2-4 method clusters, 30-50 papers, each with hypothesis + "limitation" queries + bridge), section plan with exhaustive citation_hints (one per dataset/metric/baseline; "don't guess authors, describe the thing instead").
2. Plotting agent (~20-30 calls): generate image, VLM critic, redraw loop.
3. Lit review agent (~20-30 calls): Gemini-3-Flash + Google Search proposes candidate papers (10 parallel workers) -> each verified sequentially against Semantic Scholar (fuzzy title match >70, year bonus, must have abstract, must predate cutoff) -> dedupe by ID -> citation registry/BibTeX. Writer may cite ONLY verified papers and must use >=90% of them.
4. Section writing (1 big call) using outline + citation map + logs; "use exact numbers from the log".
5. Refinement (~5-7 calls, max 3 rounds): simulated reviewer scores the draft; keep a revision only if score goes up (or ties with non-negative sub-scores); revert and stop on any drop.
   - Reward hacking found: refiner listed fake "limitations" to please the reviewer -> banned. Told to ignore reviewer requests needing data it doesn't have (prevents fabrication).

## Results (self-reported)
- Refinement ablation: refined beats unrefined 79-81% of the time, 0% losses.
- Single-call baseline: ~10-11 citations vs ~46-48 for PaperOrchestra (human papers ~59). Baselines' F1 looks fine only because few citations = high precision.
- Human eval: 11 researchers, 180 pairs. Judge vs human correlation: overall quality r=0.57-0.65; lit review r=0.09 (Gemini) / 0.28 (GPT-5) -> LLM judges reward formatting, humans reward dense facts.

## Eval methods worth copying
- Side-by-side judge, both orderings; win = 2 wins or win+tie; temp 0; two judge families; report inter-judge agreement.
- Rubric with anchors, hard caps, penalties, strict JSON ("anti-inflation").
- Must-have (P0) vs nice-to-have (P1) ground-truth items; precision/recall per tier.
- Benchmark built by reverse-engineering inputs from known outputs (gives ground truth); time cutoff + anti-memorization prompt.
- Latency: trimmed mean (drop max/min) over 10 runs, single worker; count LLM calls.
