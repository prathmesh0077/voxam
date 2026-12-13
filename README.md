# Voxam

Voxam runs engineering vivas in a React and FastAPI application. Teachers create classes, publish evaluations and release final marks. Students join classes, submit projects and take a text or spoken viva. PostgreSQL and private local files hold the attempt history.

## Run with Podman

From the repository root, copy the sample environment file. Set a PostgreSQL password, the first administrator’s email and a unique administrator password of at least 12 characters and at most 72 UTF-8 bytes. The app reads the administrator settings only when the account table is empty.

```sh
cp .env.example .env
podman compose build
podman compose up -d
podman compose ps
```

The `podman compose` command uses an installed Compose provider. Plain Podman is also supported.

```sh
./scripts/podman-local.sh build
./scripts/podman-local.sh up
podman logs -f voxam-local-app
```

Open [Voxam on localhost](http://127.0.0.1:8080). The container keeps uploads and recordings in a persistent volume separate from the PostgreSQL volume. Local HTTP uses a loopback port and Secure cookies should be enabled when deploying over HTTPS.

## Run directly on Linux

Install Python 3.13, Node 22, PostgreSQL server tools, Bubblewrap, util-linux, Poppler and Tesseract with an English model. Bubblewrap requires user and network namespaces.

```sh
./scripts/build-local.sh
cp .env.example .env
# Fill in the administrator and database settings.
./scripts/run-local.sh
```

The build installs the locked backend dependencies into `.venv` and compiles React. You can also install the backend explicitly.

```sh
python3.13 -m venv .venv
.venv/bin/python -m pip install -r backend/requirements.lock
.venv/bin/python -m pip install --no-deps ./backend
```

To use Vite’s development server, run `npm --prefix frontend ci` and `npm --prefix frontend run dev` in a second terminal. Vite proxies `/api` to the backend on port 8080.

Without `VOXAM_DB_URL`, the launcher starts a private PostgreSQL instance under `.voxam/postgres` and asks for its password if one is unset. Use the same password on subsequent runs. Set `VOXAM_PG_BIN` if the PostgreSQL binaries are outside the usual path. For an existing database, set `VOXAM_DB_URL`, `VOXAM_DB_USER` and `VOXAM_DB_PASSWORD`. Both PostgreSQL URLs and the existing JDBC PostgreSQL URLs with `currentSchema` are supported. `VOXAM_DATA_DIR` selects the files directory. Its native default is `.voxam`.

## Migrate an existing installation

Stop the old application and take a matching PostgreSQL backup and application-files backup. Rehearse using copies with the original PostgreSQL schema selection and files directory. FastAPI verifies Flyway’s history, stamps the equivalent Alembic revision and applies pending migration SQL. For a database at V11, Alembic adds its version record while preserving the application tables and Flyway history. Existing accounts and password hashes carry over. Active users sign in again after restart. Keep the backups and avoid concurrent Spring Boot and FastAPI writers.

## Rehearse the application

Log in as admin to approve the teacher and student email addresses. Give each user their single-use code in person. They choose a password via **Activate account or reset password**. The teacher creates the class and gives the student the join code. Teachers can upload a PDF or PPTX under **Materials** and use it when scheduling an evaluation. Students add a ZIP or public GitHub repository in **My project**, then choose an uploaded project when they select **Start viva** for a project-based evaluation. The evaluation moves to **History** once every enrolled student has a final mark. Teachers can read the selected project’s extracted text under **Finalize marks**. To close an evaluation early, choose **Stop evaluation** in its three-dot menu. For a shorter rehearsal, choose a one-minute initial window.

## Deploy on Railway

Use one app service built from the repository root. Add a PostgreSQL service named `Postgres` in the same environment and attach a persistent application volume at `/data`. Set the database connection variables using Railway references.

```dotenv
VOXAM_DB_URL=postgresql://${{Postgres.PGHOST}}:${{Postgres.PGPORT}}/${{Postgres.PGDATABASE}}
VOXAM_DB_USER=${{Postgres.PGUSER}}
VOXAM_DB_PASSWORD=${{Postgres.PGPASSWORD}}
```

Set administrator and provider variables as needed, then deploy using the linked repository or run `railway up` from the repository root. Open the service’s HTTPS URL and verify login and extraction with a small upload. The container enables Secure cookies and uses Railway’s `PORT` when `VOXAM_PORT` is unset. The homepage health check covers startup and static delivery. Bubblewrap requires the deployment environment to support the same namespaces as the local image.

## Live AI and speech

Set `GROQ_API_KEY` and `SARVAM_API_KEY` in the Git-ignored `.env` file or the launching shell and omit `VOXAM_FAKE_PROVIDERS`. The launcher defaults to `openai/gpt-oss-20b` when a Groq key is present. To use another Groq chat model, set `GROQ_MODEL` to one with JSON-object response support and enough input context for the configured prompt budget. Sarvam models default to `saaras:v4` and `bulbul:v3`. Override them with `SARVAM_STT_MODEL` and `SARVAM_TTS_MODEL` as needed. Use synthetic material until the college approves provider processing and retention.

Use a browser with fullscreen, microphone permission and Web Audio worklets. The text rehearsal works with deterministic local providers and no internet. The fake speech adapter returns a sample transcription and the fake examiner renders its question as text. GitHub imports and real-provider exams need connectivity. Other runtime operations use local storage and assets.

The extractor supports common engineering project files with static declaration and documentation analysis. Scanned PDFs use local OCR. On Fedora, the installed Tesseract library and English model also work without the Tesseract CLI. If a PowerPoint has image-only slides, export it as PDF to run OCR. Audio is cleaned up 30 days after the attempt’s latest closure or mark update. The data directory defaults to `.voxam`. Protect it and the matching database backup together.

## Verification

```sh
npm --prefix frontend test
.venv/bin/python -m pip install 'pytest==9.0.1'
.venv/bin/python -m pytest backend/tests
```

To include database cases, set `VOXAM_TEST_DB_URL`, `VOXAM_TEST_DB_USER` and `VOXAM_TEST_DB_PASSWORD` for a **disposable** PostgreSQL database. The tests create a uniquely named schema and leave it available for inspection. Start with a URL that omits `currentSchema`. The role workflow test requires functioning Bubblewrap.

Run the same suite in Podman using `podman build --target tests -t localhost/voxam:tests .` and `podman run --rm` on the test database’s network. Pass the three `VOXAM_TEST_DB_*` variables to the test container with `-e`.

See the [system architecture](docs/architecture.md) and [architecture decisions](docs/adr/0001-local-pilot.md).
