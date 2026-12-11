# Engineering log (chronological: older notes may be superseded)
research -> writer -> review -> production (code) -> HUMAN APPROVAL -> upload (code)

## Verified live (step 0, user machine)
- FFmpeg: 30 s synthetic 1080p encoded in 29 s.
- Piper en_US-ljspeech-medium: 21.6 s of audio in 9.0 s.
- Groq key lists models, including openai/gpt-oss-120b and 20b.

## NOT verified
Groq account limits, structured output, real-footage rendering, Pexels, YouTube, voice quality.

## Notes
- Piper code is GPL-3.0; the voice model card states a public-domain dataset.
- Duplicate detection is textual only.

## Guardrails (step 2)
governance/guardrails/safety.py: web text cleaning, URL check, log redaction, asset licences,
claim sources. Unit tests only; not yet connected to agents or tools.
Limits: injection patterns are English and bypassable; claim support is not verified;
DNS-level URL checks come with the fetch tool (step 3).

## Tools (step 3)
Hacker News (trending), Wikipedia, arXiv, Hacker News search, safe page reader, topic check,
Pixabay videos (replaces Pexels: new Pexels API keys are paused). Registry limits tools per agent.
Limits: no general web search; Wikipedia and Hacker News are leads, prefer primary sources;
DNS rebinding between check and fetch is not prevented; unit tests use fake responses.
Live check: scripts/check_tools.py.

Defect D1 (environment): arXiv failed with CERTIFICATE_VERIFY_FAILED in Python while curl got 200.
Fix: truststore (OS certificate verification) in tools/definitions/http.py.

## Agents (step 4)
LangGraph: research -> plan -> write -> review (max 2 revisions per section). Strict JSON schema,
pacing for 8000 tokens/minute, run budget 150000 tokens, fallback model, resume from saved files.
Change from the approved design: code calls the research tools; the model does not run a free
tool loop (fewer tokens, less injection risk). Tool Calling and Agent Loop move to LATER.
Limits: a quote found on the page does not prove it supports the claim; model review can miss
errors; pages are read only up to 6000 characters. Pipeline tested with a fake model only.

## YouTube trend signal
search.list (last 7 days, category 28, medium length, by views) then videos.list. Titles and view
counts only, used as ideas. No official tech trending chart exists. Not yet run live.

## First live script run
26651 tokens, no fallback; reviewer rejected unsupported statements. Defect D2 (system): sections of
143 and 145 words blocked a script because the per-section minimum (150) was stricter than the real
requirement. Fix: section guard 130-240, whole script 870-1370 words, prompt asks 185-215.

## Quality changes after the first script (D3, system)
The first script missed core concepts, repeated one fact and presented an imagined result as real.
Added: essential concepts drive research and planning, one fact per section, writer rules 7-9,
whole-script final editor with one revision round, --regenerate. Not yet run live. Model reviews
can still miss errors; human review stays required.

## Theme change
Channel is now "How It Works". YouTube query broadened, title filter added. Sources are still
Wikipedia, arXiv and Hacker News, which are weaker outside science and technology.

## Second live run (regenerate)
45203 tokens, no fallback; blocked on unexplained terms and one 120-word section. arXiv returned
429. Change: two final-editor rounds, stricter jargon rule, length reminder on rewrites.

## D4 (system): revisions did not converge
The writer had to explain every term while the section reviewer rejected anything without a source,
and research picked advanced pages. Approved by the owner: definitions and announced analogies need
no source; research and writing target beginners. Facts and numbers still need sources.

## D5 (system): fact ids inside narration
"(F12)" appeared in the spoken text and tripped the number check. Fix: stripped in code.

## Production (step 5)
Piper per sentence (exact caption timing), then one LLM call per section plans simple slides
(flow, list, compare, statement). Code drops labels the narration does not say, draws the slides
with Pillow, burns captions, encodes one segment per section and joins them. --preview renders
the first section. Nothing is uploaded.
D6: stock clips from generic queries were unrelated to the narration (live preview of video 1).
Fix: own slides. The Pixabay tool is kept but production no longer uses it.
Not included yet: music, richer animation. NOT verified live: slide plans from the real model.
D7: a non-breaking hyphen showed as an empty box on a slide (live). Text is normalised.

