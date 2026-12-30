# Second Brain for Work

An evidence-first meeting knowledge application. The first useful release turns the supplied `meeting-extract.json` into a browsable command center for atomic knowledge, persistent topics, review candidates, briefings, and conservative growth evidence.

## Install

One-time setup on a new machine. Commands are for Windows PowerShell, run from the repository root; on macOS/Linux use `backend/.venv/bin/python` instead of `backend\.venv\Scripts\python`, and `cp` instead of `Copy-Item`.

**You need:**

- Git
- Docker Desktop, running
- Python 3.12 or later
- [uv](https://docs.astral.sh/uv/), which installs the Python packages: `winget install --id=astral-sh.uv -e`, or `pip install uv` (on a Komatsu laptop, see the note below)
- Node.js 20.9 or later (22 or 24 if you want to run the frontend tests)
- Free ports 3000, 5050, 5432, 8000, 8333 and 23646
- Optional: Claude Code, signed in, or an `ANTHROPIC_API_KEY`. Only the `/ask` page needs it.

> **On a Komatsu laptop,** packages must come from KFrog, not from the public registries. Before steps 3 and 5, sign in with the JFrog CLI (`jf login`), then point all three package managers at KFrog: `jf setup npm --server-id <id> --repo mts-npm`, `jf setup pip --server-id <id> --repo <KFrog PyPI repo>` and `jf setup uv --server-id <id> --repo <KFrog PyPI repo>`. **uv ignores pip's settings**, so with only pip set up, uv downloads from public PyPI. If `jf` does not accept `uv`, update the JFrog CLI. If uv is not installed yet, run the pip setup first, then `pip install uv`, which gets uv from KFrog too. This does not cover step 4: `docker-compose.yml` names Docker Hub images directly, and the `seaweedfs-backup` image runs `pip install boto3` against PyPI while it builds. Arrange a KFrog source for those before you run it.

1. **Clone the repository.**

   ```powershell
   git clone https://github.com/manysc/second-brain.git
   cd second-brain
   ```

2. **Create the two local config files.** Git ignores both, so a fresh clone does not have them. The credentials below are the development ones that `docker-compose.yml` sets up.

   Create `backend/.env` with:

   ```dotenv
   DATABASE_URL=postgresql+psycopg://second_brain:second_brain@127.0.0.1:5432/second_brain
   S3_BUCKET=second-brain
   S3_PREFIX=meetings/
   S3_IMAGES_PREFIX=images/
   S3_ENDPOINT_URL=http://127.0.0.1:8333
   S3_REGION=us-east-1
   AWS_ACCESS_KEY_ID=second_brain
   AWS_SECRET_ACCESS_KEY=second_brain_dev_secret
   ```

   Then create the backup service's config, and in the new file set `access_key` to `second_brain` and `secret_key` to `second_brain_dev_secret`:

   ```powershell
   Copy-Item docker/seaweedfs-backup/s3.json.example docker/seaweedfs-backup/s3.json
   ```

   Do this before step 4. If `s3.json` is missing, Docker creates a folder with that name and the backups fail; to recover, delete the folder, create the file and run `docker compose up -d --force-recreate seaweedfs-backup`.

3. **Install the backend packages.** This includes PyTorch, so it is a large download. On a Komatsu laptop, set up uv for KFrog first (see the note above).

   ```powershell
   python -m venv backend/.venv
   uv pip install --python backend/.venv -r backend/requirements.txt
   ```

   uv does not compile the packages during the install, so the first start of the backend is slower than later ones.

4. **Load the sample meeting and start the Docker services.** The first command starts only SeaweedFS, the second creates the bucket and uploads `data/*.json`, and the third starts the other services. The backend ingests the files when it starts.

   ```powershell
   docker compose up -d --wait seaweedfs
   backend\.venv\Scripts\python scripts/seed_seaweedfs.py
   docker compose up -d --wait
   ```

   Keep this order. The `seaweedfs-backup` service backs up the bucket as soon as it starts; if the bucket does not exist yet, that backup fails with `NoSuchBucket` and is not retried for 30 days. To recover, run `docker compose restart seaweedfs-backup` after the bucket exists.

5. **Install the frontend packages.**

   ```powershell
   npm install
   ```

6. **Start the app.** On Windows, double-click `scripts\start-second-brain.cmd`, or run the commands in [Run locally](#run-locally). The backend creates the database tables on its first start, and downloads the embedding model from Hugging Face. If that download is blocked, the app still works with a simpler offline fallback (see [Hugging Face download troubleshooting](#hugging-face-download-troubleshooting)).

**Check that it works:** `http://localhost:3000/meetings` lists the sample meeting, `http://127.0.0.1:8000/docs` shows the API, and `npm run mcp:build` prints `build check passed`. If the meeting is missing, click **Ingest from SeaweedFS** on that page.

**To update later:** run `git pull`, repeat the `uv pip install` command from step 3 and `npm install`, then restart the app. Database changes are applied when the backend starts.

**Next:** to use your knowledge base from Claude, see [Connect Claude Desktop](#connect-claude-desktop) or, for Claude Code, [docs/mcp-server.md](docs/mcp-server.md).

(Changelog: added these install instructions, and corrected the Backend section, which said that `backend/.env` is committed and gave the wrong SeaweedFS port. A new `.gitattributes` keeps Unix line endings in `docker/`: on Windows, CRLF broke the weekly Postgres backup schedule and, in a fresh clone, the `postgres_backup` container's startup script. Step 4 now creates the bucket before it starts the backup services, because the first SeaweedFS backup failed on every new install.)

(Changelog: the Python packages are now installed with uv instead of pip, which was 3 to 10 times faster in tests on a Windows laptop. The setup hints printed by the launcher scripts say the same. An existing `backend/.venv` keeps working and does not need to be recreated.)

## Run locally

After the one-time [Install](#install):

```bash
docker compose up -d                                        # Postgres (pgvector) + SeaweedFS
cd backend && .venv/Scripts/python -m uvicorn app.main:app --reload   # API on :8000 (bin/python on macOS/Linux)
npm run dev                                                 # UI on :3000, in a second terminal at the repository root
```

Open `http://localhost:3000/dashboard`. The MCP server needs no start command: Claude Code and Claude Desktop launch it themselves.

### One-click start/stop (Windows)

After the one-time [Install](#install), double-click `scripts\start-second-brain.cmd` or `scripts\stop-second-brain.cmd`. Run `powershell -ExecutionPolicy Bypass -File scripts\second-brain.ps1 shortcuts` once to put both on the Desktop. Both wrappers call `scripts\second-brain.ps1` (`start`, `stop`, `status`, `shortcuts`):

- **start** starts Docker Desktop if the engine is down, runs `docker compose up -d --wait`, then starts the backend (`uvicorn --reload`, :8000) and the UI (`next dev`, :3000) as hidden processes that log to `.run\logs\`. It then runs the MCP build check and opens `/dashboard`. A part that is already running is left alone, and a port held by some other program is reported instead.
- **stop** ends the UI, the backend and every `brain-assistant` MCP process of this checkout, then runs `docker compose stop`. Containers and volumes are kept, and Docker Desktop stays up. It finds the processes by command line, so it also stops ones started by hand.
- **The MCP server** is a stdio server: Claude Code and Claude Desktop each launch their own copy, so there is nothing to start. After a stop, reconnect it with `/mcp` (Claude Code) or restart Claude Desktop. The shared HTTP server (`npm run mcp:serve-http`, see "Share with colleagues") is never started by the launcher, because sharing is opt-in, but **stop** ends it too.

(Changelog: added the one-click launcher.)

Tests use synthetic fixtures in `backend/tests/fixtures/`, and `scripts/seed_seaweedfs.py` uploads whatever `data/*.json` exists.


## Backend (meeting data via SeaweedFS)

The FastAPI backend in `backend/` loads meeting extraction files from a self-hosted [SeaweedFS](https://github.com/seaweedfs/seaweedfs) S3-compatible bucket instead of the local JSON file.

```bash
docker compose up -d seaweedfs
cd backend
python -m venv .venv && .venv\Scripts\activate  # or source .venv/bin/activate
uv pip install -r requirements.txt  # on a Komatsu laptop, set up uv for KFrog first (see Install)
```

`backend/.env` is gitignored, so create it once ([Install](#install), step 2, has values that match the compose services). `python-dotenv` loads it automatically on startup. Override any of them with real shell env vars if needed:

| Variable | Purpose | Example |
| --- | --- | --- |
| `DATABASE_URL` | Postgres connection string (required) | `postgresql+psycopg://second_brain:second_brain@127.0.0.1:5432/second_brain` |
| `S3_BUCKET` | Bucket holding meeting extract JSON files (required) | `second-brain` |
| `S3_PREFIX` | Key prefix to list under (optional) | `meetings/` |
| `S3_IMAGES_PREFIX` | Key prefix for images attached to topics (optional, defaults to `images/`) | `images/` |
| `S3_ENDPOINT_URL` | SeaweedFS S3 gateway URL (required) | `http://127.0.0.1:8333` |
| `S3_REGION` | Arbitrary region (SeaweedFS doesn't validate it) | `us-east-1` |
| `AWS_ACCESS_KEY_ID` / `AWS_SECRET_ACCESS_KEY` | Must match an identity in the `seaweedfs` compose service's config | `second_brain` / `second_brain_dev_secret` |
| `INGEST_ON_STARTUP` | Ingest all S3 extraction files into Postgres every time the backend starts (set `false` to skip, e.g. for tests/CI without S3 configured) | `true` |

Bootstrap the bucket with the sample extraction files (also reads `backend/.env` if run from `backend/`, or pass the same env vars manually):

```bash
python scripts/seed_seaweedfs.py
```

### Topic images

Images attached to a topic are stored in the same bucket as the extracts, under `S3_IMAGES_PREFIX`
(`images/topics/<topicId>/<imageId>.<ext>`), so ingestion (which only reads `S3_PREFIX`) never sees
them and the `seaweedfs-backup` service backs them up with everything else. Postgres keeps only the
metadata (`topic_images` table). The bucket stays private: the browser loads images through the
Next.js route `/api/topics/<id>/images/<imageId>`, which proxies the FastAPI endpoint. Uploads accept
PNG, JPEG, GIF and WebP up to 5 MB (checked on the file's bytes, not its name), and deleting an image
or a topic removes the S3 objects too.

### When extracts are processed

Uploading a file to the bucket does not, by itself, make it show up in the app — it needs to be
ingested (the `IngestExtracts` use case in `backend/app/application/use_cases/ingestion.py`) into
Postgres first. Ingestion now runs automatically every time the backend starts (in the FastAPI
`lifespan` hook in `backend/app/presentation/api/app_factory.py`, gated by
`INGEST_ON_STARTUP`), so restarting the server is enough to pick up new or changed extraction files.
If SeaweedFS or Postgres is unreachable at startup, the failure is logged and the API still starts,
serving whatever was already ingested. To re-ingest without restarting the server (or to disable the
startup hook in `INGEST_ON_STARTUP=false` environments), click **Ingest from SeaweedFS** at the top of
`/meetings` (`IngestMeetingsButton` → `ingestMeetingsAction` → `POST /api/ingest`), or run the same
logic from the command line:

```bash
python scripts/ingest_to_postgres.py
```

All three paths call the same `ingest.ingest_and_commit()`, which lists every object under `S3_PREFIX` in
the bucket, parses each as a meeting extraction, embeds each `KnowledgeItem` description, and upserts
meetings/items/topics/review candidates into Postgres. It returns an `ingest.IngestSummary` that
splits the distinct meetings it saw into **new** (not in Postgres before the run), **updated** (already
there, but at least one meeting/item/review-candidate row was inserted or changed) and **unchanged**.
`POST /api/ingest` returns `{"meetings": <total>, "new": n, "updated": n, "unchanged": n}`; it answers
`409` while another run (including the startup one) is still in progress, `503` when SeaweedFS can't
be reached, and `422` when an extract is malformed. The button shows the result inline (e.g.
"2 new meetings, 1 updated · 64 checked" or "No new or changed meetings · 64 checked") and refreshes
every page ingestion can change; the startup log and the CLI script print the same three numbers. There is still no
file watcher or webhook — ingestion only happens on backend startup, from the button, or when the
script is run explicitly. Re-running it is safe
and idempotent: rows are keyed by the normalized `meeting_id:candidate_id` identity and upserted
(`ON CONFLICT DO UPDATE`), and a human's review decision (`status`) is never clobbered by a re-ingest.
A knowledge item's `topic_id` is likewise only assigned the first time that identity is seen, so
re-ingesting an unchanged file never resurrects a topic the user manually reassigned or deleted the
item from. Different files never dedupe against each other purely by content: two candidates only
collapse into one row if they resolve to the same `meeting_id:candidate_id`; otherwise similar or
duplicate-sounding items across meetings stay as separate rows, linked only loosely after the fact via
the embedding-based "similar items" and topic-merge-suggestion features described below.

#### Ingesting the same meeting from multiple LLM extracts

Two different LLMs (or two runs) sometimes each produce their own extraction file for the *same*
meeting. Name the files `<meeting-key>--<variant>.json` (e.g. `standup-2026-09-08--gpt4.json` and
`standup-2026-09-08--claude.json`) so `ingest._derive_meeting_identity` recognizes them as one
canonical meeting: both files upsert into a single `MeetingRow` keyed by `<meeting-key>`, while
`<variant>` namespaces each file's item/review-candidate ids (`meeting_id:variant:candidate_id`) so
the two LLMs' independently-numbered candidates never collide. Files without `--` behave exactly as
before (the whole filename stem is the meeting key). Files that don't share a `<meeting-key>` are
still treated as unrelated meetings, even if their content is similar.

Within one canonical meeting, a new idea/decision/action/question is compared by embedding cosine
distance against that meeting's existing items **of the same type** before insert; a close match (same
`DUPLICATE_MATCH_THRESHOLD` used by the review-accept dedup, defined in `app/domain/policies.py`) reinforces the
existing item's confidence to `HIGH` instead of inserting a duplicate row. This dedup is scoped to
the one meeting, not global — items that merely *sound* similar across different meetings are left
alone, same as the paragraph above. It is also scoped to the item type: an action that restates a
decision ("Rename the KPI label" as both the decision and the follow-up) is kept as its own action,
since folding it into the decision would hide an open follow-up. (Before 2026-10-30 the match ignored
type; items absorbed that way are created on the next ingest, because their ids were never stored.)

#### Meetings with no source link

The extraction tool doesn't always have a recording/transcript URL to attach to a meeting (e.g. a 1:1
with nothing recorded) and emits `"source_url": null` in that case. `ingest.RawMeetingInfo.source_url`
accepts this and `ingest._normalize_extraction` falls back to the extraction file's own name (e.g.
`YP-MS_1-1_Meeting-Extract_092326.json`) so the meeting still carries a human-identifiable reference
back to its source file instead of failing ingestion outright.

The same goes for `"meeting_id": null`: the JSON's own meeting id is never used (the S3 key is), so
`RawMeetingInfo.meeting_id` is optional. (Changelog: a null `meeting_id`, as in
`YP-MS_1-1_Meeting-Extract_101526.json`, used to abort the whole ingestion run with "is not a recognized
single-meeting or bundle extraction file". That error now also names the fields that failed validation,
e.g. `meeting.meeting_id: Input should be a valid string`.)

#### Ingesting a multi-meeting bundle

A file can also be a **bundle** covering several meetings at once (e.g. a register export), instead
of one meeting's fields directly at the top level. The extraction tool isn't stable about the exact
bundle shape (it has named the array of per-meeting entries `extractions` in one file and `meetings`
in another, and doesn't always repeat `schema_version` on each entry), so `ingest.parse_meetings_from_s3`
(used instead of `parse_meeting_from_s3` for this shape) detects a bundle structurally instead of by
a fixed key name: if the whole file doesn't parse as one meeting, it looks for the top-level list
whose entries each have their own `"meeting"` key (`ingest._find_bundle_entries`) — which correctly
skips look-alike summary lists (e.g. a `coverage` array of flat `meeting_id`/`date`/count rows) that
aren't per-meeting extractions. Each entry found this way becomes its own `Meeting`, keyed
`<meeting-key>-<n>` (`<n>` is the entry's 1-based position in the array) so the meetings from one
bundle file never collide with each other. Everything downstream (topic matching, dedup,
`--<variant>` namespacing) works exactly as it does for a single-meeting file.

A file can also be single-meeting-*shaped* (no nested `extractions`/`meetings` array) while actually
covering several real meetings flattened into one — a register export whose candidates each embed a
`source meeting MTG-... (date, ...)` annotation inside `evidence.context` instead of being nested
per meeting. `ingest._split_by_embedded_source_meeting` detects this (only when at least one
candidate carries the annotation — a genuine single meeting's evidence never does) and regroups
candidates by their tagged source meeting into one `Meeting` per date, again keyed
`<meeting-key>-<n>`. `review_candidates` have no `evidence.context` to tag them with, so they can't
be attributed to a specific source meeting; they're kept together in one extra
`<meeting-key>-review` record instead of being dropped. If only some candidates carry the
annotation, ingestion fails loudly rather than guessing which meeting the untagged ones belong to.
A trailing "(N meetings)" annotation on the register's own title (e.g. "DC-MS 1:1 Meeting Register
(12 meetings)") is stripped for every derived meeting, since it describes the whole file rather than
any individual split-out meeting.

## Semantic embeddings (sentence-transformers)

Ingestion (`backend/app/application/use_cases/ingestion.py`) embeds every `KnowledgeItem` description with
`sentence-transformers` (`all-MiniLM-L6-v2`, 384 dimensions) and stores the vector in the
`knowledge_items.embedding` pgvector column. This powers two features that plain-text/explicit
links can't cover on their own:

- **"Similar items"** (the `FindSimilarItems` use case, surfaced on `/items/[id]`) — nearest
  neighbors by cosine distance, a supplement to (not a replacement for) the evidence-grounded
  `related_ids` links.
- **Duplicate detection on Accept** (the `DecideReviewCandidate` use case, used by the `/review` page) — when
  a review candidate is accepted, its description is embedded and compared against existing
  items; a close match is merged into instead of creating a duplicate `KnowledgeItem`.

If the model weights can't be downloaded (no network, or a blocked host such as a corporate TLS
proxy), `backend/app/infrastructure/external_services/embeddings.py` catches the failure and falls back to a deterministic offline
`HashingVectorizer` so the pgvector pipeline still runs end-to-end. It self-upgrades to the real
model automatically once the download succeeds - no code change or re-ingestion required.

`embed_texts` memoizes vectors by exact text in a bounded in-process LRU (4096 entries), so repeat
texts (pending review candidates re-ranked on every `/review` load, a candidate's description when
it's accepted) skip the model. The FastAPI app also warms the model in the background at startup,
so the first request after a restart doesn't stall on loading it.

### Hugging Face download troubleshooting

`sentence-transformers` fetches `all-MiniLM-L6-v2` from the Hugging Face Hub on first use and caches
it under `~/.cache/huggingface`. On a network with a TLS-inspecting proxy (e.g. Zscaler):

- `uv pip install --python backend/.venv pip-system-certs` fixes `CERTIFICATE_VERIFY_FAILED` errors by making Python trust the
  OS certificate store instead of only its bundled CA list.
- `uv pip install --python backend/.venv "huggingface_hub[hf_xet]"` enables the faster `hf_xet` transfer backend, which can
  succeed where the default HTTP downloader stalls or is blocked; set `HF_HUB_DISABLE_XET=1` to force
  the legacy backend if `hf_xet` itself is the one being blocked.
- Some proxies block only the CDN subdomain that serves the actual model weights (`huggingface.co`
  itself and small config/JSON files still resolve fine). If the download still fails after the above,
  it's likely a network policy block rather than a client-side bug - the offline `HashingVectorizer`
  fallback above keeps everything else working until it's unblocked.

## Architecture

```mermaid
flowchart LR
  S3[Extraction JSON in SeaweedFS] --> Ingest[IngestExtracts use case]
  Ingest --> PG[(Postgres + pgvector)]
  PG --> UC[Application use cases]
  UC --> REST[REST API]
  UC --> MCP[MCP server]
  REST --> UI[Next.js UI]
  MCP --> Claude[Claude Code and the Ask page]
```

Both the Python backend (`backend/app/`) and the Next.js frontend (`src/`) follow Clean Architecture: Domain, Application, Infrastructure and Presentation layers, with dependencies pointing inward and one composition root per process. [architecture.md](architecture.md) has the directory map, the rules for each layer and how they are enforced.

- **Backend.** Business rules live on domain entities and services (`app/domain`). Each operation is a use case (`app/application/use_cases`) that works through ports; SQLAlchemy, S3 and the embedding model sit behind those ports in `app/infrastructure`. The REST API and the MCP server (`app/presentation`) call the same use cases, so they cannot drift apart.
- **Frontend.** `src/app` is only the Next.js routing shell. Pages load data through use cases (`src/Application/UseCases`) obtained from `src/composition.ts`; server actions and route handlers are thin controllers (`src/Presentation/Controllers`); the HTTP client for the backend is an adapter (`src/Infrastructure/ExternalServices/BackendApiClient.ts`). `src/Domain` mirrors the backend's API schemas and holds the rules the UI applies to them.

UI components do not invent conclusions: topic and growth pages state when evidence is insufficient.

(Changelog: the codebase was reorganized into these layers. The REST contract, the MCP tool contract and the UI behave as before. `backend/app/data.py`, `ingest.py`, `models.py` and the other flat modules, `backend/mcp_server/`, `src/lib/` and `src/components/` no longer exist; their code now lives in the layers above. One visible difference: `GET /api/graph` returns its edges in a stable order, where it used to vary between backend restarts.)

## Routes

`/dashboard`, `/meetings`, `/meetings/[id]`, `/items`, `/actions`, `/questions`, `/decisions`, `/topics`, `/topics/[id]`, `/review`, `/briefing`, `/graph`, `/ask`, `/growth`, `/growth/impact`, and `/growth/career`.

## Graph view

`/graph` renders items as a force-directed graph. Hovering an item shows its full description; clicking it opens a side panel with its type, confidence, owner, topic, priority and a link to the source meeting. Clicking a topic node re-centers the graph on that topic. (Changelog: fixed item nodes not responding to hover/click because the custom pointer-area painter only covered topic nodes.)

## Topic suggestions

`backend/app/domain/services/topic_ranking.py` ranks existing topics for items that don't have one yet. It mixes four signals:

- cosine similarity to each topic's mean item embedding
- a vote among the item's 10 nearest categorized items
- matches on distinctive topic-name and tag tokens (tokens shared by 3+ topic names, like "strategy", are ignored)
- when no topic is a close embedding match (best centroid < 0.6), TF-IDF overlap with the descriptions of the topic's items

The ranker is DB-free and is tested in `backend/tests/test_topic_suggestions.py`. Scores map to HIGH (≥ 0.60), MEDIUM (≥ 0.50) or LOW confidence bands.

In a leave-one-out test on the categorized items, it ranked the correct topic first ~67% of the time and in the top 3 ~85% of the time. The previous centroid-only match scored 62% / 80%. The top pick was right ~91% of the time in the HIGH band, ~84% in MEDIUM and ~50% in LOW. Larger embedding models (bge-base/large, gte-base) scored within ~1 point of all-MiniLM-L6-v2, so the model was kept.

It powers:

- **Uncategorized topic page** (`GET /api/topics/suggested-item-topics`, `SuggestedItemTopics`): every Uncategorized item gets its top 3 candidate topics.
  - Items are grouped under their best match, with groups holding the most HIGH-confidence items first.
  - HIGH items are pre-selected, and "Move N selected to …" confirms a whole group.
  - "File N selected into M topics" confirms every group's selected items in one click. The Select **High** / **High + medium** / **None** presets change the selection across all groups at once.
  - The 2nd and 3rd candidates are one-click alternatives, and an "Other topic…" picker moves an item anywhere else.
  - When no existing topic fits, **+ New topic…** (per item) and **Move N selected to new topic…** (per group) create a topic and file the items into it in one step. Typing the name of an existing topic (any case) reuses that topic instead of creating a duplicate.
  - Every move from the panel (single item, group or all groups) can be undone. An undo bar sends that batch back to Uncategorized, where the items reappear still checked so you can untick the wrong ones and file the rest again.
  - Nothing moves without a click.
- **Review Center** (`/review`): the topic picker for a pending candidate, and the "use existing topic" hint on new-topic proposals, are pre-selected with the top-ranked topic when it's at least MEDIUM confidence.

- **Filing without a human in the loop**: ingestion, and accepting a review candidate via the API without a topic. Either one files an item under the top-ranked topic only when that is at least MEDIUM confidence; otherwise the item goes to Uncategorized. At ingestion this is the third step, after an exact match of the extractor's `theme` with a topic name and a majority vote of the topics of the item's related items. Steps two and three also run for items without a theme. A topic found by name or through links is passed on to linked items of the same extract that are still unmatched; a ranker match is not.

(Changelog: ingestion and accept-without-topic used to require a ≥ 0.6 centroid match, and ingestion sent every item without a `theme` straight to Uncategorized. The extractor sets `theme` only on ideas, so a decision, action or question with no related item that matched always landed there. In a 5-fold cross-validation over the 1,499 filed decisions, actions and questions, the centroid rule filed 33% of them at 79% precision; the MEDIUM band files 40% at 88%. Re-ingesting October's 530 items into a copy of the database: decisions, actions and questions filed automatically went from 34 (31 where a person has them now) to 69 (65), ideas from 53 (48) to 48 (42), and Uncategorized from 443 to 413. `ITEM_TOPIC_MATCH_SIMILARITY` and `similarity.closest_topic` are gone. Most items still land in Uncategorized because nothing in the extract names their topic: the extractor should set a theme on every item, see `docs/extraction-theme-guidance.md`.)

(Changelog: replaced the single-centroid, ≥ 0.6, top-20 suggestion list, which surfaced 6 of 346 Uncategorized items, with ranked top-3 candidates for every item, a confidence band and grouped bulk confirmation. The Review Center pre-selection now uses the same ranker.)

(Changelog: moves from the suggestions panel are now optimistic. Moved rows disappear immediately and reappear with an error banner if the move fails, instead of waiting for a full page re-render. The panel mounts a single "Other topic…" picker on demand instead of one per row and receives only the fields it displays. The Uncategorized page renders the first 25 item cards per column, with a "Show more" link (`?limit=`); other topics are unchanged. This took the page from ~12.5 MB / ~12s to ~4.4 MB / ~4s in dev.)

(Changelog: to cut review fatigue, the suggestions panel gained a single "File N selected into M topics" button covering every group, High / High + medium / None selection presets, and undo for the last move. Filing a batch now takes one click instead of one per group. `moveSuggestedItemsAction` now takes a list of `{ itemIds, topicId }` moves and revalidates once per batch.)

(Changelog: the suggestions panel can now create a topic while you review. `createTopicAndMoveItemsAction` creates the topic and moves the items in one step, and these moves can be undone like any other panel move. Undo returns the items to Uncategorized but keeps the new, now-empty topic, which can be deleted from its page.)

## Ask page

`/ask` (`src/Infrastructure/ExternalServices/ClaudeAgentSdkAsk.ts`, reached through `src/app/api/ask/route.ts`) calls `@anthropic-ai/claude-agent-sdk`'s `query()` with no auth option set, so it authenticates with whatever credential the Agent SDK finds in the environment. With no `ANTHROPIC_API_KEY` set, it falls back to the logged-in Claude Code / VS Code extension session (`~/.claude/.credentials.json`) — that is, your Claude Pro OAuth session, not a raw Anthropic API key. That means data-sharing settings for these requests are governed by that account's own "Help improve Claude" setting (claude.ai/settings/data-privacy-controls), not by anything in this app.

`/ask` and Claude Code can both change data through the MCP server, but only when asked: `brain_create_topic` (new empty topic), `brain_move_items` (move up to 25 items into one topic, all or nothing) and `brain_update_item` (single item status, priority or topic), plus the add/edit-item and note tools. (Changelog: writes were off before. `.mcp.json` now defaults `BRAIN_MCP_ALLOW_WRITES` to `true`, and `/ask` launches the server with writes on as actor `second-brain-ask`. `/ask` still denies `brain_delete_item`. Set `BRAIN_MCP_ALLOW_WRITES=false` to turn writes off for Claude Code. To use the tools from sessions in other folders, register the server at user scope; `docs/mcp-server.md` has the command. See `docs/mcp-server.md`.)

## Connect Claude Desktop

Claude Desktop can use the same `brain-assistant` MCP server as Claude Code. Desktop does not read `.mcp.json`, so register the server in its own config file.

1. **Prepare the server once.** Run `docker compose up -d`, create `backend/.venv` and install `backend/requirements.txt` (see [Backend](#backend-meeting-data-via-seaweedfs)), and make sure `backend/.env` defines `DATABASE_URL`. Then run `npm run mcp:build` and check that it prints `build check passed`. The MCP server reads Postgres directly, so the FastAPI backend and the Next.js UI do not need to be running.
2. **Open the config file.** In Claude Desktop go to **Settings → Developer → Edit Config**. This opens `claude_desktop_config.json` and creates it if it is missing. Use the menu instead of guessing the path, because the location depends on how Desktop was installed:
   - Windows (standard installer): `%APPDATA%\Claude\claude_desktop_config.json`
   - Windows (Microsoft Store / MSIX install): a per-package folder, for example `%LOCALAPPDATA%\Claude-Data\claude_<id>\claude_desktop_config.json`
   - macOS: `~/Library/Application Support/Claude/claude_desktop_config.json`
3. **Add the server** under `mcpServers`, merging with any servers already there. Use the absolute path to your clone; the launcher finds `backend/` from its own location, so the working directory does not matter:

   ```json
   {
     "mcpServers": {
       "brain-assistant": {
         "command": "node",
         "args": ["C:\\path\\to\\second-brain\\scripts\\mcp-server.mjs"],
         "env": {
           "NODE_ENV": "development",
           "BRAIN_ENV": "development",
           "BRAIN_MCP_ALLOW_WRITES": "true"
         }
       }
     }
   }
   ```

   In JSON, Windows backslashes must be doubled (`\\`), or use forward slashes (`C:/path/to/second-brain/scripts/mcp-server.mjs`). If Desktop cannot find `node`, replace `"node"` with the full path to it (from `where node` on Windows, `which node` on macOS).
4. **Restart Desktop completely.** On Windows, quit from the system-tray icon; on macOS, use Cmd+Q. Closing the window leaves the app running, and the server reads its settings only at startup.
5. **Check the connection.** **Settings → Developer** should list `brain-assistant` as running, and its tools appear in the chat's tools/connectors menu. Ask "Run brain_health" in a new chat to confirm that it reaches the database.

**Writes.** With `"BRAIN_MCP_ALLOW_WRITES": "true"`, Desktop can add and edit items, add notes, create topics and move items. Desktop asks for approval before each tool call unless you allow the tool permanently. Set the value to `"false"` (or remove it) for read-only access. The value in Desktop's config beats `backend/.env`, because the server loads `.env` without overriding variables the client already set. Writes are stamped with the dev actor `claude-code-dev`; add `"BRAIN_MCP_ACTOR": "claude-desktop"` to `env` to tell them apart in the stderr audit lines.

**Troubleshooting.** Desktop writes each server's stderr to `mcp-server-brain-assistant.log`, in `%APPDATA%\Claude\logs\` on Windows and `~/Library/Logs/Claude/` on macOS. Look there for the launcher's messages (for example `Python interpreter not found`). The fixes in the troubleshooting table of [docs/mcp-server.md](docs/mcp-server.md#troubleshooting) apply to Desktop too: on a `FORBIDDEN` error for a write, check `BRAIN_MCP_ALLOW_WRITES` in Desktop's own config first, then restart Desktop.

(Changelog: added setup instructions for Claude Desktop. The server itself is unchanged.)

## Share with colleagues (read-only over HTTP)

`npm run mcp:serve-http` runs the MCP server as a network service so colleagues' Claude Desktop or Claude Code can query your knowledge base. Shared access is always read-only: the server turns writes off in this mode, whatever `BRAIN_MCP_ALLOW_WRITES` says, and write tools return `FORBIDDEN`.

**Before you share, decide what they may see.** Anyone with the token can read everything in the database the server points at, including 1:1 notes and anything personal in them. To share only some meetings, run this server against a separate database: set `DATABASE_URL` in the shell before starting it (shell variables beat `backend/.env`) and ingest only the shareable extracts into that database, for example from their own `S3_PREFIX`.

**On your machine**

1. Generate a token: `backend/.venv/Scripts/python -c "import secrets; print(secrets.token_urlsafe(32))"`.
2. Add it to `backend/.env` as `BRAIN_MCP_HTTP_TOKEN=<token>`, plus `BRAIN_MCP_HTTP_HOST=0.0.0.0`. The default host, `127.0.0.1`, accepts connections only from your own machine. The port defaults to `8765` (`BRAIN_MCP_HTTP_PORT`).
3. Allow the port through Windows Firewall from an admin PowerShell (check with IT that serving from your laptop is acceptable first). Use the profile that `Get-NetConnectionProfile` shows for the company network, which is often `Private` rather than `Domain`: `New-NetFirewallRule -DisplayName "second-brain MCP" -Direction Inbound -Protocol TCP -LocalPort 8765 -Action Allow -Profile Private,Domain`.
4. With `docker compose up -d` running, start the server with `npm run mcp:serve-http` and leave the terminal open. It logs `Uvicorn running on http://0.0.0.0:8765`, and each request after that with the caller's IP. Colleagues use `http://<your-hostname-or-IP>:8765/mcp`. If your machine name is not in the company DNS (`Resolve-DnsName <hostname>` fails), give them your IP address from `ipconfig`, and send it again whenever it changes.
5. Before setting anything up, have the colleague check that they can reach you: `Test-NetConnection <your-hostname-or-IP> -Port 8765` should report `TcpTestSucceeded : True`.
6. Send each colleague the URL and the token in a direct message, not a channel.

To stop sharing, press Ctrl+C. To cut off everyone who has the token, change `BRAIN_MCP_HTTP_TOKEN` and restart. Colleagues lose access whenever your laptop sleeps, leaves the network or stops Docker.

**On a colleague's machine: Claude Desktop.** **Settings → Connectors → Add custom connector** does not work here. Those connections come from Anthropic's cloud, which cannot reach a laptop on the company network. Instead, run a small local bridge, [`mcp-remote`](https://www.npmjs.com/package/mcp-remote). It needs Node.js, and per company policy `npx` must download it through KFrog:

1. Put a current KFrog identity token in `~/.npmrc` (`%USERPROFILE%\.npmrc`): `//kfrog.komatsu.com/artifactory/api/npm/:_authToken=<KFrog token>`. An expired token makes `npx` fail with `E401`. The token you use for `uv`/pip works too.
2. Add this under `mcpServers` in `claude_desktop_config.json` (**Settings → Developer → Edit Config**), then quit Desktop from the tray and reopen it:

   ```json
   "second-brain": {
     "command": "npx",
     "args": ["-y", "mcp-remote", "http://<your-hostname>:8765/mcp", "--allow-http", "--header", "Authorization:${BRAIN_AUTH}"],
     "env": {
       "BRAIN_AUTH": "Bearer <token>",
       "npm_config_registry": "https://kfrog.komatsu.com/artifactory/api/npm/mts-npm/"
     }
   }
   ```

   `npm_config_registry` makes `npx` fetch `mcp-remote` from KFrog instead of public npm. `--allow-http` is needed because the URL is not HTTPS. The header value goes through `env` because Windows splits arguments that contain spaces.
3. In a new chat, ask Claude to "run brain_health with the second-brain tools". If you also have `brain-assistant` configured, name `second-brain` so Claude uses the shared one.

(Tested 2026-12-18 with Claude Desktop for Windows and `mcp-remote` 0.18.3 from KFrog, against `127.0.0.1`.)

**On a colleague's machine: Claude Code.** It connects directly, with no bridge: `claude mcp add --transport http --scope user second-brain http://<your-hostname>:8765/mcp --header "Authorization: Bearer <token>"`.

**Limits.**
- The connection is plain HTTP, so the token and the results cross the network unencrypted. Share only on the company network.
- **Not over Cisco AnyConnect.** The VPN client refuses incoming connections to its own address (seen 2026-12-18: the server answered on `127.0.0.1` and on the Wi-Fi address, but its VPN address refused the connection even from the same laptop). Sharing from a laptop works only when it sits on the office network itself. Otherwise, run the server on a host the team can reach.
- Everyone uses the same token, so the server cannot tell colleagues apart; the request log shows only IP addresses.

(Changelog: new `--http` mode for the MCP server (`npm run mcp:serve-http`): it serves the same tools over the MCP SDK's streamable HTTP transport at `/mcp` and requires a bearer token, checked by `SharedTokenVerifier` in `backend/app/presentation/mcp/server.py` (`BRAIN_MCP_HTTP_TOKEN`, 32 or more characters). It listens on `127.0.0.1:8765` unless `BRAIN_MCP_HTTP_HOST`/`BRAIN_MCP_HTTP_PORT` say otherwise, and is always read-only. The stdio server is unchanged.)

## Other implemented features

A few smaller features exist in the code and API but aren't covered elsewhere in this README:

- **Tags** — free-text tags on both items and topics (`ItemTags` / `TopicTags` / `TagChip` components), added and removed via `POST`/`DELETE /api/items/{id}/tags` and `/api/topics/{id}/tags`. An item can hold at most a fixed number of tags; exceeding it is a `400`.
- **Notes** — beyond appending a note, notes can be edited and deleted on both items and topics (`NotesSection`; `POST`/`PATCH`/`DELETE` on `/api/items/{id}/notes/{noteId}` and `/api/topics/{id}/notes/{noteId}`).
- **Manual item and topic management** — `AddItemForm` and `EditItemForm` let a person create or edit a knowledge item directly from the UI (recorded as a manual entry, not sourced from a meeting extract). Topics can likewise be created, edited, and deleted outright (`POST`/`PATCH`/`DELETE /api/topics`), and a manually-added item can be deleted (`DELETE /api/items/{id}`).
- **Newest first** — the topic page (each column, and the item quoted under "Current situation"), `/items`, `/actions`, `/decisions`, `/questions` and `/briefing` show recent items at the top. An extracted item is as recent as its meeting; an item added by hand uses its own creation time (`knowledge_items.created_at`, `createdAt` in the API, null on extracted items). (Changelog: all hand-added items share the synthetic `manual` meeting, so they used to count as old as that meeting and came in no particular order, and "Current situation" quoted an arbitrary item.)
- **Independent status controls** — an item's or a topic's status can be changed directly (`PATCH /api/items/{id}/status`, `PATCH /api/topics/{id}/status`), separate from the priority-classification system.
- **Item-level manual priority override** — `PATCH /api/items/{id}/priority-override` mirrors the topic priority override (see Automatic Topic Priority Classification) but scoped to a single item.
- **Topic merge suggestions** — `GET /api/topics/suggested-merges` and the `SuggestedTopicMerges` component surface candidate topics worth merging, ahead of the `POST /api/topics/{id}/merge` call.
- **Topic proposals from register-derived meetings** — `GET /api/review/topic-proposals`, `POST /api/review/topic-proposals/accept`, and `POST /api/review/topic-proposals/reject` (`TopicProposalCard`) let a reviewer turn a suggested new topic name into a real topic, or reject it — distinct from the regular per-candidate review flow in `/review`. Picking a topic in a card's "or file under existing topic" dropdown files the proposal right away, with no Accept click. Accept is still used to keep the pre-selected topic or to create a new one. Like candidate decisions, the card disappears at once (`TopicProposalList`) and comes back with an error banner if saving fails.
- **Instant Accept/Reject on `/review`** — `ReviewCandidateList` hides a candidate as soon as Accept or Reject is clicked and calls `decideReviewCandidateAction`, which returns instead of redirecting; on failure the candidate reappears with an error banner. (Changelog: Accept used to wait for a full redirect and page re-render. `GET /api/review` now queries pending candidates directly (the `ListPendingReview` use case) instead of loading every meeting and item, and the zero-shot priority classifier pipeline, when enabled, is built once per process instead of on every accept. The topic ranker behind `/api/review`, `/api/review/topic-proposals` and the Uncategorized topic suggestions (`TopicRankerCache` in `app/application/services/topic_ranker_cache.py`) is now cached and reused until a fingerprint of topic names/tags and item descriptions/embeddings changes. Writes made by the MCP server from another process count too. That removes a ~1.4s rebuild from each of those requests.)
- **Review on the meeting page** — `/meetings/[id]` renders its pending review candidates with the same `ReviewCandidateList` as `/review` (topic picker, instant Accept/Reject). (Changelog: Accept and Reject there were plain buttons with no handler, so clicking did nothing. Decided candidates now show read-only as Accepted/Rejected, and `decideReviewCandidateAction` also revalidates the meeting detail pages.)
- **Related topics** — `GET /api/topics/{id}/related` and the `RelatedTopics` component show topics connected to the one being viewed.
- **Follow-up digest** — `GET /api/follow-up` returns the items worth raising at the next meeting, grouped under the highest-priority topics; this is the data source behind `/briefing`. Parameters: `limit` (topics, default 5), `dueSoonDays` (default 7), `maxAgeDays` (default 30, `0` turns it off) and the repeatable filters `stakeholder`, `meetingId` and `topicId`. The response also carries `hiddenStaleCount`, `maxAgeDays` (null when off) and `totalTopics` (topics with something to raise before `limit` cut the list).
  - **Age cut-off.** Items have no date of their own, so an item's last activity is the latest of its meeting date, its newest note, its manual priority override and, for an action, its due date. An item with no activity in `maxAgeDays` is left out and counted. An item with no known date is never hidden, and items added by hand ignore the date of the synthetic `manual` meeting. A hidden item also stops keeping a decision in the digest. (Changelog: there was no cut-off before, so open questions and long-overdue actions stayed in the digest until a person closed them. `/briefing` and the endpoint now show fewer items by default.)
  - **Order.** Topics are ranked by priority. The items in each topic go newest first, as on the topic page; items from the same day go questions, then actions by due date, then decisions. (Changelog: items used to be sorted by type and due date only, so old ones could sit above recent ones. The items on the "Suggested new topics" cards on `/review` are now newest first too; they were sorted by id.)
  - **Filters.** Any of the values within one filter, all filters together. A stakeholder is matched by whole words, ignoring case, against an item's owner and stakeholders: "Akshay" covers "Akshay", "Akshay Chowdu", "Akshay / QA (reported)" and "Akshay and Nando", but not "Akshaya". The Stakeholders menu lists each person once: combined entries are split on `/`, `,`, `;`, `&`, `+` and "and" (text in parentheses dropped), and a full name is folded into a listed first name it starts with. A topic filter decides which topic cards are ranked; "Related in other topics" can still point outside them. A value that matches nothing gives an empty digest, not an error.
- **Briefing filters** — `/briefing` has a filter bar (`BriefingFilterBar`): checklists for stakeholders, meetings and topics, a "Hide items with no activity in 30 days" toggle (on by default) and a "Topics to show" choice of 5, 10, 20 or 50. Everything is kept in the URL (`/briefing?stakeholder=Ana&meeting=<id>&topic=<id>&stale=show&limit=10`), so a filtered briefing can be bookmarked. The page says how many items the cut-off hid, with a link to show them, and "Showing 5 of 12 topics" when the limit cut the list. Topics picked in the filter are all shown, whatever the limit. (Changelog: the page always showed the top five topics over the whole knowledge base.)
- **Free-text search** — `GET /api/search?q=` does keyword search across items and topics, separate from the embedding-based "similar items" feature described above.
- **Ask page model picker** — `GET /api/ask/models` lists the models available to `/ask`, letting the user choose which one answers a question.
- **Ask timeouts** — `/ask` no longer cuts an answer off 120 s after the request starts (Changelog: slow MCP start-up or several tool calls could end a still-streaming answer with "The request timed out or was cancelled."). `postAsk` now aborts only after 120 s with no event from the agent (every streamed event restarts the clock), with a 10-minute hard cap. A timeout reports "The request timed out…" and Stop or a closed tab reports "The request was cancelled."

## Source mapping

Ideas, decisions, actions, and questions become a common `KnowledgeItem`. Evidence retains speaker, quote, context, and nullable timestamp. `related_candidate_ids` are preserved as source relationships; the UI does not assign a stronger semantic edge than the source proves. Review candidates remain pending and are never automatically promoted. Qualitative confidence remains High, Medium, or Low.

## Testing and limitations

| Command | Covers |
| --- | --- |
| `cd backend && .venv/Scripts/python -m pytest -q` | Domain and use-case unit tests (no database), integration tests against Postgres (skipped when it is unreachable), the REST and MCP contract snapshots, and the layer-dependency check. |
| `npm run mcp:test` | The MCP server suite only. |
| `npm test` | Vitest: frontend domain rules, use cases against in-memory fakes, the backend API client, controllers, components, the layer-boundary lint rules, and a check that every request the frontend makes exists in the backend's OpenAPI snapshot. |
| `npm run test:e2e` | Playwright against the real stack (Docker, FastAPI, Next.js): every page renders, plus the review, topic, note, tag, image, priority, item and ingest flows. Uses the installed Microsoft Edge; set `PW_CHANNEL` to use another browser. |
| `npm run lint`, `npx tsc --noEmit`, `npm run build` | Lint (including the layer boundaries), types and the production build. |

(Changelog: added the frontend test suites (`npm test`, `npm run test:e2e`) and the contract and architecture checks. The old `npm run verify:ingestion` script is gone.)

Limitations: this is a local, single-user application with no authentication. No business impact or professional pattern is fabricated when absent from stored evidence.
