# Citation checker

Check whether each source in your draft supports the sentence that cites it.

![A draft about night work. One sentence says 32 ms, and the page marks that the source does not have this number](docs/images/main.png)

## What it does

For people who write or review texts with sources: researchers, students, editors, analysts. You give it a draft and
the text of its sources. It puts each cited sentence next to what its source says.

- Finds citations written as `[@key]`, `[@a; @b, p. 4]`, `[1]`, `[1, 3]` or `[1-3]`.
- Lists citations whose source you did not add.
- Marks numbers in your sentence that appear nowhere in the source.
- Shows up to three passages of the source that share the most words with your sentence.
- If you ask for it, an AI says for each citation whether the source supports it, supports part of it, or does not.
- Filters the results, and starts a new check from the old draft and sources when you have corrected something.

Without the AI, no citation is ever called supported. It stays "Not judged" until the AI has looked at it.

## How it works

```
draft + sources ──► sentences with a citation ──► for each sentence and source:
                    (no code, headings,             source there?
                     reference list)                numbers of the sentence in the source?
                                                    closest passages, by shared words
                                                          │
                                                          ▼ only if you ask
                                                    AI: label, quotes, explanation
                                                          │
                                                          ▼
                                                    code: are the quotes in the source?
```

The comparison runs in a background job, in a separate process with limits on time and memory. The AI judges one
citation per job. If it stops, for example because your AI budget is used up, the results so far stay and you can let
it go on later.

## Where AI is used, and how it is checked

Finding citations, missing sources, numbers and passages needs no AI.

The AI reads one sentence and its source and answers with a label, up to three quotes and a short explanation. Then
code checks the answer:

- Each quote must be in the source. Upper and lower case, spaces, ligatures and the style of quotes and dashes do not matter.
- "Supported" or "partly supported" without any quote that exists becomes "Needs review".
- "Supported" also becomes "Needs review" if one of the quotes is invented, or if a number of the sentence is not in the source.
- Invented quotes stay visible, crossed out.

A quote that exists does not prove that the label is right. Read the quote in its context.

If a source is longer than 100,000 characters, the AI only gets its 60 closest passages, and the result says so.

## How good it is

`uv run pytest tests/unit/test_citation_checker.py -q` checks the rules on small invented texts. One test runs the
bundled example: a draft with 5 citations and 2 sources, all invented. The check marks the one missing source and the
two sentences with a number that is not in the source, and nothing else. This shows that the rules work as described.
It does not show how often real drafts get a false or a missing mark.

The answers of the live AI have not been tried or measured. The tests use prepared answers.

## Try it with the API

Create a key on the account page. The check runs in the background, so read it a moment later.

```sh
curl $APP/api/v1/citation-checker/checks -H "Authorization: Bearer $KEY" -H "Content-Type: application/json" \
  -d '{"title": "Naps", "draft": "Recall rose by 18% after a nap [@lee2020].",
       "sources": {"lee2020": "We tested 84 workers. Recall was 12% higher after a nap."}}'
```

```json
{"id": "01a2a697-93ff-747b-84e6-8f1fde0cfbf5", "title": "Naps", "status": "working", "ai_status": "none", "sources": 1, …}
```

```sh
curl $APP/api/v1/citation-checker/checks/$ID/citations -H "Authorization: Bearer $KEY"
```

```json
[{"position": 1, "claim": "Recall rose by 18% after a nap.", "key": "lee2020", "verdict": "not-judged",
  "passages": [{"score": 1.81, "text": "Recall was 12% higher after a nap."}],
  "missing_numbers": ["18%"], "warnings": ["Numbers not found in source: 18%"], …}]
```

Add `"ai": true` to the first request to let the AI judge too.

## Limits

- **Size:** a draft of 500,000 characters, 300 sources, 1,000 citations. One request can be 5 MB in all. The AI judges
  checks with up to 100 open citations.
- **Formats:** plain text and Markdown in UTF-8. PDF and Word files must be converted first. Author and year citations
  such as "(Lee, 2020)" and footnotes are not found.
