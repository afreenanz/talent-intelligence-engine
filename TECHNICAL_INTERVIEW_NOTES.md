# Technical Interview Notes

Questions you should be able to answer without notes, grouped by milestone. Answers point
to the doc that justifies them. Add your own answer in your own words under each one; that
is the actual exercise.

## Milestone 0: Architecture
1. Why a modular monolith instead of microservices? *(ADR-001)*
2. Why keep vectors in Postgres instead of a dedicated vector DB? What do you give up? *(ADR-003)*
3. PostgreSQL `ts_rank` is not BM25. What exactly is missing, and why does it matter for queries like "kubernetes engineer"? *(retrieval-engine.md, Lexical limitations)*
4. Why Reciprocal Rank Fusion rather than adding normalized scores? *(retrieval-engine.md §C)*
5. Why does HNSW + a `WHERE` clause sometimes return fewer than K rows, and what does `hnsw.iterative_scan` change? *(database-design.md §4)*
6. Why are embeddings in a separate table, and how do you avoid re-embedding unchanged jobs? *(database-design.md §3.5)*
7. Why log impressions? How does that help interpret clicks? *(database-design.md §3.3)*
8. Why are `saved_jobs` and `job_interactions` both needed? *(database-design.md §3.2)*
9. Why does the agent never receive `candidate_id` as a tool argument? *(agent-architecture.md, Tools)*
10. LangGraph re-runs a node from the top after `interrupt()`. What bug does that cause if you write to the DB before the interrupt? *(agent-architecture.md, confirm node)*
11. Why not use LangGraph's `PostgresStore` for preferences? *(ADR-009)*
12. Your evaluation labels are self-made on synthetic data. What can and can't you claim from the results? *(ADR-010)*
13. When is learning-to-rank *not* worth training? *(ADR-011)*

## Milestone 1: Backend foundation
14. Why store only a SHA-256 hash of refresh tokens, yet use Argon2 for passwords? *(`app/core/security.py`: entropy argument)*
15. Walk through refresh-token rotation. What happens when an old refresh token is used again, and why log the user out everywhere? *(`auth/service.py::refresh`)*
16. Why does `refresh` use `SELECT ... FOR UPDATE`? What race does it prevent?
17. How does login avoid revealing whether an email is registered (message *and* timing)? Where does registration still reveal it, and why is that accepted?
18. Why hard-code `algorithms=["HS256"]` when decoding a JWT? What is the `alg: none` attack? *(test: `test_unsigned_alg_none_token_rejected`)*
19. Access tokens are stateless, so why does `get_current_user` still query the DB on every request?
20. How do the tests isolate each other while services call `session.commit()`? (outer transaction + `join_transaction_mode="create_savepoint"`)
21. Why test against real Postgres instead of SQLite?
22. Why is the salary rule enforced in both Pydantic and a DB `CHECK` constraint?
23. What doesn't Alembic autogenerate catch? (ENUM types on downgrade, extensions) How do we detect model/migration drift? (`alembic check` in CI)
24. How does `resolve_or_create_skills` stay O(1) in queries and safe under concurrent inserts? (`IN` lookups + `ON CONFLICT DO NOTHING`)
25. Why are ownership checks structural (no profile ID in any URL) rather than "check owner_id == user.id" on each request?
26. Liveness vs readiness: what does an orchestrator do differently on each failing?
27. Why sync endpoints with a threadpool instead of `async def` everywhere? *(ADR-004)*

## Milestone 2A: Job ingestion
28. What makes the import idempotent? What exactly is in the content hash, and why hash *normalized* rather than raw fields?
29. Why does each record run in a SAVEPOINT, and why commit every 500 records instead of once at the end, or after every record?
30. Walk through near-duplicate detection: blocking key, shingles, Jaccard, threshold. Why not MinHash/LSH here? At what scale would you switch?
31. The first dedup version had recall 0.775 on injected duplicates. What was the cause, and what is the lifetime rule? (docs/ingestion.md)
32. Why keep duplicates as linked rows instead of deleting them?
33. Snapshot vs incremental feeds: what does the safety valve protect against?
34. Why does unparseable salary become NULL rather than a best guess? How will the ranker treat NULL?
35. Why are "Go", "R" and "rest" excluded from text skill matching? What precision/recall trade-off does that make?
36. Keyset vs OFFSET pagination: two concrete problems OFFSET has. Why fetch `limit + 1` rows?
37. Why is `listed_at` a separate column from `posted_at`?
38. Your dedup scores 1.0/1.0. Why shouldn't you claim that in an interview without qualification?

