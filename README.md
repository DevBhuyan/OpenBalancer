# <img width="32" height="32" alt="favicon-32x32" src="https://github.com/user-attachments/assets/513a637b-3d02-4949-ba35-00e7c62196c4" /> OpenBalancer

> **Aggregate multiple AI providers into a single OpenAI-compatible endpoint.**

OpenBalancer is an **open-source AI inference orchestration platform** that unifies cloud and self-hosted LLM providers behind a single API. It provides intelligent routing, automatic failover, provider health monitoring, multi-user credential management, and an OpenAI-compatible interface while allowing users to securely bring their own provider API keys.

**🌐 [Live Demo](https://openbalancer.onrender.com/dashboard)**
**🐳 [Run locally with Docker](#run-locally-with-docker)**
**📄 [Whitepaper](https://www.overleaf.com/read/kfwpbhjjyjrc#1c8936)**

---

# Dashboard

![OpenBalancer console with the gateway endpoint, provider list and API key controls](docs/console/overview.png)

Open `/dashboard` to sign in or create an account. Add a provider in **Providers**
to generate an OpenBalancer key. **Configured** means the required credentials
are saved. Use **Test connection** to make a short inference request with a saved
key. Connection tests and playground requests may incur provider charges.

Use **Models** to search providers and open a model in **Playground**. Fallback
model names are unverified. Select an automatic model profile to experiment with
routing policies. A specific provider or qualified model pins the request.
Streaming is available when the selected adapter supports it.

Use **API keys** to reveal, copy or regenerate your key. **Settings** contains
the theme switch and a link to the classic interface at `/dashboard?legacy=1`.
The classic login is available at `/login?legacy=1`.

---

# Why OpenBalancer?

<img width="1536" height="1024" alt="ChatGPT Image Jun 28, 2026, 02_29_50 AM" src="https://github.com/user-attachments/assets/4747daa7-3273-4843-b988-a56c6598bd26" />


Modern AI applications rarely rely on a single provider.

Developers often juggle:

* Groq
* OpenRouter
* Gemini
* Hugging Face
* Cerebras
* TogetherAI
* Ollama
* vLLM

Each provider has different:

* Rate limits
* Pricing
* Latency
* Available models
* Reliability

OpenBalancer abstracts these differences away, allowing applications to interact with a single OpenAI-compatible endpoint while intelligently routing requests across multiple providers.

_Why shouldn't I just use Groq directly?_
<img width="768" height="432" alt="Successful requests under concurrent load" src="https://github.com/user-attachments/assets/24147867-1b7a-4111-8474-293dde26565f" />
| Configuration    | Successful |  Failed | Success Rate |
| ---------------- | ---------: | ------: | -----------: |
| Groq             |        140 |     360 |        28.0% |
| OpenRouter       |        254 |     246 |        50.8% |
| **OpenBalancer** |    **291** | **209** |    **58.2%** |


<img width="768" height="432" alt="Provider utilization" src="https://github.com/user-attachments/assets/e492367a-293b-4b67-bd2f-420ec864b865" />

| Provider     | Requests |
| ------------ | -------: |
| OpenRouter   |      139 |
| Groq         |      110 |
| Hugging Face |       30 |
| Cerebras     |       12 |


## What differentiates OpenBalancer from other providers?
| Feature                        | Direct Provider | OpenBalancer |
| ------------------------------ | :-------------: | :----------: |
| OpenAI-compatible API          |        ✅        |       ✅      |
| Automatic failover             |        ❌        |       ✅      |
| Multi-provider routing         |        ❌        |       ✅      |
| Provider health monitoring     |        ❌        |       ✅      |
| Routing policies               |        ❌        |       ✅      |
| Multi-user support             |        ❌        |       ✅      |
| Provider credential management |        ❌        |       ✅      |
| Dashboard                      |        ❌        |       ✅      |
| Vendor lock-in                 |       High      |     None     |

---

# Architecture

> <img width="1536" height="1024" alt="image" src="https://github.com/user-attachments/assets/09edd26d-d48e-4462-985c-cdad541ea975" />
> Architecture Diagram

```
Incoming Request
        │
        ▼
Authenticate User
        │
        ▼
Load User Provider Keys
        │
        ▼
Discover Healthy Providers
        │
        ▼
Apply Routing Policy
        │
        ▼
Try Selected Provider
        │
        │ Success?
   ┌────┴─────┐
   │          │
 Yes         No
   │          │
   ▼          ▼
 Return   Cooldown Provider
 Response       │
                ▼
        Select Next Provider
                │
                ▼
         Retry Request
```
> Routing lifecycle

---

# Key Features

## OpenAI Compatible

Drop-in replacement for OpenAI APIs.

Simply change your base URL.

Compatible with:

* OpenAI SDK
* LiteLLM
* LangChain
* Direct HTTP clients

---

## Multi-User Platform

Each user receives:

* Secure authentication
* Isolated provider credentials
* Personal OpenBalancer API key
* Independent routing decisions

Users never share provider credentials.

---

## Intelligent Routing

Built-in routing policies:

* `balanced`
* `fastest`
* `stable`
* `fallback`
* `cheapest`

Routing decisions consider:

* Provider health
* Latency
* Quotas
* Failures
* Cost
* Cooldown state

---

## Automatic Failover

If a provider becomes unavailable or reaches quota limits, OpenBalancer automatically retries using alternative providers whenever possible.

---

## Supported Providers

### Cloud

* Groq
* OpenRouter
* Gemini
* Cerebras
* Hugging Face
* NVIDIA NIM
* Mistral AI
* SiliconFlow
* Anthropic Claude
* Cohere
* Cloudflare Workers AI
* TogetherAI *(planned)*
* Fireworks *(planned)*
* DeepInfra *(planned)*

### Self Hosted

* Ollama *(planned)*
* vLLM *(planned)*
* Text Generation Inference *(planned)*
* llama.cpp *(planned)*

---

# Dashboard Preview

These screenshots use a local test account and simulated inference.

| Sign in | Providers |
| --- | --- |
| ![Sign in](docs/console/login.png) | ![Manage providers](docs/console/providers.png) |
| **Playground** | **Quickstart** |
| ![Test prompts](docs/console/playground.png) | ![Copy a cURL example](docs/console/quickstart.png) |

Cloudflare Workers AI requires both an API token and a 32-character account ID.
Quickstart includes cURL, Python, JavaScript and LiteLLM examples that read
`OPENBALANCER_API_KEY` from the client environment.

## Working on the console

FastAPI serves the included production assets from `openbalancer/static/console/`.
The Python server runs independently of Node. To change the UI, use Node 22.12+
and npm in the frontend directory.

```bash
cd frontend
npm ci
npm run build
```

For local development, run `npm run dev` alongside FastAPI. It rebuilds the
assets on changes. Reload `/dashboard` in the browser to see the result.
Include the generated console directory with frontend changes. If the built
index is missing, FastAPI serves the classic templates. When using a reverse
proxy, forward the public host and scheme so the console's key access request
passes the same-origin check.

---

# Quick Start

Clone the repository

```bash
git clone https://github.com/DevBhuyan/OpenBalancer.git

cd OpenBalancer
```

## Run locally with Docker

From the cloned repository, use Docker with Compose v2. The image includes
the compiled dashboard. You only need Docker on the host.

```bash
docker compose up -d --wait
```

Open [the local dashboard](http://127.0.0.1:8000/dashboard), register an
account and add a provider key under **Providers**. Reveal your personal
OpenBalancer key under **API keys**. Use `http://127.0.0.1:8000/v1` as the
base URL for your OpenAI-compatible client.

The first run builds from source. Compose publishes the service on localhost
only. If port 8000 is busy, set `OPENBALANCER_PORT=8080` in your shell or
the repository's `.env` and use port 8080 on the host. The container still
listens on port 8000.

| Task | Command |
| --- | --- |
| Check startup and published port | `docker compose ps` |
| Read recent logs | `docker compose logs --tail=50 openbalancer` |
| Stop and keep accounts and keys | `docker compose down` |
| Rebuild after updating the checkout | `docker compose up -d --build --wait` |
| Run the isolated Docker smoke test with Python 3 | `python3 tests/docker_smoke.py` |

A healthy container can return `"status": "degraded"` from `/health` when
no server-wide provider is available. This endpoint checks server-wide
providers. Use **Test connection** in the dashboard to check a personal key.

**Keep the state volume private.** Compose stores the container's `.env`,
SQLite database, encryption key and signing key together in the named
`state` volume mounted at `/state`. It starts separately from any native
installation. Compose does not mount your local database or forward your
host's provider keys. Stop the service before backing up the whole volume.
**`docker compose down -v` deletes the volume and its credentials.**

### Run a published image without cloning

For Linux AMD64, pull a release from GitHub Container Registry. If the
package is private, sign in to GHCR first or use the source build above.

```bash
docker pull ghcr.io/devbhuyan/openbalancer:0.2.1
docker run -d --name openbalancer --restart unless-stopped \
  -p 127.0.0.1:8000:8000 -v openbalancer-data:/state \
  --read-only --tmpfs /tmp:rw,noexec,nosuid,nodev,size=64m,mode=1777 \
  --cap-drop ALL --security-opt no-new-privileges:true \
  ghcr.io/devbhuyan/openbalancer:0.2.1
```

Open [the dashboard](http://127.0.0.1:8000/dashboard). This command uses a
separate named volume. Reuse `openbalancer-data` when replacing the container.

### Publishing releases

Pushing a stable tag such as `v0.2.1` triggers the
[image workflow](.github/workflows/docker-publish.yml). It builds a Linux
AMD64 image, runs the dashboard and persistence tests on that image, then
publishes it to GHCR as `0.2.1`, `sha-<short commit>` and `latest`.
Prerelease tags skip `latest`. Manual branch runs publish only the SHA tag.
The first publication may require a package administrator to enable public
visibility for anonymous pulls.

To mirror the same image to Docker Hub, create the `openbalancer` repository
under your account and configure the GitHub Actions secrets
`DOCKERHUB_USERNAME` and `DOCKERHUB_TOKEN` with a write-enabled token.
Leave both unset for GHCR alone.

## Run locally with Python

Install dependencies

```bash
python -m pip install -e ".[dev]"
```

Run the server

```bash
python -m openbalancer
```

---

## Local security and upgrades

The default server listens on `127.0.0.1:8000`. Set `OPENBALANCER_HOST` and
`OPENBALANCER_PORT` in the shell to change the listener. Set
`OPENBALANCER_RELOAD=1` for development. Use HTTPS for remote access.
The dashboard uses same-origin forms. For a separate trusted browser API
client, set `CORS_ORIGINS='["https://client.example.org"]'`. Non-browser SDK
clients need no CORS configuration.

**Back up your state before upgrading.** Stop all workers and protect the
working directory's `.env` and `.data/` together. Include any custom database
and its key in the backup. Upgrading from the shared signing secret requires
a new login. Existing accounts and API keys remain valid.

- The bootstrap API key is saved in `.env` and omitted from startup logs.
  Keep this file private. The dashboard still reveals your personal key.
- The session signing key is generated in `.data/session.key`. For shared
  deployments, supply the same random `OPENBALANCER_JWT_SECRET` on each
  worker (at least 32 characters). Rotating it invalidates sessions.
- New SQLite databases encrypt provider credentials and retrievable API
  keys with a generated Fernet key beside the database, normally
  `.data/openbalancer.db.key`. Losing the key makes those credentials
  unrecoverable. Anyone with both files can decrypt them. For separate key
  storage, supply `OPENBALANCER_CREDENTIAL_KEY` before first startup.
- For containers, use one private writable working directory for `.env`
  and `.data/`, persist it across replacements and run as a non-root user.
  Set `OPENBALANCER_HOST=0.0.0.0` inside the container and publish only
  `127.0.0.1:8000:8000` on the host. Do not include runtime state in images.

### Encrypt an existing database or enable PostgreSQL encryption

Existing plaintext databases and PostgreSQL installations keep their current
storage format until you supply a key. Stop all workers and back up first.
Generate a key once in a private terminal and save it in a secret manager.

```bash
python -c 'from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())'
```

Set `OPENBALANCER_CREDENTIAL_KEY` to that value for the server and any
provider sync commands. Start a single updated worker to migrate the
credential columns, then start other updated workers with the same key.
Use the original key on every restart. Never run an older version against
the migrated database. To roll back, restore the pre-upgrade backup.
Protect old backups and database journals because they can retain plaintext.

## Configure Provider Keys

OpenBalancer supports environment variables:

```text
GROQ_API_KEY
OPENROUTER_API_KEY
CEREBRAS_API_KEY
GEMINI_API_KEY
HF_API_KEY
NVIDIA_API_KEY
MISTRAL_API_KEY
SILICONFLOW_API_KEY
ANTHROPIC_API_KEY
COHERE_API_KEY
CLOUDFLARE_API_TOKEN
CLOUDFLARE_ACCOUNT_ID
```

Dashboard users can save credentials separately. Server settings also read local
examples in `quickstart_curls_and_api_keys/` when keys are missing. Keep this
directory private. A configured key makes the provider eligible for routing.

The six new providers use OpenAI-compatible chat endpoints. Their default cost
rank is 3 to preserve existing priorities. This rank is a routing preference,
not a price estimate. Override model profiles and rank with variables such as
`NVIDIA_MODEL`, `NVIDIA_SMALL_MODEL`, `NVIDIA_LARGE_MODEL` and `NVIDIA_COST_RANK`.
If you set `PROVIDER_ORDER`, include the new IDs to enable automatic routing.
Fallback model names do not guarantee account access.

To add selected credentials to an existing bootstrap key, set
`OPENBALANCER_API_KEY` and the database URL for the intended installation.
The following example copies all six providers from server settings into
that key's database record. Omit any providers you do not want to add.

```bash
python -m openbalancer.auth.sync_providers nvidia mistral siliconflow anthropic cohere cloudflare
```

The operation aborts if any selected provider already has credentials or
required values are missing. Restart the server to clear cached credentials.
An empty credential mapping uses server defaults. Once populated, the mapping
limits the key to its stored providers. Include any existing providers you
want to keep when populating an empty mapping.

---

## Monitoring with Grafana, Prometheus and Tempo

To run the optional monitoring stack from the repository root in Bash:

```bash
read -rsp 'Initial Grafana admin password: ' OB_GRAFANA_PASSWORD && echo
export OB_GRAFANA_PASSWORD
docker compose -f compose.yaml -f compose.observability.yaml up -d --build --wait
```

Sign in to [Grafana](http://127.0.0.1:3000) as `admin` to see routing
decisions, provider errors, latency, token usage and sampled traces.
The standard `docker compose up -d` still starts only the gateway.

See the [monitoring guide](https://github.com/DevBhuyan/OpenBalancer/blob/main/observability/README.md)
for a standalone VM deployment, SSH access, retention, troubleshooting
and optional Langfuse forwarding.

## OpenTelemetry

Inference telemetry is opt-in. With no export endpoint, OpenBalancer starts
no telemetry workers and sends no telemetry. For a native installation with
an existing OTLP/HTTP receiver on the same machine, run the following in
your shell. These settings come from process environment variables.

```bash
export OTEL_EXPORTER_OTLP_ENDPOINT=http://127.0.0.1:4318
export OTEL_TRACES_SAMPLER_ARG=0.1
python -m openbalancer
```

For Docker, use the optional overlay with a receiver reachable **from the
container**. Replace the example URL with your receiver's base URL.
The overlay does not install a collector. Compose keeps the normal state
volume and localhost port mapping.

```bash
export OTEL_EXPORTER_OTLP_ENDPOINT=https://collector.example.org
docker compose -f compose.yaml -f compose.otel.yaml up -d --build --wait
```

| Environment variable | Behavior |
| --- | --- |
| `OTEL_EXPORTER_OTLP_ENDPOINT` | Base URL. The HTTP/protobuf exporters append `/v1/traces` and `/v1/metrics`. Use HTTPS for remote receivers. |
| `OTEL_SERVICE_NAME` | Defaults to `openbalancer`. |
| `OTEL_TRACES_SAMPLER_ARG` | Trace ID sampling ratio from 0 to 1, default 0.1. Use 1 for local debugging. Metrics cover all requests. |
| `OTEL_EXPORTER_OTLP_HEADERS` | Optional OTLP authentication headers. Supply through your secret manager. |
| `OTEL_SDK_DISABLED=true` | Disable instrumentation and export, even with an endpoint configured. |

Restart after changing settings. To check the integration, send an authenticated
`POST /v1/chat/completions` request. Look for `X-Request-ID` and `X-Trace-ID`
in the response. A trace ID is returned even when sampling skips the trace.
An incoming W3C `traceparent` links the request to its caller. A sampled
request includes an authentication event, routing policy, skipped providers,
retry waits, failovers and a child span for each actual provider call.

| Metric | Meaning |
| --- | --- |
| `openbalancer.requests`, `openbalancer.requests.active` | Completed requests by outcome and current in-flight requests |
| `openbalancer.request.duration` | End-to-end seconds through the final response chunk |
| `openbalancer.provider.attempts`, `openbalancer.provider.skips` | Actual calls and candidates skipped by reason |
| `openbalancer.routing.transitions`, `openbalancer.routing.wait` | Same-provider retries, provider switches and seconds spent waiting to retry |
| `gen_ai.client.operation.duration` | Seconds per provider attempt, including stream delivery |
| `gen_ai.client.operation.time_to_first_chunk` | Seconds to the first provider stream chunk, which may contain metadata |
| `gen_ai.client.token.usage` | Input and output token histograms from non-streaming usage fields |

Metrics export every 60 seconds. Spans use a bounded background queue of
512 entries and batches of up to 128. Delivery is best effort. The router
continues serving if the receiver is unavailable. A failed stream can have
HTTP status 200, so check the request outcome as well as the status code.

OpenBalancer excludes prompts, completions, raw upstream errors, credentials,
user identifiers and arbitrary model strings from these signals. Only model
names matching configured provider profiles are included on spans. Request
and trace IDs are excluded from metric labels. No stream payload parsing is
performed. Keep the receiver private and control access to its stored data.

## Routing state

Each server worker keeps a rolling cache of 4,096 recently used provider
states. Requests from the same user share latency, failure counters, cooldowns
and OpenRouter limits for the same provider credentials and account. Changing
one provider key leaves the others alone. In-flight requests keep their state
even if it falls out of the cache. Idle entries may be evicted and restarts
clear history. Run a single worker if you need one shared concurrency limit.
These limits do not coordinate across replicas.

Streaming latency measures the full stream, including time spent delivering
chunks. Streams skip providers in cooldown. Failover is allowed before the
first chunk, after which a failed stream ends without mixing responses.

## Authentication cache and usage writes

Each worker caches validated credentials by API key hash. Hits do no database
I/O. Concurrent misses for the same hash share a lookup. Expiration is measured
from lookup completion, so frequent requests do not extend access indefinitely.
An expired or unknown key needs a successful database lookup to authenticate.

| Environment variable | Default | Purpose |
| --- | ---: | --- |
| `AUTH_CACHE_MAX_SIZE` | 10000 | Valid keys per worker |
| `AUTH_CACHE_TTL_SECONDS` | 300 | Maximum cached authorization age in seconds |
| `AUTH_NEGATIVE_CACHE_MAX_SIZE` | 1000 | Separate limit for unknown keys |
| `AUTH_NEGATIVE_CACHE_TTL_SECONDS` | 10 | Time to remember an invalid key |
| `DB_WRITE_BUFFER_CAPACITY` | 10000 | Distinct pending key timestamps per worker |
| `DB_WRITE_BATCH_SIZE` | 500 | Maximum keys per transaction |
| `DB_WRITE_FLUSH_INTERVAL_SECONDS` | 30 | Delay between background flushes |

Set either cache size or its TTL to zero to disable that cache. Credential
updates, rotations and disables commit immediately and invalidate the affected
keys in the worker handling the change. Other workers and external database
edits can leave cached permissions valid until expiry. For immediate revocation
across workers, disable positive caching or restart all workers after changes.

The FastAPI lifespan worker keeps the latest `last_used` timestamp per key,
retries failed batches on the next interval and flushes on graceful shutdown.
Keep ASGI lifespan enabled. Usage timestamps are best effort. An abrupt exit,
a full buffer or a failed final flush can lose updates. Do not use this field
as an audit log or a request counter.

## Send a Request

```bash
curl http://localhost:8000/v1/chat/completions \
-H "Content-Type: application/json" \
-d '{
  "model":"auto",
  "messages":[
    {
      "role":"user",
      "content":"Hello!"
    }
  ]
}'
```

---

# Routing Policies

Automatic model selection:

* `auto`
* `auto:small`
* `auto:large`

Available routing modes:

| Policy   | Description               |
| -------- | ------------------------- |
| fallback | Provider priority order   |
| fastest  | Lowest observed latency   |
| stable   | Lowest failure rate       |
| balanced | Latency + failures + cost |
| cheapest | Lowest configured cost    |

---

# Benchmarks

> <img width="768" height="432" alt="Successful requests under concurrent load" src="https://github.com/user-attachments/assets/7dd934c5-0097-4d62-8f35-8e509a26a313" />

> Benchmark Graph

Example benchmark scenarios:

* Capacity aggregation
* Provider failover
* Routing policy comparison
* Concurrent load testing
* Multi-user isolation

Run the benchmark suite:

```bash
python clients/load_test.py
```

---

# API

### Chat Completions

```
POST /v1/chat/completions
```

### Models

```
GET /v1/models
```

### Health

```
GET /health
```

---

# Technology Stack

### Backend

* Python
* FastAPI
* AsyncIO

### Frontend

* React and TypeScript
* Vite and Tailwind CSS
* Radix UI and Lucide
* Jinja2 for the classic dashboard

### Storage

* SQLite
* PostgreSQL *(planned)*

### Deployment

* Uvicorn
* Docker *(planned)*
* Kubernetes *(planned)*

---

# Roadmap

* [x] OpenAI-compatible API
* [x] Intelligent routing
* [x] Automatic failover
* [x] Multi-user authentication
* [x] Provider credential management
* [x] Web dashboard
* [x] Hosted deployment
* [ ] PostgreSQL migration
* [ ] Usage analytics
* [ ] Dynamic provider scoring
* [ ] Team workspaces
* [ ] Cost optimization
* [ ] Ollama / vLLM integration
* [x] Prometheus metrics
* [ ] Kubernetes deployment

---

# Contributing

Contributions, feature requests, and bug reports are welcome.

Feel free to open an issue or submit a pull request.

---

# License

Apache 2.0 License.