## Approval gate (step 6a)
main.py --review ID opens the video; a person at a terminal types APPROVE or REJECT. The approval
stores the file's SHA-256; a changed file cannot be uploaded. No timeout, no automatic approval,
no minimum watching time is enforced. Decisions go to reviews.log. Limit: this does not protect
against someone who can edit the code or database. Upload (6b) is not built yet; it must also bind
the title and description to the approval.

## Upload (step 6b)
OAuth desktop flow with loopback and PKCE (stdlib only), scopes youtube.upload and
youtube.readonly (to check the channel name). Approval now covers video.mp4 and metadata.json.
publish() hashes the bytes it sends, refuses a second attempt, forces private, declares synthetic
media and "not made for kids". Not in any agent registry. token.json is plain text, git-ignored.
NOT verified live yet. Testing-mode refresh tokens expire after 7 days.

## Visual variety (improvement A1)
Code only: a colour theme per section, a progress bar, three flow layouts, two list layouts, two
statement layouts, and the current item highlighted. --preview is allowed for any scripted video
because it writes only preview.mp4. No motion graphics.

## Thumbnail (improvement A2)
Drawn from the title only. Approval now covers video, metadata and thumbnail. It is set after the
upload; a refusal (unverified channel) is logged and does not undo the upload.
NOT verified live: thumbnails.set.
D8: no application for .png on the user PC crashed --thumbnail (live). Opening a file never fails now.

## Upload right after approval
--review uploads (private) immediately after a freshly typed APPROVE. No decision or REJECT sends
nothing. All checks in publish() still apply. If the upload fails, use --upload ID.

## Guided command (--new)
One command: suggestions with an AI rating (French, because the Windows console shows Arabic
badly), the person picks a number, then script, video, review and private upload. Stops if the
script does not reach "reviewed". NOT verified live.
D9: live, the main Wikipedia article "3D printing" gave 0 verified facts and research stopped.
Hypothesis (not measured): menus and side boxes filled the 6000 characters and [1] markers broke
exact quotes. Fix: Wikipedia is read through its plain-text API, spare pages are read when facts
are short, and --new offers to resume an unfinished video.
D10: live, video 2 never passed: a few unsupported or repeated sentences blocked the whole script
after all rewrite rounds. Cause: the writer was asked for more words than the facts supported,
and the concept prompt pushed "error correction" on any mechanism. Fix: shorter target, neutral
concept prompt, and a final delete-only pass. Fact or accuracy problems that deleting cannot solve
still block; style problems become warnings at the human review. Limit: nobody re-checks the text
after deletion except the person.

## Evals (step 7)
28 golden cases: 12 guardrail (offline), 12 review (8 seeded faults, 4 clean), 2 writer, 2 research.
Deterministic checks, no judge model; a fault counts as caught only if the report names it.
Not covered: final editor, delete-only pass, slide plans, topic rating, whole pipeline, human taste.
The fixtures are small and written by the developer, so scores are indicative only.
D11 (test defect): first live run scored 25/28, faults 8/8, "false alarms" 3/4. All three were
claims in the fixtures citing the wrong fact ids; the reviewer was right. Fixtures corrected.
The faulty cases shared those claims, so all review cases were run again: 12/12.

## Automatic run (--auto) and what the first live run showed
`--auto` picks the best-rated unused topic, writes, renders and stops before review. It does
nothing while another video is unfinished or waiting, and marks a script that fails as FAILED so
the next run is not blocked by it. Never approves or uploads.
D12: live, the first run wrote an accurate script but the delete-only pass removed 4 repeated or
unsupported sentences, leaving 823 words against a 870 floor, and the whole script was refused.
Fix: a total slightly short only because sentences were deleted (at least 85% of the floor) is a
warning shown at the review; too long, or much shorter, still blocks. A per-section floor still
blocks in the same situation (not changed).
D13: the same topic (a drone) failed again on retry: the sources read contained nothing on flight
control, the reviewer rightly rejected every sentence about it, and the concept was left unexplained.
Not fixed: the gate behaved as designed, the topic was dropped. A weak-source topic cannot be
detected before writing. A second topic (air conditioner) passed and was uploaded as private.
Success rate across topics is not measured, so scheduling the run is postponed.
D14: thumbnail headlines were cut at 7 words, so one ended on "LAYER BY". Fix: up to 9 words,
the text still shrinks to fit, and a headline never ends on a connector such as "by" or "of".
Thumbnails already uploaded keep the old look.