## Milestone 2B: Resume intelligence
39. Where exactly can the LLM "invent" something, and what deterministic control catches each case? (docs/resume-intelligence.md table)
40. Why is `experience_years` computed from date ranges instead of asked of the LLM? How are overlapping jobs handled?
41. Why does the upload return 202 instead of 200? What happens to the work if the server restarts (and how does Milestone 9 fix it)?
42. How does the atomic claim (`UPDATE ... WHERE status IN (...) RETURNING`) prevent double processing?
43. Why check magic bytes instead of the Content-Type header? Why is the user's filename never used in the storage path?
44. Why return 404 rather than 403 for someone else's resume?
45. Why a REST adapter over the SDK here? What would make you switch back?
46. The first live call failed with HTTP 400. What was the bug and how did you find it? (schema `title` stripping)
47. How does the prompt defend against injection inside the resume, and why isn't the prompt the main defence?
48. Why does the test suite force GEMINI_API_KEY to empty? What could go wrong otherwise?
49. Free-tier data may be used for training. What does that change about how you test?

## Milestone 3A: Retrieval engine
50. Why OR the query terms for lexical retrieval? What does AND do to a query like "python backend bangalore startup"?
51. Why cast the rewritten query straight to `tsquery` instead of passing it through `to_tsquery` again? (double stemming)
52. Why is `search_vector` a GENERATED column, and why does `skills_text` exist?
53. Derive why a document ranked #2 by both retrievers always beats one ranked #1 by a single retriever under RRF (any k > 0). When does k matter? (test_k_controls_consensus_vs_single_top_hit)
54. What is the bge query instruction, why does it only apply to queries, and how did you notice it was missing?
55. Why exact vector scan instead of HNSW right now? What would make you add the index, and what does `hnsw.iterative_scan` solve?
56. Why keep jobs with unknown salary when a salary filter is applied? What's the trade-off?
57. How do you avoid re-embedding unchanged jobs? What would force a full re-embed?
58. Why use a hashing embedder in most tests, plus a few tests with the real model?
59. Why the CPU-only torch index for Linux?

## Milestone 3B: Retrieval evaluation
60. Define P@K, R@K, MRR and NDCG@K. Why exponential gain? Why must IDCG use *all* judged documents, not just the retrieved ones?
61. Why is Recall@10 tiny here, and why is that not a bug?
62. What are "silver" labels? Why are yours independent of the systems, and what are their weaknesses?
63. Why tune on dev and report on test? What happened when you did (the tuned setting gained +0.005 on test)?
64. Explain the paired bootstrap. Why *paired*? What does a CI of [-0.001, +0.120] let you claim?
65. The model ranking flipped between splits. What does that tell you, and what would you need to decide properly?
66. Lexical search scored 0.30 on abbreviation queries. Why exactly, and how do dense embeddings help?
67. Why store per-query scores and the git commit with every evaluation run?
68. Which public datasets did you reject, and why does "no licence" mean you can't use it?

## Milestone 4A: Ranking engine
69. Why separate retrieval (recall) from ranking (precision)? Why rank 100 retrieved jobs, not the whole corpus?
70. Walk through each feature's rule, especially the asymmetric experience decay and the "neutral 0.5 for missing" policy. What would go wrong with 0 for missing?
71. Why do skills *mentioned in the text* stand in for "required" when a posting has no list?
72. Why a weighted linear model first? How do explanations fall out of it?
73. Bi-encoder vs cross-encoder: why is the cross-encoder more accurate and more expensive? Why only the top 50?
74. The first blending used per-list min-max and put all top-5 jobs in the wrong city. Explain exactly why. Why does the sigmoid fix it?
75. Why are explanations built from features instead of generated by an LLM?
76. Why is the cross-encoder loaded lazily, through a provider dependency?

## Milestone 4B: Ranking evaluation on real labels
77. What is TalentCLEF Task A? Why is it a valid test of a job -> candidate *and* candidate -> job ranker?
78. Why parse CVs deterministically instead of with the LLM here? (privacy, reproducibility, free tier)
79. Why use each job's own skill list as the vocabulary? What does that measure, and what doesn't it?
80. Features improved MAP but not NDCG@10. What does that tell you about *where* in the list they help?
81. The cross-encoder helped on real data but not obviously on synthetic. Why might that be?
82. Dense alone beat hybrid at the top. Why did you *not* re-weight hybrid on these results?
83. What is leave-one-query-out cross-validation, and why is LambdaMART still not in production?
84. Explain the torch + LightGBM crash and why a spawned worker process fixes it.
85. Why does "no skills matched" need to be 0, not "missing"? (skills_known)
86. Why pin a checksum for a downloaded dataset?

