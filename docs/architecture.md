# Architecture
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
