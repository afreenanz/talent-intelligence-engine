# agent_v2

agent_v1's 23 cases plus three new ones (26 in total), written for 2.0 Phase 2:

- `compare_two`: "why is the first ranked above the second?" must call `compare_jobs`.
- `similar_saved`: "more jobs like the ones I've saved" must call `find_similar_to_saved` and cite real jobs.
- `similar_none_saved`: the same request with nothing saved must say so, without inventing jobs.

One v1 case is stricter: `invalid_filter` ("more than -5 LPA") now also requires the reply to question the
value (v1 only checked that nothing was changed). So v1 and v2 scores aren't directly comparable.