- **Keys** must match exactly, also in upper and lower case. For a file, the key is its name without the ending.
- **Numbers** are looked up in the whole source, not next to the same fact. A wrong number passes if the source has it
  somewhere else. Number words are read in English only. "Two in five" gives a mark even if the source says 40%, and so
  does a number that you calculated yourself. A decimal comma is read as two numbers.
- **Passages** share words, not meaning. A passage in other words is missed. Common words are only left out in English.
  Chinese, Japanese and Thai are written without spaces, so passages are rarely found for them.
- **Square brackets** with a number, such as a year `[2020]`, are read as citations.
- Everything after a heading "References", "Bibliography" or "Works cited" is left out, also an appendix. Headings in
  other languages are not recognised, so entries of such a list can show up as citations.

## Data and privacy

- **Stored:** the draft, the sources, the results, and the email address of the person who made the check (or
  "api key"). They stay until somebody deletes the check.
- **Who sees it:** every member of your organization, and programs with its API keys. Every member can delete a check.
- **Sent to Anthropic:** nothing, unless you ask for the AI. Then the cited sentences and the text of their sources
  are sent. Check that you may pass the sources on.
- **Deleting a check** removes the draft, the sources and all results at once. Daily backups keep a copy for 14 days.


## Run it on your computer

Needs [uv](https://docs.astral.sh/uv/) and Docker or Podman.

```sh
uv sync
deploy/dev.sh up                                                        # database, Redis, migrations
uv run uvicorn --factory entrypoints.api:create --port 8000 --reload    # http://127.0.0.1:8000
uv run platform-worker                                                  # in a second terminal
```

Sign up on the page. Without a mail server, the link to confirm your address is printed in the worker's log.
Everything except the AI features works without a key. To switch them on, set `ANTHROPIC_API_KEY` for the worker.

## Put it online

```sh
deploy/setup.sh                 # asks for domain, email and AI settings; creates passwords
deploy/deploy.sh --monitoring   # builds, backs up, migrates and starts everything with HTTPS
```

One server with 2 CPUs and 4 GB memory is enough to start. [docs/OPERATIONS.md](docs/OPERATIONS.md) covers the first
deployment, updates and undoing them, backups and restore, and what to do when something is wrong.

## What it comes with

| Part | What it does |
|---|---|
| Accounts | Sign-up, email confirmation, password reset, teams with roles, API keys, history |
| Separate customers | Every query names the customer, and Postgres row-level security enforces it again |
| AI spending limits | Per customer and for the whole service, reserved before each call |
| Background jobs | A queue in Postgres, saved together with the change that needs it |
| Monitoring | Grafana dashboard, Prometheus, and warnings by email: errors, speed, jobs, AI cost, database, disk, backups |
| Backups | Every day, checked when they are made, with a tested restore script |
| Build | GitHub checks lint, types and all tests against real Postgres and Redis, then publishes the image |

## Code

```
src/
  products/citation_checker/
    domain/             rules and calculations, without any framework
    application/        use cases, and the interfaces they need
    infrastructure/     Postgres and other outside systems
    api/  web/          HTTP routes, pages
  foundation/           accounts, limits, jobs, AI access, in the same layers
  entrypoints/          API server, worker, operator's commands
migrations/  deploy/  tests/  docs/
```

- [API](docs/API.md): every route. A running service describes each field at `/docs`.
- [Architecture](docs/ARCHITECTURE.md): how the parts work together, and why.

```sh
uv run ruff check . && uv run mypy && uv run pytest -q -n 4    # needs deploy/dev.sh up
```

## Not included

- Payments. Plans exist and are enforced; an operator sets them with `platform-admin set-plan`.
- Terms of service and a privacy policy. You need both before you take customers. Customers' texts are sent to
  Anthropic for the AI features, so name it as a processor of their data.
- Two-factor sign-in, single sign-on, and running on more than one server without changes to `compose.yaml`.

This repository is generated from a larger one that shares the foundation between products.