## Milestone 5A: Activity & explicit preferences
87. Why log impressions server-side instead of trusting the client? What does an impression give you that a click alone doesn't?
88. Why are `saved_jobs` (state) and `job_interactions` (events) written in the same transaction?
89. How is saving idempotent, and why does a repeated save *not* create a second event? (INSERT ... ON CONFLICT DO NOTHING RETURNING)
90. Walk through the application state machine. Why are rejected/withdrawn terminal? Why return the allowed transitions in the 409?
91. Why a fixed preference vocabulary instead of free-text memories?
92. Why does a preference write return the previous value? (the agent will say "changed from X to Y")
93. Bug found: `updated_at` wasn't changing on upsert. Why doesn't `onupdate=` fire for INSERT ... ON CONFLICT?
94. Bug found: a bad preference value produced a 500. Why, and why is a 422 with details the right answer?
95. Bug found: search logging silently didn't apply after a formatter change. What process change prevents that? (asserting every scripted edit; tests that check the behaviour, not just the code)

## Milestone 5B: Personalization
96. Why doesn't a bare click count as a positive signal? When does it count?
97. Why are impressions without clicks *not* negative feedback? (position bias, skimming)
98. Why the support threshold (≥ 3 jobs) and confidence < 1 for derived preferences?
99. Why does an explicit preference beat a derived one? Which profile facts can an explicit preference override, and why?
100. Why is the adjustment capped at ±0.1? What exactly does the cap protect against, and what does it cost (the ML/frontend personas)?
101. The v1 experiment learned nothing for the backend persona. Explain the feedback loop, and how exploration slots break it.
102. Why can't re-ranking alone surface jobs the retriever never returned? How does the preference channel fix it?
103. Why evaluate on *un-interacted* jobs only? What would go wrong otherwise?
104. Why is the persona experiment not evidence of real-user benefit? What would you need instead? (online A/B test, logged real behaviour)
105. Cold start for users and for jobs: what happens in each case, and why is "no popularity signal" a feature?

## Milestone 6A: AI agent
106. Draw the agent graph. Which edges are conditional, and on what?
107. Why stateless (`store: false`) LLM calls? What must you replay exactly, and why do thought signatures matter?
108. Why must every function_call get a result before the next model call? What happens in the step-limit path?
109. Explain `interrupt()` + `Command(resume=...)`. Why must the confirm node have no side effects before interrupt()? How did you verify it?
110. Where does `candidate_id` come from, and why is an LLM-supplied one rejected?
111. How does the grounding check work? What does it catch, and what can't it catch? (correct id, wrong salary)
112. Why one corrective retry and then `grounded=false` instead of hiding the answer?
113. Why rebuild the candidate context from the DB on every model call instead of trusting chat history?
114. Why two persistence paths (checkpoints + messages)? Why put LangGraph's tables in their own schema?
115. Bug: messages came back in random order in tests. Why does `now()` cause that, and why is `seq` the right fix?
116. How do you test an LLM agent deterministically? (scripted LLM turns that depend on real tool results)
117. The live agent added an unrequested filter. How would you measure and reduce that? (Milestone 7 benchmark)

## Milestone 7A: Evaluating LLM systems
118. Why deterministic checks rather than LLM-as-judge? What can deterministic checks *not* measure?
119. How is "factual consistency" computed for agent replies? What error would it still miss?
120. The first agent run had 6 failures. Why were they excluded from quality metrics, and why are they still reported?
121. 23/23 passed. List three weaknesses you found anyway, and why the checks didn't catch them.
122. Why run the benchmark twice? What does variation between runs tell you about LLM systems?
123. How did the extraction benchmark reveal that *your* code reintroduced a prompt injection? What was the fix and its trade-off?
124. Why is the v2 extraction score optimistic? What would a proper confirmation look like?
125. Why must thinking tokens be counted in the cost estimate?
126. How do you stay within a free tier's rate limits in batch jobs? (pacing, Retry-After, backoff)

## Milestone 7B: Performance
127. Walk through where the 54 ms of a search request goes. What would you optimise first, and why not before measuring?
128. Why isn't there an HNSW index? What numbers would change your mind?
129. The planner chose a seq scan over the GIN index. Why might that be right at 1.6k rows, and what is random_page_cost?
130. Your first plan comparison was wrong. What confounded it, and how did you rule out stale statistics?
131. Why is the cross-encoder opt-in? Quote its latency.
132. Why can only the retrieval benchmark be started over HTTP?