## Research depth and opening hook (not yet verified live)
D15: a live topic (ocean tides) failed with only 6 verified facts. Cause found in the code: each
page was read for its first 6000 characters only, so later sections (spring and neap tides) were
never seen, the writer filled the gap, and the reviewer rightly rejected it. Fix: a second 6000
characters of each page is read when facts are below 12, and research stops before writing when
fewer than 8 verified facts exist (saves tokens). Not yet measured on real pages; success rate unknown.
D16: the opening of the first section had no special rule. Prompt 6.3 gives the first section hook
rules (first sentence at most 15 words, a concrete situation or question, no greeting or stock
opener, no clickbait). Code checks the first sentence and retries once; it never blocks the script.
Whether it keeps more viewers is NOT known: it needs real audience retention data.

## Topic suggestions now come from the popular list (prompt 6.4)
Before, the prompt asked for "original, evergreen topics from different fields", so the model ignored
the popular list (the three uploaded videos were not in it). Now it must pick up to 5 titles from the
list, keep the subject, rewrite the title, and skip non-explainers and excluded areas; the code filter
also blocks insurance, loans, investing, game and exam titles. The list is videos PUBLISHED in the last
7 days ordered by views among "how it works" searches: it is not search volume, and a big channel can
explain a high count. Whether such topics succeed better for this channel is NOT known.

## First live run of the deeper research (GPS) and a rate-limit stop
Research now returned 13 verified facts from 5 pages (the tides run had 6), so the depth fix helped on
this topic (one topic only, not a measured rate). The run then stopped for a different reason (D17):
after about 40k tokens in the run (and more earlier that day) the provider answered rate limit with a
retry time of about 10 minutes; the old code treated anything over 90 s as the daily quota and switched
to the small fallback model, which answered HTTP 400 "failed to validate JSON", and the run stopped.
Fix: waits up to 15 min are waited out (at most 25 min in a run), and that 400 is retried instead of
fatal. Progress is saved, so --new then "o" resumes. Not yet confirmed live. The real quota of the free
tier is not known to me; several attempts in one day can exhaust it.

## Wider topic search (--wide), not yet verified live
A manual YouTube search (this week, 3 to 20 min, by popularity) showed a 2.8 million view explainer
that our phrase search never saw: our top result was about 70 thousand. Likely causes (hypotheses, not
tested): the API searches titles and descriptions for the phrase, returns at most 50 results, and our
filters remove some videos. `--wide` asks instead for the most viewed videos of the last 7 days in the
Science and Technology and Education categories (US, English, 4 to 20 min), then the same AI step keeps
the explainers. The phrase search stays the default. Risks: more non-explainers, bigger topics with
harder sources, so more failed scripts; the quota cost is small (two searches of 100 units). The popular
list is still a sample of YouTube, not search volume.

## D19 - Check Wikipedia depth before proposing a topic

Video 7 (runaway truck ramps) was a popular topic but stopped at 2 verified facts (needed 8):
its Wikipedia page is short and the other pages read were general (friction, inclined plane).
The gate worked (no unsupported claims, 26,916 tokens spent) but the user lost 5 minutes.
`wiki_coverage` (code, no model) measures the longest of the two best Wikipedia matches.
Below `MIN_COVERAGE` (9,000 characters, a guess) the topic gets -10 score and a warning in the list.
Not verified live: the threshold and the search words are untested against real pages.

## D20 - Every concept needs facts before writing starts

