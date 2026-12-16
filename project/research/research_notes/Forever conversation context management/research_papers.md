# Long-running conversations with language models: what the research says

Scope: rolling (recursive) summaries, layered and long-term memory for chat, and how they are tested.
Covers papers from 2022 to late 2026. Every number below names the test set ("benchmark") and the setting it comes from. Numbers from different papers are rarely comparable: each paper picks its own answering model, its own grading model ("LLM judge") and its own subset of questions.

Terms used once and then freely:
- **Full context**: send the whole stored conversation to the model every time.
- **Rolling / recursive summary**: the model rewrites one running summary from the old summary plus the newest messages.
- **Retrieval**: store the raw messages, search them, and send only the best matches.
- **Fact memory**: a model pulls short facts ("Anna is allergic to nuts") out of the conversation and stores those instead of the raw text.
- **Oracle**: the model is given only the conversations that contain the answer. It is the upper bound for "found the right material".

---

## 1. Rolling / recursive summarisation, and evidence of loss or drift over repeated passes

### Takeaway
Rolling summaries beat having no memory and beat a plain short window on short chit-chat tests (2023), but on every fact-recall benchmark since 2024 they score below retrieval over the raw messages and below full context, often far below. Researchers name repeated summarisation as a source of compounding loss; a direct measurement of decay over many passes inside a conversation memory was not found. Indirect evidence from repeated rewriting (translation, rephrasing) shows distortion grows with each pass.

