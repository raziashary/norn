# P09: longitudinal interaction and transfer

Exploratory development study, 9 December 2026. Plan, measures and gold were fixed before any result
(`p09_plan.md`, ADR-0036). Raw rows: `p09_study.json`. Evidence entry: E-P09-001.

## What was built

- `norn.integration.context`: one recall as cited, bounded context. Source text sits under `quoted_source`, with
  a notice that it is evidence and not an instruction, and a count of eligible records not shown.
- `norn.integration.continuity` and `norn continuity`: a packet of handles, gaps and caller notes with no source
  text. The next turn re-reads each handle and reports CURRENT, CHANGED or UNAVAILABLE. Another workspace or
  principal is refused.

## Results

24 synthetic parking histories (English, Indonesian, mixed), six questions each, asked again after eight
corrections were denied. Retained configuration: R2, with R0 beside it.

| Track | Questions | Result |
|---|---|---|
| Retrieval, R2 and R0 | 144 each | status and reason matched the gold 144 of 144 |
| Retrieval after denial | 48 each | 48 of 48; no denied source returned |
| Latest-wins reader, as-of and earlier-day | 48 | 0 of 48 right |
| Latest-wins reader, current and Indonesian | 48 | 48 of 48 right |
| Latest-wins reader, questions with no answer | 48 | answered all 48 |
| Generator on R2 evidence | 60 | 47 right; 12 false answers; 1 false abstention |

| Generator, by question type | Right of 12 |
|---|---|
| current value | 12 |
| as known before the correction | 12 |
| two reports under one name, no day given | 12 |
| Indonesian cue | 11 |
| value never recorded | 0 |

## How to read this

- The retrieval result is a ceiling, not a strength. The host supplies the name, the field and the day, each
  question matches one to three records, and nothing was ever cut by a budget. It shows that corrections,
  knowledge time, timezone and denial are applied as designed on these cases. It does not compare R0 with R2.
- The 12 false answers measure my prompt as much as the model. It told the model to reply with a zone code, then
  asked which bay was used. Norn's own status said `NOT_ESTABLISHED` each time, so a consumer that obeys the
  status would not have answered. The prompt was not changed and rerun: the 60 calls were used.
- Denying a correction also withholds the report it corrected. That is the current rule (an event whose relation
  reaches a denied source is excluded), and it was written into the gold. A user who erases a correction loses
  the older statement too.
- Two namesakes and two days look the same to Norn: it refuses because the values differ across episodes.
- The continuity packet protects against stale evidence between turns. It does not make a model obey it.

## Not run, and what therefore stays open

| Card | Missing | Claim that stays open |
|---|---|---|
| T05 | LongMemEval (download not authorized) | external transfer |
| T06 | agentic trajectory set | long-horizon agent memory |
| T07 native track | an agent system | native end-to-end effect |
| T10 to T12 | R4, R5, R6 | any comparison with another system |

`comparator_capabilities.md` lists every arm. No numeric confidence is reported anywhere.
