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
| Retrieval after denial | 48 each | 48 of 48; no denied source returned (partly by construction, below) |
| Latest-wins reader, as-of and earlier-day | 48 | 0 of 48 right |
| Latest-wins reader, current and Indonesian | 48 | 48 of 48 right |
| Latest-wins reader, questions with no answer | 48 | answered all 48 |
| Generator on R2 evidence | 60 | 47 right; 12 false answers; 1 false abstention |

| Generator, by question type | Right of 12 |
|---|---|
| current value | 12 |
| as known before the correction | 12 |
| two reports under one name, no day given | 12 |
| Indonesian question, day resolved from "yesterday" | 11 |
| value never recorded | 0 |

No question that had a supported value got a different value, no reply was unreadable and no citation named a report
that was not given.

## Abstention (T08)

Norn's own status, R2, first pass: 0 false answers on 48 questions with no supported answer and 0 false
abstentions on 96 with one. Always refusing would give 96 false abstentions; always answering, 48 false answers.
Only three reason codes occurred (`SUFFICIENT`, `NO_KNOWN_SUPPORT`, `AMBIGUOUS`). Missing case input,
contradictory sources, unindexed sources and the corpus budget never occurred: every correction replaces a
report, so the conflict path was not exercised at all.

Selective coverage was 96 of 144 questions answered, selective risk 0 of 96 and reason classification 144 of 144.
There is no numeric confidence, so AURC, Brier score and calibration error do not apply. Partial answers and asking
for the missing fact were not measured.

## Cue transfer across languages (T04)

Here the text is all the system gets: eight reports about one person, four in English and four in Indonesian, and
no name, field or day filter beyond what the sentences share. The default evidence budget returns three of the
eight. Rows count cues whose own report came first (chance is 1 in 8). Raw rows: `p09_cue_transfer.json`.

| Cue | R0 | R1 | R2 |
|---|---|---|---|
| same language as the report | 5 of 8 | 4 of 8 | 6 of 8 |
| the other language | 0 of 8 | 4 of 8 | 3 of 8 |
| mixed | 6 of 8 | 5 of 8 | 5 of 8 |

Cross-language retrieval is not reliable here. The direction matters: with an English cue, R1 put all four
Indonesian reports first; with an Indonesian cue, neither R1 nor R2 returned any of the four English reports at all.
Eight hand-written reports are a probe, not an estimate, and the encoder was not changed or tuned in response.

## How to read this

- The retrieval result is a ceiling, not a strength. The host supplies the name, the field and the day, each
  question matches one to three records, and nothing was ever cut by a budget. It shows that corrections,
  knowledge time, timezone and denial are applied as designed on these cases. It does not compare R0 with R2.
- The wording of a question selected nothing in these histories, for the same reason. Where wording does decide,
  see the cue transfer section.
- The 12 false answers measure my prompt as much as the model. It told the model to reply with a zone code, then
  asked which bay was used. Norn's status for those questions was `NOT_ESTABLISHED`; the prompt did not carry the
  status, and no consumer that obeys it was run. The prompt was not changed and rerun: the 60 calls were used.
- Denying a correction also withholds the report it corrected, because an event whose relation reaches a denied
  source is excluded. The frozen plan did not state expectations for the pass after denial; I wrote them into the
  gold, before the run, to match that rule. A person who denies a correction loses the older statement too
  (serving denial; physical purge is still pending). Whether that is the wanted rule is the owner's to decide.
- Two namesakes and two days are one name with two episodes to Norn: it refuses because the values differ.
- The continuity packet protects against stale evidence between turns. It does not make a model obey it, and the
  caller keeps it: identifiers, span digests and the omission count survive a later denial (R56).

## Not run, and what therefore stays open

| Card | Missing | Claim that stays open |
|---|---|---|
| T05 | LongMemEval (download not authorized) | external transfer |
| T06 | agentic trajectory set | long-horizon agent memory |
| T07 native track | an agent system | native end-to-end effect |
| T10 to T12 | R4, R5, R6 | any comparison with another system |

`comparator_capabilities.md` lists every arm. No numeric confidence is reported anywhere.