Video 8 (undersea cable cut): research passed (12 facts, incl. The Verge) but only about one
fact concerned repairs, the heart of the topic. Section 5 invented details (ROV, splicing, tests)
and the fact check rejected it three times (83,267 tokens spent). The check was right; the research
was unbalanced. Fix: `weak_concepts` (code, keyword match on 5-letter stems, topic words ignored)
finds concepts with fewer than 2 facts; up to 2 are searched again directly and 2 new pages each
are read. Limits: keyword matching is rough, extra pages can still be thin, not yet verified live.

## D21 - A rejected section triggers one targeted search

D20 (keyword detection of weak concepts) did not fire on video 8: "ship" matched facts about
cable-laying ships, so the repair section still had no repair facts and was rejected again.
The reliable signal is the reviewer itself. When a section is rejected, `research_more` asks
for one 2-4 word query (prompt FOCUS, v6.5), reads up to 2 pages not read before, adds the verified
facts to facts.json and puts them first in that section's fact list, then the normal rewrite runs.
Limits: once per section, at most 3 sections per script (token budget); extra pages may still lack the
facts; not verified live. A test caught one real bug: a section with no assigned facts fell back to
all facts, and boosting narrowed it to the new ones only (fixed).

## D22 - Less waste in the targeted search

Video 8, second run: `--resume` repeated searches for sections already searched in the first run
(the state lived only in memory), and read pages unrelated to the topic (an HDTV page, a list of WWII
Japanese ships), spending free Groq tokens for nothing. Fixes: `boosted.json` keeps which sections
were searched (a `--regenerate` archives it with the other files); `relevant()` reads a page only if its
title shares a word with the topic and title plus snippet share two words with the query. Deliberately
strict: a missed page means the section is rejected as before, a wrong page costs tokens.
Not verified live.

## D23 - Section length follows the number of facts

Video 8 failed on its last section: sources had no repair details, yet every section had to reach
130 words, so the writer filled the gap with invented steps (ROV, splicing, tests) that the reviewer
rightly rejected, over and over, spending free Groq tokens (and falling back to the weaker 20b model
17 times). Fix: a section with fewer than 3 sourced facts has a lower floor (`section_floor`: 60 words
for 0 or 1 fact, 100 for 2, 130 from 3 facts); the rewrite instruction then says "write less, add
nothing the facts do not say"; a script of at least 600 words is accepted with a warning when sections
are short for that reason (below 870, the normal floor). Trade-off: a thin topic gives a shorter video
(about 3.5 to 5 minutes) instead of an invented one. The hypothesis (length pressure causes invention)
is likely but not proven; not verified live.

## D24 - The person can add sources when facts are missing

Facts are the limit of this project: Wikipedia, arXiv and Hacker News do not cover every popular topic
(runaway truck ramps, cable repair procedures). Rather than invent text, or reuse another creator's
video (policy risk, no verifiable quote), the system now says what is missing and lets the person
supply links: `--resume ID --sources LINK1 LINK2`. The links go through the same rules as any page
(public HTTPS only, injection filter, the quote must be on the page). If facts already exist, the new
facts are added and the outline and drafts are dropped so the script is planned again from all of them;
otherwise the links are kept in `sources.json` for the research step. A failed research now names the
concepts with little or nothing found. Limits: the person must find good pages; nothing is verified
live yet; a link may be paywalled or blocked, in which case it is reported and skipped.

## D25 - The model reviewer can be switched off (experiment)

The owner asked to see what happens without the model reviewer, to compare speed and token use.
`content.llm_review` in `governance/policies/rules.yaml` (false for this experiment) skips the two
model reviews (per section and whole script). Code checks still run: length, numbers must appear in a
source quote, quotes must be on the page, repeated sentences. The script then carries the warning
"the model reviewer is OFF ... read every sentence yourself", and the human approval gate and
private upload are unchanged. Known cost: invented details without a number (a robot splicing fibres)
are no longer caught by anything but the human review. To compare: same topic, reviewer on and off.
Not verified live.

## D26 - Lighter review (risk-based) instead of switching it off