## Milestone 8A: Frontend foundation
133. Where do the access and refresh tokens live, and why different places? What would an httpOnly cookie change?
134. Three requests get 401 at once. What goes wrong if each refreshes, and how does the client prevent it?
135. Why raw WebGL instead of three.js for the hero? How do the shader and the pointer picking stay in sync?
136. The terrain worked in tests but was blank in the browser. Why did `loseContext()` in cleanup break it under StrictMode?
137. Why not server-side rendering here? When would you add it?
138. How does the landing page avoid fake numbers? Why is `/stats` public, and what does it deliberately not expose?

## Milestone 8B: Jobs UI
139. Search hits had only title and company. Why add the summary on the server instead of fetching each job from the client?
140. Why keep search state in the URL rather than component state?
141. How does the job page show a match breakdown without a "explain this job" endpoint? What's the limitation?
142. The status dropdown first offered every status and the server returned 409. Where should transition rules live, and how do you keep the client copy in sync?
143. What does "fit score 73" mean, and why is it not a percentage chance of getting the job?
144. Why are impressions logged by the server but clicks and dismissals sent by the client?
145. What did lazy-loading routes change in bundle size, and what new problem did it introduce (hydrate fallback)?

## Milestone 8C: Assistant, résumé, dashboard, evaluation
146. How do you render an LLM's reply with formatting but without an XSS risk? Why not a Markdown-to-HTML library with dangerouslySetInnerHTML?
147. The confirmation summary from the server contained a raw job id and a Python dict. Where should human wording be produced, and why did you do it in the client?
148. A form wouldn't submit and showed no error. What caused it (step="0.5" with 5.4), and how does the regression test prove the fix?
149. Résumé parsing runs in the background. How does the page know when it's done, and why does polling stop by itself?
150. Why are dictionary-only skills unticked by default on the review form?
151. The evaluation page groups runs into "latest batch". Why not just show the latest run per experiment?
152. What do you tell users about sending text to a free-tier LLM, and where?

## Milestone 9A: One-command stack
153. Why move résumé parsing from FastAPI BackgroundTasks to Celery? What do acks_late and prefetch=1 buy you, and what do they demand of the task?
154. Redis is down when a user uploads a résumé. Walk through what happens and how the résumé eventually gets processed.
155. Fixed window vs sliding window vs token bucket: what did you choose and what's the known weakness?
156. Why does the rate limiter fail open? When would you fail closed instead?
157. How could someone bypass per-IP limits through your proxy, and how did you close it?
158. Why does nginx resolve the API at request time instead of once at startup?
159. The backend image is 2.5 GB. Where does that come from, and how would you shrink it?
160. Why a separate init service for migrations instead of running them in the API's entrypoint?

## Milestone 9B: Share link and hardening
161. How does a Cloudflare quick tunnel reach a laptop without opening a port? What are its limits?
162. Behind the tunnel, all requests come from one container. How did you keep per-visitor rate limits, and why is CF-Connecting-IP safe to trust here but not in general?
163. Postgres was published on 0.0.0.0 with a dev password. What was the risk and the fix?
164. Why did the first public link fail to resolve, and how does the script avoid poisoning the DNS cache?
165. What does the CI stack job prove that unit and API tests can't?

## Milestone 10: Final review
166. What did the security audit find, and why did you fix one dependency finding and accept the other?
167. The roadmap promised a Redis cache. Why isn't there one, and what would make you add it?
168. Search got 8 ms slower in Milestone 8B. Why was that the right trade?
169. Name three known gaps a real deployment would need closed first.

## 2.0 Phase 1: Agent reliability
170. The agent called a broken tool 3–4 times. Why fix that in the graph, not only in the prompt?
171. Why does a server failure block the whole tool for the turn, but a "not found" only blocks the identical call?
172. Why does the block reset on the next user message?
173. You fixed unrequested filters with a prompt rule. How do you know it worked, and why can't you say it's guaranteed?
174. Run 2 failed a case the earlier runs passed. How do you decide whether your change caused it?
175. Why a coverage floor (75%) rather than a target like 90%? What is the uncovered 23%?

## 2.0 Phase 2: Compare and similar-to-saved
176. Why do the listed differences in a comparison add up exactly to the score gap? When would that stop being true (hint: the cross-encoder)?
177. Why give every compared job the same retrieval score?
178. Why a centroid of saved-job embeddings? What goes wrong when someone saves a backend job and a design job?
179. The benchmark flagged "the job was not added to your saved list" as a false claim. Whose bug was it, and how did you fix it without letting real claims through?
180. You found the agent ignored the skills_to_use preference. Why did that happen, and what change prevents it recurring?
181. Why version the dataset (agent_v2) instead of adding cases to agent_v1?