### Cited Findings
- **Wang et al., "Recursively Summarizing Enables Long-Term Dialogue Memory in LLMs"** (arXiv Aug 2023; accepted by *Neurocomputing*; v4 Aug 2025). The model first summarises small parts of the dialogue, then writes each new summary from the old summary plus the next part. The summary is capped at 20 sentences in the prompt. Tested on Multi-Session Chat (MSC) and CareCall (a health check-in dataset), using sessions 4–5. Those dialogues are short: MSC session 5 averages about 1,599 tokens. — [arXiv 2308.15022](https://arxiv.org/html/2308.15022v4)
  - MSC session 5, ChatGPT (gpt-3.5): F1 word overlap 19.41 (no memory) → 20.48 (rolling summary); MemoryBank 20.28; MemoChat 18.93. Human rating of consistency (0–2 scale): 1.32 → 1.45. — [same](https://arxiv.org/html/2308.15022v4)
  - GPT-4 as grader, consistency score (1–100): ChatGPT 75.48 vs rolling summary 84.76. Head-to-head against MemoryBank, rolling summary wins 48.2%, loses 11.9%. — [same](https://arxiv.org/html/2308.15022v4)
  - Ablation: a model-written summary scored the same as a human-written ("gold") memory (F1 20.48 vs 20.46); no memory scored 18.94. — [same](https://arxiv.org/html/2308.15022v4)
  - Errors in the generated memory (manual check of 100 dialogues, last session): made-up facts 2.7%, wrong relationships 3.2%, missing details 3.9% — about 9.8% in total. The authors call this acceptable but do not measure how errors build up across successive rewrites. — [same](https://arxiv.org/html/2308.15022v4)
  - All inputs were under 4k tokens, so the paper does not test long conversations. With ChatGPT-16k, adding the summary lowered F1 (19.92 → 19.29) while raising GPT-4-graded consistency (79.20 → 92.44). — [same](https://arxiv.org/html/2308.15022v4)
- **MemGPT paper (Packer et al., arXiv Oct 2023)**: on its Deep Memory Retrieval (DMR) test, a baseline that sees only "a lossy summary of the past five conversations" scored 35.3% (GPT-4 Turbo), 32.1% (GPT-4), 38.7% (GPT-3.5 Turbo). MemGPT, which can search the full stored history, scored 93.4%, 92.5% and 66.9%. — [arXiv 2310.08560](https://arxiv.org/html/2310.08560)
- **Zep paper (Rasmussen et al., arXiv Jan 2025)**, same DMR test: "conversation summaries" 78.6% (gpt-4-turbo) and 88.0% (gpt-4o-mini), versus full conversation 94.4% and 98.0%. — [arXiv 2501.13956](https://arxiv.org/html/2501.13956)
- **SeCom (Pan et al., arXiv Feb 2025)**, LoCoMo with GPT-4-graded score: summary memory 53.87, rolling summary 56.25, full history (13,330 tokens) 54.15, retrieval of single turns (keyword search, BM25) 65.58, retrieval of whole sessions (BM25) 63.16, SeCom (retrieval of topic segments) 71.57. On Long-MT-Bench+: summary memory 63.42, rolling summary 62.96, full history 63.85, turn retrieval 82.85–84.91, SeCom 88.81. The authors blame "the loss of crucial details during the process of converting dialogues into summaries". — [arXiv 2502.05589](https://arxiv.org/html/2502.05589)
- **LoCoMo paper (Maharana et al., ACL 2024)**: with GPT-3.5-turbo-16k answering, retrieving top-5 session summaries scored F1 32.5, top-5 raw dialogue turns 31.7 (top-25: 35.8), top-5 "observations" (short statements about each speaker, i.e. fact memory) 41.4. Session summaries reach high retrieval recall (up to 90.7 at top-10) but barely improve answers: the facts needed are not in the summary. — [arXiv 2402.17753](https://arxiv.org/html/2402.17753)
- **"Fidelity Before Structure" (Tao An, arXiv; v1 Dec 2025 titled "CogCanvas", v4 Jul 2026, single author, not peer reviewed).** Same retrieval pipeline, gpt-4o answering, gpt-4o-mini grading:
  - LoCoMo (categories 1–3, 699 questions): verbatim chunks 43.9%, model-extracted facts plus graph 28.0%, rolling summary (compress every 40 turns, keep last 5 verbatim) 5.7%, last 5 turns only 5.0%, full context 59.9%.
  - LongMemEval-S: verbatim chunks 67.4%, extracted facts 45.4%, last 5 turns 11.8%.
  - Conclusion: verbatim text beats lossy extraction by 15.9 and 22.0 points; structure should sit on top of verbatim text, not replace it. — [arXiv 2601.00821v4](https://arxiv.org/html/2601.00821v4)
  - The v1 version coined "recursive information decay" (each pass dilutes the original) and said dates are lost first, but measured only one compression event, not repeated passes. — [arXiv 2601.00821v1](https://arxiv.org/html/2601.00821v1)
- **"LLM as a Broken Telephone" (Mohamed et al., ACL 2025)**: when a model repeatedly rewrites its own output (chains of translation and rephrasing), "distortion accumulates over time", depending on language and chain complexity. It can be reduced by prompting but not removed. — [arXiv 2502.20258](https://arxiv.org/abs/2502.20258)
- A clinical-notes study (arXiv May 2026): over five rounds of a model rephrasing its own output, performance on a downstream coding task fell steadily, not suddenly; fine details were lost. — [arXiv 2605.17775](https://arxiv.org/pdf/2605.17775) (seen only as a search summary)
- Several 2025–2026 papers state, as motivation, that summarising at fixed intervals causes "irreversible information loss" and "compounding errors" (Adaptive Focus Memory, arXiv 2511.12712; C-DIC, arXiv 2606.12411). These are claims in introductions, not measurements. — [arXiv 2511.12712](https://arxiv.org/html/2511.12712v1); [arXiv 2606.12411](https://arxiv.org/pdf/2606.12411)

### Inferences
- The 2023 positive result for rolling summaries was measured on short chit-chat (under 4k tokens) with fluency and consistency metrics. Later fact-recall tests (DMR, LoCoMo, LongMemEval) consistently put summaries at or below full context, and well below retrieval of raw text.
- A summary works as a "gist" (tone, ongoing topics), not as a store of facts. Specific names, numbers and dates drop out first.
- Because summaries are rewritten from the previous summary, any fact dropped once is gone for good unless the raw messages are also kept somewhere searchable. MemGPT's own design keeps all evicted messages in searchable storage for this reason.

### Gaps
- No paper found that measures fact survival after 10, 50 or 100 successive summary rewrites of one conversation. The "decay over passes" claim rests on analogy (Broken Telephone, clinical rephrasing) and single-pass experiments.
- The exact per-iteration numbers of the Broken Telephone paper were not retrieved (only the abstract).

---

## 2. Memory architectures: what each does and what it showed

### Takeaway
Most systems combine three parts: a short verbatim window of recent turns, a compact always-present summary or profile, and a searchable store of older material. The best results from 2025–2026 come from systems that keep raw or near-raw text searchable, add dates, and pull facts out as an index rather than as a replacement.

### Cited Findings
- **MemGPT (Packer et al., 2023; now Letta)**. Prompt split into fixed instructions, an editable "working context" block, and a first-in-first-out message queue whose first entry is a rolling summary of evicted messages. At about 70% of the context window the model gets a "memory pressure" warning; at 100% about half the window's worth of messages is evicted, folded into the rolling summary, and kept in searchable "recall storage". A separate "archival storage" holds any text. DMR: 93.4% with GPT-4 Turbo vs 35.3% for a summary-only baseline. — [arXiv 2310.08560](https://arxiv.org/html/2310.08560)
- **Generative Agents (Park et al., UIST 2023)**. Keeps a full natural-language "memory stream" of everything observed; retrieval scores each memory by recency, importance and relevance; "reflection" periodically writes higher-level conclusions back into the stream. Believability ratings by 100 human judges (TrueSkill μ): full system 29.89, no reflection 26.88, no reflection or planning 25.64, human-written crowdworker 22.95, no memory/reflection/planning 21.21. — [arXiv 2304.03442](https://arxiv.org/pdf/2304.03442); figures as reported by [alphaXiv overview](https://www.alphaxiv.org/overview/2304.03442v2)
- **MemoryBank (Zhong et al., AAAI 2024)**. Stores past conversations, daily summaries and a user profile; uses a forgetting curve (Ebbinghaus) so unused memories fade. In the rolling-summary paper's MSC test it scored F1 20.28 vs 20.48 for rolling summary. — [arXiv 2305.10250](https://arxiv.org/abs/2305.10250); comparison from [arXiv 2308.15022](https://arxiv.org/html/2308.15022v4)
- **LongMem (Wang et al., NeurIPS 2023)** is a model-level memory (a frozen model plus a trained side network that reads cached past states), not a chat memory store; it is not evaluated on multi-session chat benchmarks. — [arXiv 2306.07174](https://arxiv.org/abs/2306.07174)
- **A-Mem (Xu et al., 2025)**. Notes linked to each other in the style of a Zettelkasten, updated as new notes arrive. In Mem0's re-run on LoCoMo it scored 48.38% overall (judge score); in MemoryOS's LoCoMo test it led MemoryOS on multi-hop F1 (45.85 vs 41.15). — [arXiv 2502.12110](https://arxiv.org/abs/2502.12110); [arXiv 2504.19413](https://arxiv.org/html/2504.19413); [arXiv 2506.06326](https://arxiv.org/html/2506.06326)
- **Reflective Memory Management (Tan et al., ACL 2025)**. Summarises at several levels (utterance, turn, session) by topic, then tunes retrieval online using which memories the model actually cited. Reports more than 10% accuracy gain over a no-memory-management baseline on LongMemEval. — [arXiv 2503.08026](https://arxiv.org/abs/2503.08026)
- **MemoryOS (Kang et al., arXiv May 2025)**. Short-term queue of 7 "dialogue pages" (recent exchanges kept verbatim); mid-term topic segments that are evicted by a "heat" score (visits, recency); long-term persona and user knowledge (up to 100 entries each). LoCoMo with GPT-4o-mini: claims average gains of 49.11% F1 and 46.18% BLEU-1 over baselines; single-hop F1 35.27 vs A-Mem 27.02; temporal 20.02 vs 12.14. Removing the mid-term layer hurt most. — [arXiv 2506.06326](https://arxiv.org/html/2506.06326)
- **SeCom (Pan et al., 2025)**. Splits the conversation into topic segments and retrieves segments rather than turns, sessions or summaries; also removes filler words with a compressor (LLMLingua-2), which raised LoCoMo from 59.87 to 69.33. Results in section 1. — [arXiv 2502.05589](https://arxiv.org/html/2502.05589)
- **Mem0 (Chhikara et al., arXiv Apr 2025)**. Extracts facts per message pair, then adds, updates or deletes facts against existing ones; Mem0g adds a graph. LoCoMo results in section 3. — [arXiv 2504.19413](https://arxiv.org/html/2504.19413)
- **Zep / Graphiti (Rasmussen et al., arXiv Jan 2025)**. A knowledge graph with time stamps on each fact (when it became true, when it stopped), built from episodes of raw messages that are kept. LongMemEval results in section 3. — [arXiv 2501.13956](https://arxiv.org/html/2501.13956)
- **HippoRAG (Gutiérrez et al., NeurIPS 2024)** is a graph-based retrieval method for document question answering, not a chat memory; no conversational benchmark results found. — [arXiv 2405.14831](https://arxiv.org/abs/2405.14831)
- **LIGHT (Tavakoli et al., ICLR 2026)**. Three parts: searchable episodic memory, a working memory of recent turns, and a "scratchpad" of key facts gathered over time. Ablation on the BEAM benchmark: at 100K tokens the scratchpad alone was enough (removing retrieval changed nothing); at 10M tokens every part mattered (removing retrieval −8.5%, noise filtering −8.3%, working memory −5.7%, scratchpad −3.7%). Retrieving 15 items worked best; 20 was slightly worse. — [arXiv 2510.27246](https://arxiv.org/html/2510.27246)
- **Mastra Observational Memory (company research post, Feb 2026)**. Two background agents: an "Observer" turns raw messages into dated observation notes once unobserved messages pass a token limit; a "Reflector" condenses the notes when they pass a second limit. Raw messages are replaced by the notes; the notes form an append-only block, so the start of the prompt stays the same between turns and prompt caching keeps working. About 6× compression; average context about 30k tokens. LongMemEval-S: 84.23% (gpt-4o), 93.27% (gemini-3-pro-preview), 94.87% (gpt-5-mini). Not peer reviewed. — [Mastra](https://mastra.ai/research/observational-memory)
- **Hindsight (arXiv Dec 2025)**: LongMemEval-S 91.4% (Gemini 3 Pro), 89.0% (GPT-OSS-120B), 83.6% with GPT-OSS-20B versus 39.0% for that same small model given the full context. — [arXiv 2512.12818](https://arxiv.org/pdf/2512.12818) (via search summary)

### Inferences
- Observational Memory is a rolling summary with three changes that seem to matter: it writes dated notes rather than prose, it appends rather than rewrites (so earlier notes are not repeatedly re-summarised), and it is used with strong current models. It is the main counter-example to "summaries lose to retrieval", and it comes from a vendor.
- The layered pattern (recent verbatim + compact always-present memory + searchable archive) is shared by MemGPT, MemoryOS, LIGHT and Mastra. None of these published a sweep of how large each layer should be.

### Gaps
- MemoryBank, LongMem and A-Mem own result tables were not retrieved; figures above come from other papers' re-runs.
- No independent reproduction of Mastra, Hindsight or Agent Zero Memory scores found.

---

## 3. Benchmarks, and what they show about full context vs summary vs retrieval vs fact memory

### Takeaway
The answer changed with model generation. With 2024 models (GPT-4o), full context over about 115k tokens lost 30–60% of the accuracy the same model reached on the relevant material alone, and good memory systems beat full context. With 2025–2026 models (GPT-5-mini, Gemini 3), full context on LoCoMo and LongMemEval-S is strong (about 82–93%) and beats a fact-only memory by over 30 points; the best memory systems (dated notes or retrieval over near-raw text) still match or exceed it at a fraction of the tokens. On BEAM (up to 10M tokens), conversations no longer fit, and all approaches score low.

### Cited Findings
**The benchmarks**
- **MSC, Multi-Session Chat (Xu, Szlam, Weston, ACL 2022)**: up to 5 sessions of human chit-chat with persona summaries; measures response quality, not fact recall. Its paper found models with retrieval or summary memory beat models limited to recent context. — [arXiv 2107.07567](https://arxiv.org/abs/2107.07567)
- **LoCoMo (ACL 2024)**: 50 conversations, about 300 turns, about 19 sessions (up to 35), about 9k tokens each (other sources quote 16–26k tokens depending on tokeniser and version); 7,512 questions: single-hop, multi-hop, temporal, open-domain, adversarial. Human F1 87.9. — [arXiv 2402.17753](https://arxiv.org/html/2402.17753); token range per [ajayk.sh](https://www.ajayk.sh/blog/agent-memory-systems-2026/)
- **LongMemEval (Wu et al., ICLR 2025)**: 500 hand-made questions on five abilities (information extraction, multi-session reasoning, temporal reasoning, knowledge updates, abstaining when the answer is not there). LongMemEval-S about 115k tokens per question; -M has 500 sessions, about 1.5M tokens. — [arXiv 2410.10813](https://arxiv.org/html/2410.10813)
- **DMR, Deep Memory Retrieval (MemGPT paper, 2023)**: built on MSC, about 60 messages per conversation; Zep's authors call it too easy (full context gets 98.0% with gpt-4o-mini). — [arXiv 2501.13956](https://arxiv.org/html/2501.13956)
- **BEAM (Tavakoli et al., ICLR 2026)**: 100 conversations of 128K, 500K, 1M and 10M tokens; 2,000 questions on ten abilities including contradiction resolution, event ordering and instruction following. — [arXiv 2510.27246](https://arxiv.org/html/2510.27246); [GitHub](https://github.com/mohammadtavakoli78/BEAM)
- **MemoryAgentBench (arXiv Jul 2025, v4 Jun 2026)**: four abilities: accurate retrieval, learning during use, long-range understanding, selective forgetting; finds no current method masters all four. — [arXiv 2507.05257](https://arxiv.org/abs/2507.05257)
- **PersonaMem v2** (used in a 2026 cost study below) tests staying consistent with a user's persona. — [arXiv 2603.04814](https://arxiv.org/html/2603.04814)

**Full context with 2023–2024 models**
- LoCoMo, GPT-3.5-turbo-16k by context size: F1 24.1 (4K), 25.2 (8K), 33.5 (12K), 37.8 (16K). More context helped, but adversarial-question F1 fell from 13.1 to 2.1: more made-up answers. Best retrieval (fact "observations", top-5) 41.4. — [arXiv 2402.17753](https://arxiv.org/html/2402.17753)
- LongMemEval-S, oracle vs full history (no note-taking step): GPT-4o 87.0% → 60.6% (−30%); Llama 3.1 70B 74.4% → 33.4% (−55%); Llama 3.1 8B 71.0% → 45.4%; Phi-3 14B 70.2% → 38.0%. — [arXiv 2410.10813](https://arxiv.org/html/2410.10813)
- LongMemEval, commercial assistants (97-question subset): reading the history offline with GPT-4o 91.8%; ChatGPT memory (GPT-4o) 57.7%; Coze (GPT-4o) 33.0%. — [arXiv 2410.10813](https://arxiv.org/html/2410.10813)

**Memory design results inside LongMemEval (2024)**
- Storing single rounds (one user message + reply) beat storing whole sessions. Replacing raw rounds/sessions with summaries or extracted facts generally lowered accuracy; the exception was multi-session reasoning, where facts helped. — [arXiv 2410.10813](https://arxiv.org/html/2410.10813)
- Using extracted facts as extra search keys while still returning the raw round: recall@5 0.582 → 0.644; GPT-4o accuracy 0.615 → 0.657. On average +9.4% recall and +5.4% accuracy. — [same](https://arxiv.org/html/2410.10813)
- Adding a time range to the search query for time questions: recall +11.3% (rounds), +6.8% (sessions) with GPT-4o; a small model (Llama 3.1 8B) could not do this reliably. — [same](https://arxiv.org/html/2410.10813)
- How the model reads retrieved material matters: up to 10 points difference for GPT-4o with perfect retrieval; best was taking notes first ("Chain-of-Note") with JSON formatting. — [same](https://arxiv.org/html/2410.10813)

**Fact memory vs full context vs retrieval (2025)**
- Mem0 paper, LoCoMo (adversarial category dropped), judge score, gpt-4o-mini: full context 72.90% (about 26k tokens per question; p95 latency 17.1 s); Mem0g 68.44%; Mem0 66.88% (about 1.8k tokens; p95 1.44 s); Zep 65.99%; best plain retrieval (2 chunks of 256 tokens) 60.97%; LangMem 58.10%; OpenAI memory 52.90%; A-Mem 48.38%. Full context was best on accuracy; Mem0 was best on speed and cost. OpenAI's low temporal score (21.71) was put down to memories lacking timestamps. — [arXiv 2504.19413](https://arxiv.org/html/2504.19413)
- Disputes: Zep's score on LoCoMo has been reported as 65.99% (Mem0 paper), 58.44% (a corrected version), and 75.14% (Zep's own corrected post). A model swap alone (gpt-4o-mini → gpt-4.1-mini) moved LoCoMo scores about 10 points in one third-party test. — [ajayk.sh summary](https://www.ajayk.sh/blog/agent-memory-systems-2026/); [bloo-mind essay](https://essays.bloo-mind.ai/posts/2026-05-20-mem-eval/) (secondary sources)
- Letta (Aug 2025): an agent with only plain file tools (grep, search, open) over the stored conversation scored 74.0% on LoCoMo with gpt-4o-mini, above Mem0's 68.5% best. Letta concluded LoCoMo tests retrieval more than memory management. — reported by [signals.aktagon.com](https://signals.aktagon.com/articles/2026/02/benchmarking-ai-agent-memory-is-a-filesystem-all-you-need/) and [ajayk.sh](https://www.ajayk.sh/blog/agent-memory-systems-2026/) (Letta's own post returned 403)
- Reported in the same secondary sources: on MemoryAgentBench's retrieval tasks, commercial memory systems all scored below 45 while plain BM25 keyword search scored 60.5. — [ajayk.sh](https://www.ajayk.sh/blog/agent-memory-systems-2026/) (not verified against the paper)
- Zep paper, LongMemEval-S: full context 60.2% (gpt-4o, 115k tokens, 28.9 s) vs Zep 71.2% (1.6k tokens, 2.58 s); gpt-4o-mini 55.4% vs 63.8%. Zep was worse on questions about what the assistant itself said (94.6% → 80.4% with gpt-4o). — [arXiv 2501.13956](https://arxiv.org/html/2501.13956)

**Full context with 2025–2026 models**
- Pollertlam & Kornsuwannawit (arXiv Mar 2026, not peer reviewed): full context GPT-5-mini 92.85% (LoCoMo), 82.40% (LongMemEval), 69.75% (PersonaMem v2); full context GPT-OSS-120B 81.69%, 48.20%, 60.50%; Mem0 (GPT-5-nano extracting, GPT-5-mini answering) 57.68%, 49.00%, 62.48%. Mem0's losses put down to dropped dates and unresolved references ("she", "that place") during extraction. — [arXiv 2603.04814](https://arxiv.org/html/2603.04814)
- Same paper, cost with 90% discount on cached input: at about 100k tokens of history, memory becomes cheaper than full context after about 10 questions (30k tokens: 13; 200k–500k: 9). At 20 questions memory is about 26% cheaper. — [same](https://arxiv.org/html/2603.04814)
- LongMemEval-S, best published memory systems: Mastra OM 94.87% (gpt-5-mini); Mastra OM 93.27% and Hindsight 91.40% (gemini-3-pro-preview); Supermemory 85.20%; Mastra plain retrieval (top 20) 80.05% (gpt-4o); oracle gpt-4o 82.40%. Agent Zero Memory (arXiv Aug 2026) claims 95.60%. — [Mastra](https://mastra.ai/research/observational-memory); [arXiv 2608.29606](https://arxiv.org/pdf/2608.29606) (search summary only)
- No paper found reporting full-context GPT-5 (full size) or Gemini 3 Pro on LongMemEval-S itself.

**Beyond context windows: BEAM (ICLR 2026)**
- Average score, plain long-context model / retrieval / LIGHT: at 100K tokens, GPT-4.1-nano 0.239 / 0.309 / 0.345; at 1M, 0.191 / 0.302 / 0.336; at 10M, 0.109 / 0.218 / 0.226. Qwen2.5-32B plain falls 0.280 (100K) → 0.133 (10M). At 10M, Gemini-2.0-flash with LIGHT (0.192) trailed plain retrieval (0.216). — [arXiv 2510.27246](https://arxiv.org/html/2510.27246)
- Contradiction resolution scored 0.00–0.05 for every method; event ordering about 0.16–0.27; temporal reasoning at 10M 0.000–0.075. — [same](https://arxiv.org/html/2510.27246)

### Inferences
- "Fact memory replaces history" is the weakest approach on recall tests in every comparison found (LoCoMo, LongMemEval, Fidelity Before Structure). Facts work better as an extra index pointing to raw text (LongMemEval key expansion) or as dated notes alongside a raw archive.
- With current strong models and histories under about 100k tokens, full context is a strong, simple baseline. Its downsides are cost and latency (17–30 s at p95 in 2025 tests), and it stops being possible once history outgrows the window.
- LoCoMo and LongMemEval-S both fit in today's context windows, so they no longer test what happens after months of use. BEAM is the main test that does, and all methods do poorly on contradictions, ordering and time at that scale.
- Vendor-reported scores swing by 10+ points with grader and model choices; compare only numbers from the same paper and setup.

### Gaps
- No peer-reviewed head-to-head of a rolling summary + recent window against full context and retrieval using 2026 models on the same benchmark.
- LoCoMo answer-key errors were mentioned in commentary but no audit paper was retrieved.

---

## 4. "Lost in the middle" and context rot: does sending less ever beat sending everything?

### Takeaway
Yes, repeatedly. Models do worse as input grows even when the answer is present, and a short focused prompt beats the full history on LongMemEval for every model Chroma tested in 2025. Memory systems that send 1.6–30k tokens beat 115k-token full context with GPT-4o. The gap narrows with the newest models on today's benchmarks but has not been shown to disappear.

### Cited Findings
- **Lost in the Middle (Liu et al., TACL 2024; arXiv Jul 2023)**: in multi-document question answering, GPT-3.5-Turbo's accuracy with the answer in the middle of 20–30 documents fell below its accuracy with no documents at all (56.1%). With 20 documents: about 75.8% when the answer is first vs about 53.8% when it is tenth (middle-position figures via secondary summary). — [arXiv 2307.03172](https://arxiv.org/abs/2307.03172); [alphaXiv](https://www.alphaxiv.org/abs/2307.03172)
- **Context Rot (Chroma technical report, Hong, Troynikov, Huber, July 2025)**: 18 models including GPT-4.1, Claude 4, Gemini 2.5, Qwen3. On 306 LongMemEval questions, every model scored significantly higher with a focused prompt (about 300 tokens) than with the full history (about 113k tokens); the gap held with "thinking" modes on. Claude models showed the largest gap, mainly by declining to answer when unsure. One distracting near-match already lowered accuracy, four lowered it more. Where the needle sat in the input made no notable difference; how similar the question was to the answer did. Oddly, shuffled text was easier than coherent text. — [Chroma](https://www.trychroma.com/research/context-rot)
- **LongMemEval (2024)**: GPT-4o 87.0% with only relevant sessions vs 60.6% with the full 115k-token history. — [arXiv 2410.10813](https://arxiv.org/html/2410.10813)
- **Zep (2025)**: 1.6k tokens of retrieved graph facts beat 115k tokens of full history by 11 points with gpt-4o (71.2% vs 60.2%) and was about 90% faster. — [arXiv 2501.13956](https://arxiv.org/html/2501.13956)
- **Mastra OM (2026)**: about 30k tokens of dated notes beat full context with gpt-4o by about 24 points (84.23% vs 60.20%) and matched the oracle. — [Mastra](https://mastra.ai/research/observational-memory)
- **Hindsight (2025)**: with a small open model (GPT-OSS-20B), memory 83.6% vs full context 39.0% on LongMemEval-S. — [Mastra comparison](https://mastra.ai/research/observational-memory); [arXiv 2512.12818](https://arxiv.org/pdf/2512.12818)
- **Counter-evidence**: on LoCoMo (about 26k tokens), full context beat all memory systems in the Mem0 paper (72.90% vs 68.44%) and in the 2026 cost study (GPT-5-mini 92.85% vs Mem0 57.68%). — [arXiv 2504.19413](https://arxiv.org/html/2504.19413); [arXiv 2603.04814](https://arxiv.org/html/2603.04814)
- **LoCoMo (2024)**: as GPT-3.5-16k got more context, made-up answers to unanswerable questions rose sharply (adversarial F1 13.1 → 2.1). — [arXiv 2402.17753](https://arxiv.org/html/2402.17753)
- **LLMs Get Lost in Multi-Turn Conversation (Laban et al., ICLR 2026)**: when a task is revealed piece by piece over several turns instead of all at once, all 15 tested models did worse, on average 39% across six tasks (GPT-4.1 on code: 96.6 → 72.6). Most of the drop is unreliability, not lost ability: once a model takes a wrong turn it does not recover. Replies grew 20–300% longer. — [arXiv 2505.06120](https://arxiv.org/pdf/2505.06120); [ICLR 2026](https://proceedings.iclr.cc/paper_files/paper/2026/file/59f6421e64707225fdf5b28840679a07-Paper-Conference.pdf)
- **The Complexity Trap (Lindenbauer et al., JetBrains, NeurIPS 2025 DL4C workshop)**: for coding agents on SWE-bench Verified, simply hiding old tool outputs ("observation masking") matched or slightly beat having a model summarise old turns, and halved cost versus keeping everything; a hybrid saved a further 7% over masking and 11% over summarising. — [arXiv 2508.21433](https://arxiv.org/abs/2508.21433)

### Inferences
- "Less but relevant" beats "everything" most clearly with weaker or older models and longer histories (100k+ tokens). With the newest models on short histories (about 26k tokens), everything still wins.
- The Laban result means a long conversation can go wrong because of the model's own earlier mistakes, not only forgotten facts. Rewriting the context (summary + fresh start) may help with this; no paper found tests that for personal-assistant chat.
- The Complexity Trap suggests a cheap rule (drop bulky old tool results, keep the dialogue) can do as well as model-written summaries; this was shown for coding agents, not chat.

### Gaps
- No study found that sweeps context length for 2026 frontier models on a conversation-memory test to find where full context starts losing.

---

## 5. How many recent turns to keep verbatim; summarise at session breaks or at size limits

### Takeaway
No paper found sweeps the size of the verbatim recent window. Published systems use fixed choices: MemGPT warns at 70% full and evicts half; MemoryOS keeps 7 recent exchanges; others keep 5 turns and compress every 40 or 100. Evidence on "when to summarise" favours grouping by topic or session over fixed-size cuts, and adding dates to everything.

### Cited Findings
- **MemGPT**: warning at about 70% of the context window; at 100%, evicts about 50% of the window, folds it into the rolling summary, keeps the raw messages searchable. — [arXiv 2310.08560](https://arxiv.org/html/2310.08560)
- **MemoryOS**: short-term memory is 7 "dialogue pages" (exchanges), moved out first-in-first-out; no ablation of this size reported. — [arXiv 2506.06326](https://arxiv.org/html/2506.06326)
- **Fidelity Before Structure**: compresses every 40 turns, keeps the last 5 turns verbatim; describes this as MemGPT's core mechanism. Keeping only the last 5 turns scored 5.0% on LoCoMo and 11.8% on LongMemEval-S: a recent window alone is nearly useless for long-range recall. — [arXiv 2601.00821v4](https://arxiv.org/html/2601.00821v4)
- **LIGHT/BEAM**: removing the recent-turn working memory slightly helped at 500K and 1M tokens but cost 5.7% at 10M; the window size used was not stated in the text retrieved. — [arXiv 2510.27246](https://arxiv.org/html/2510.27246)
- **HEMA** (Korean journal, KJAI): summary-of-summaries every 100 turns on 500-turn (about 250k-token) dialogues; reports the two-level summary removed "cascade errors" that otherwise appear after 1,000 turns. — [KJAI PDF](https://accesson.kr/kjai/assets/pdf/55781/journal-13-2-1.pdf) (seen via search summary only)
- **Mastra OM**: triggers by token count (observe when unprocessed messages pass a limit; condense notes when they pass a second limit); exact limits not published in the post. Its design keeps the start of the prompt unchanged between turns for caching. — [Mastra](https://mastra.ai/research/observational-memory)
- **Session vs turn vs topic granularity**: SeCom found topic segments beat both single turns and whole sessions (LoCoMo 71.57 vs 65.58 vs 63.16, BM25 retrieval); LongMemEval found single rounds beat whole sessions; LoCoMo found per-session summaries retrieved well but answered poorly. — [arXiv 2502.05589](https://arxiv.org/html/2502.05589); [arXiv 2410.10813](https://arxiv.org/html/2410.10813); [arXiv 2402.17753](https://arxiv.org/html/2402.17753)
- **Time stamps**: OpenAI's memory scored 21.71 on LoCoMo time questions, put down to memories without timestamps; time-aware query expansion raised recall 7–11% on LongMemEval; Mem0 lost points by dropping dates during extraction. — [arXiv 2504.19413](https://arxiv.org/html/2504.19413); [arXiv 2410.10813](https://arxiv.org/html/2410.10813); [arXiv 2603.04814](https://arxiv.org/html/2603.04814)
- Practitioner guides (not research) mostly use 5–10 verbatim turns; one rule of thumb: full history under 20 turns, a window for 20–100, summary + window beyond 100. — summarised from search results, e.g. [pebblous.ai](https://blog.pebblous.ai/report/conversational-memory-context-frameworks/en/)

### Inferences
- The size of the verbatim window matters less than whether old raw messages stay searchable: a 5-turn window alone fails long-range recall, while all strong systems keep or index the raw text.
- Topic or session breaks look like better cut points than arbitrary token limits, because they keep related turns together (SeCom, LongMemEval). Mastra's strong results use token limits, but each observation carries a date, which may do the same job.

### Gaps
- No controlled study found that compares summarising at time gaps (session breaks) with summarising at size limits.
- No ablation found of the verbatim window size (for example 5 vs 10 vs 20 turns) on a fact-recall benchmark.
- Letta's own blog post on the filesystem result could not be fetched (403); numbers come from secondary reports.
