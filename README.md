# AutoTube-MultiAgent

[![CI](https://github.com/elyess1980/AutoTube-MultiAgent/actions/workflows/ci.yml/badge.svg)](https://github.com/elyess1980/AutoTube-MultiAgent/actions/workflows/ci.yml)

A local, zero-budget pipeline that turns a topic into a narrated "How It Works" YouTube video,
and **never uploads without a human approval of the exact files**.

Built on a 2011 laptop CPU (Intel i3-2350M, 8 GB RAM, Windows 10), with free service tiers.
Developed with AI assistance (Claude); I set the requirements, ran and tested it on my machine.

## What it does
1. Suggests topics from recent popular "how it works" YouTube videos, with an AI difficulty rating.
2. Researches the chosen topic; keeps only facts whose quote is found on the source page.
3. Writes a six-section English script and reviews it against those facts.
4. Produces voice-over, animated diagram slides, burned-in captions and a thumbnail locally.
5. Waits for a person to watch and type `APPROVE`.
6. Uploads as **private**, with sources and AI disclosure.

## Architecture
```mermaid
flowchart TD
    U([Person picks a topic]) --> R[Research agent]
    R --> W[Writer agent]
    W --> V[Review agent]
    V -- rewrite, max rounds --> W
    V -- delete-only fix --> P[Production: code]
    P --> H{{Human approval}}
    H -- APPROVE --> UP[Upload as private: code]
    H -- REJECT --> S([Nothing is sent])
```

| Part | Choice |
|---|---|
| Orchestration | LangGraph for research and writing; plain code for the rest. No supervisor |
| LLM | Groq `openai/gpt-oss-120b`, fallback `gpt-oss-20b`, strict JSON schemas |
| Voice, video | Piper (local), Pillow, FFmpeg |
| State | SQLite and resumable files |
| Upload | YouTube Data API, OAuth with loopback and PKCE |

## Safety design
- No agent holds the upload tool. Upload is deterministic code.
- Approval stores a SHA-256 of video, title/description and thumbnail; any change blocks upload.
- Web text is treated as data: injection filtering, URL checks, secrets redacted from logs.
- One upload attempt per video; the channel name is checked first; privacy is forced to private.

## Evaluation
28 golden cases (`evals/`): 12 guardrail, 12 review, 2 writer, 2 research.
- First full run: 25/28. The reviewer caught 8/8 seeded faults; its 3 "false alarms" turned out
  to be wrong citations **in my test data**.
- After fixing the data, the 12 review cases were rerun: 12/12 (0/4 false alarms). Together with
  the 16 other cases from the first run: 28/28.

These are small, developer-written fixtures run once. They are indicative, not proof of accuracy.

## Setup (Windows)
Needs [uv](https://docs.astral.sh/uv/), FFmpeg on PATH, a Groq key and a YouTube Data API key.

    uv sync
    copy .env.example .env          # then fill in the keys
    uv run python -m piper.download_voices en_US-ljspeech-medium --data-dir models

For upload, create an OAuth "Desktop app" client in Google Cloud, save it as
`client_secret.json`, set your channel name in `governance/policies/rules.yaml`, then:

    uv run python main.py --login

## Use
    uv run --env-file .env python main.py --new                 # topic to upload, guided
    uv run --env-file .env python main.py --auto                # pick best topic, make video, STOP
    uv run --env-file .env python main.py --new --wide         # wider topic search (Science and Education)
    uv run --env-file .env python main.py --resume 8 --sources LINK1 LINK2   # your own links for missing facts
    uv run --env-file .env python main.py --review ID           # watch, then APPROVE or REJECT
    uv run ruff check . ; uv run pytest -q
    uv run --env-file .env python -m evals.suites.run_evals

## Turnkey routine (no cost, about 30 minutes a day)
    uv run --env-file .env python main.py --auto      # 1. make one video, no model review needed from you
    uv run --env-file .env python main.py --review ID # 2. watch it, type APPROVE
    uv run --env-file .env python main.py --list      # 3. what is done, and why a video stopped
    uv run --env-file .env python main.py --stats     # 4. views of the published videos

`--retry ID` makes a failed video usable again: its files are kept, so `--resume ID` continues
where it stopped. `--stats` reads views, likes and comments and writes `output/stats.json`: use it
to choose the next topics, instead of guessing.

`--auto` is meant for a scheduled run. It never reviews, approves or uploads: it stops with a
rendered video waiting for `--review`, and does nothing while another video is unfinished.

## Continuous integration
GitHub Actions (`.github/workflows/ci.yml`) runs ruff, the test suite and the offline guardrail
evals on every push. It needs no secrets and spends no model tokens. Live evals are run by hand.

## Verified on the real machine
Research tools, YouTube suggestions, three videos taken from topic to private upload (neural
networks, 3D printing, air conditioner), resume of an unfinished video, the approval gate, AI
disclosure shown in YouTube Studio, the evals above, CI passing on GitHub.

## Not verified, and known limits
- Factual accuracy rests on model review plus the human; a matching quote does not prove a claim.
- After the delete-only fix, only the person re-reads the text.
- Custom thumbnail upload through the API has not succeeded (HTTP 403, cause unknown); thumbnails
  are set by hand in YouTube Studio.
- Script success is not guaranteed: of the topics tried live, one (a drone) failed twice because
  the sources did not support its central concept. The success rate is not measured.
- `--auto` was run once live and stopped on that failing script; its success path is covered by
  tests only, not yet by a live run.
- Not exercised live: `REJECT`, upload failure recovery, fallback model.
- Visuals are simple diagrams; the voice is synthetic. No audience results yet.
- No scheduler is set up yet; no API server, Docker or RAG (out of scope).
- OAuth app in testing mode: sign in again about every 7 days.
- Suggestions come from a narrow search and lean towards technology.

## Notes
Piper is GPL-3.0; the `ljspeech` voice card states a public-domain dataset.
History of defects and decisions: [docs/engineering-log.md](docs/engineering-log.md).