## 2.0 Phases 3–4: Compare page, account deletion, conflicts
182. The compare API returns three factors per pair. Why does the page add an "Everything else" row?
183. Account deletion: what does the database cascade cover, and what had to be deleted by hand? Why after the commit?
184. Why does a wrong password return 400 instead of 401 here?
185. Why can't the demo account be deleted, and why enforce that on the server rather than hiding the button?
186. The confirm node reads the current preference before interrupt(). Why is that safe when the node re-runs on resume?

## 2.0 Phase 5: Error rates
187. Why in-process counters instead of Prometheus here? What breaks with several API workers?
188. Why record the route template instead of the raw path? What happened when you first tried to read the template in middleware?
189. Why count an unhandled exception as a 500 inside the middleware?
190. Why are 4xx and 5xx shown separately?

## 2.0 Phase 6: Real jobs
191. Why company job boards instead of a job-search API? What did you try first, and why didn't it work?
192. Why is each company board its own source, imported as a snapshot? What happens when a board is down?
193. The snapshot importer refuses to remove jobs on an empty batch. Why, and how do you still close jobs when a company has no India openings left?
194. Which fields do you never fill in, and why not convert an hourly salary?
195. How do you keep real jobs out of the evaluations? How do you know it works?
196. Your retrieval NDCG dropped from 0.818 to 0.778 between November and December. What caused it, and why not the real jobs?

---

# How to talk about this project

## The 30-second version
"I built a job-matching platform that ranks every open role for a candidate and explains why. It uses
hybrid search (Postgres full-text plus pgvector), a feature-based ranker with an optional
cross-encoder, personalization that learns from clicks, and a LangGraph assistant that asks before it
changes anything. I measured each part: on the TalentCLEF benchmark with human labels, my ranking
stages lifted MAP@100 from 0.74 to 0.81, and I can tell you which of my results are weaker than they look."

## The 2-minute version (architecture in order)
1. **Data:** about 840 real India jobs read daily from 32 companies' public job boards (Greenhouse, Lever),
   plus labelled synthetic jobs for evaluation; one import pipeline with deduplication and expiry; a skill
   taxonomy with aliases normalizes skills on both sides.
2. **Retrieval:** keyword search and vector search run in parallel and are fused with Reciprocal Rank
   Fusion. Hybrid beats keywords alone (NDCG@10 0.82 vs 0.77 on my test split).
3. **Ranking:** ten explainable features (skill coverage, experience, salary, location…) in a weighted
   model; missing data is neutral, not a penalty. A cross-encoder adds accuracy but costs ~420 ms, so it's opt-in.
4. **Personalization:** stated preferences beat learned ones; learning comes only from real clicks, never
   from impressions. My first version had a feedback loop, so I added an exploration slot and a preference channel.
5. **Assistant:** LangGraph with twelve typed tools; identity comes from auth, never the model; saves and
   preference changes pause for confirmation; replies are checked against tool output.
6. **Résumés:** Gemini extracts, then code verifies: skills not in the PDF are dropped, and the user reviews everything.
7. **Ops:** one Docker command starts seven services; Celery for slow work; rate limits; CI builds and
   smoke-tests the whole stack.

## Trade-offs I'd defend
| Decision | Why | What I gave up |
|---|---|---|
| Modular monolith, one Postgres | One deployable, one consistency model; pgvector is enough at this size | Independent scaling of search |
| Exact vector search, no HNSW | Measured <1 ms gain at 1.6k vectors, with recall loss | Revisit at ~50k vectors |
| Weighted ranker over LambdaMART | 10 labelled queries can't train LTR honestly | Possible accuracy at scale |
| No search cache | ~8 ms cacheable out of ~60 ms | Nothing measurable yet |
| Laptop + tunnel, not cloud | Free tiers can't hold the models | Always-on availability |
| Refresh token in localStorage | Survives reloads; backend issues tokens in the body | XSS exposure (mitigated by CSP and rotation) |

## Weaknesses, said before they're found
- Real jobs come only from the 32 companies on my list, not the whole market; the retrieval labels are
  still synthetic, and only ranking was tested on human labels (10 queries).
- Personalization numbers come from simulated users.
- The extraction fixes were designed after seeing the first run, so that score is optimistic.
- The assistant's tool choice still varies between runs (22/23 in one run). Unrequested filters and
  retries were fixed and re-measured; the filter fix is a prompt rule, so it isn't guaranteed.
- No data export, email verification or password reset.

## What I'd do next
1. Label a set of real-job queries, then retry learning-to-rank on it.
2. Move the refresh token to an httpOnly cookie with CSRF protection.
3. Slim the backend image (ONNX runtime instead of PyTorch) so it fits a small cloud instance.
4. Data export (account deletion is done).