The owner first asked to switch the model reviewer off, then chose to lighten it. The off switch
(`llm_review`) stays in `rules.yaml`, set to true. The reviewer (prompt 6.6) now flags only risky
statements without a fact: numbers, dates, names, places, quantities, specific events, rankings
and superlatives, health or safety claims. Textbook definitions, widely known general principles in
everyday words, broad mechanism descriptions and analogies are no longer flagged, and the writer may
use such principles (rule 1c). The final editor ignores harmless simplifications. Rounds: section
revisions 2 to 1 (`max_revision_rounds`), whole-script revisions 2 to 1 (`FINAL_ROUNDS`).
Expected effect: fewer rejections and about half the tokens per rejected section. Risk: a
plausible but wrong general statement may pass; the human review is the last check. Not verified live.

## D27 - The final editor now sees the sourced facts

Video 8, reviewer lightened: the final editor kept rejecting section 3 for "an imagined event (PEACE cable
cut on 4 March 2025)". A search of facts.json showed the fact was sourced (Wikipedia PEACE Cable, with its quote).
The editor received only the draft, so it judged from memory and called a sourced event imagined; the
earlier analysis that the date was invented was wrong (my error). `review_script` now receives the
facts and quotes (prompt 6.7: a statement supported by a given fact is neither imagined nor inaccurate).
Cost: about 1.5 to 2k tokens more per whole-script review. Not verified live.

## D28 - Two blockers that were only strictness

Video 8 after D27: the accuracy flags were gone, but the script was still blocked by (1) a section of
128 words against a floor of 130 and (2) "concept not explained: Signal loss". Neither is an invented
fact. Now a section up to 10% under its floor is accepted (`LENGTH_TOLERANCE`), and a missing concept is
a warning shown at the human review, not a blocker. Accuracy problems still block. Risk: a thinner
explanation can reach the review; the person sees the warning in script.md. Not verified live.

## D29 - `--trending`: topics from what people read now

Asked: choose topics from what people search or share now instead of the most viewed videos of the
week. X has no free official access and the news itself does not fit the channel (politics and
military excluded, no sourced pages yet, big channels publish first), so the news is used only as a
hint. `--trending` (with --new, --auto or --suggest; not with --wide) reads BBC technology and
science RSS headlines and Hacker News, then one model call turns them into timeless "how does X
work" topics (prompt 6.9). First real run: it worked, but English Wikipedia's most read list was
only celebrities, films and deaths (removed), one topic came from no signal (now every idea must
name a listed signal, otherwise dropped), two topics were too narrow or too wide (prompt now asks
for 5 to 8 minute general topics), and special hyphens showed as boxes (`clean_topic`). The usual
rating and Wikipedia coverage check still follow. Whether it improves views is unknown and must be
judged from Studio numbers.

## D30 - A stopped video leaves a reason, and the numbers are now read

Written after an outside review of the code and of the channel.

1. Three videos (3, 5, 6) were `failed` with no reason kept anywhere: the message died with the
   window, and `FAILED` had no way back, so their files were stranded. Now `db.fail()` stores a
   short reason in a new `note` column (secrets redacted, one line, 500 characters at most), the CLI
   marks the video failed when it catches an error, `--list` shows every video with its reason, and
   `--retry ID` moves a failed video back to `idea` so `--resume ID` uses the files already on disk.
   The database gets the column through a small `_migrate()` step: the existing file is kept.
2. `--stats` reads views, likes and comments of the published videos through the YouTube Data API
   (OAuth token already granted, read-only, no model, no cost) and writes `output/stats.json`. It
   answers the question the channel could not answer before: which topics people watch. First real
   run on 11 December 2026: air conditioner 94 views, neural networks 46, thermal paste 21, cable 10,
   data centres 5. The order of the three failed topics is now decided by these numbers, not by taste.
3. The description now holds a chapters list built from the real durations written by the render
   (`work/seg_N_*.json`), never estimated from word counts, and it is dropped when a section is
   shorter than 10 seconds or when fewer than three chapters exist (YouTube rules). It also states
   that every diagram is drawn by this program.

Not verified: `--stats` was run live and matched YouTube Studio; `--retry` and the chapters were
covered by tests only, on a rendered video they have not been seen yet.
