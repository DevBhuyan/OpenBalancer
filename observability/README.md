# OpenBalancer monitoring

The optional stack accepts OpenTelemetry over HTTP. Prometheus scrapes the
Collector every 15 seconds and Tempo stores sampled traces. Grafana queries
both on the private Compose network. No external account is required.

## Run alongside the gateway

Use a recent Docker Compose v2 with `include` support. From the repository
root, set a strong initial password using a secret manager or a hidden Bash
prompt. Keep the password for future logins. The examples assume Bash.

```bash
read -rsp 'Initial Grafana admin password: ' OB_GRAFANA_PASSWORD && echo
export OB_GRAFANA_PASSWORD
docker compose -f compose.yaml -f compose.observability.yaml up -d --build --wait
```

Open [Grafana](http://127.0.0.1:3000) as `admin`. Select **OpenBalancer ·
Inference routing** if the overview is not already open. The normal
[gateway](http://127.0.0.1:8000/dashboard) keeps its existing named volume.
Grafana initializes its password only on first startup. Use Grafana to rotate
it later. The password variable is required for Compose operations even if
the Grafana database is already initialized.

For a quick check without contacting a provider, send this unauthenticated
request. Expect HTTP 401 and an `X-Trace-ID` header.

```bash
curl -i http://127.0.0.1:8000/v1/chat/completions \
  -H 'Content-Type: application/json' -d '{"messages":[]}'
```

- Allow about 75 seconds for the first metric export and scrape. **Collector
  scrape** reports collector reachability. **Requests observed** includes
  failed authentication. Other panels populate as the corresponding events occur.
- Five-minute rates and percentiles need more than one sample and traffic
  between samples. Totals reflect reporting processes, reset on restart and
  expire from the Collector after five minutes without new exports.
- To inspect a request, go to **Explore → Tempo** and search by trace ID.
  The dashboard also lists recent sampled requests for service `openbalancer`.
  Export `OTEL_TRACES_SAMPLER_ARG=1` before startup for deterministic local
  debugging. The default is 0.1. Metrics are independent of trace sampling.
- Calls with real provider credentials can incur charges. The end-to-end
  test below uses simulated responses.

To turn off monitoring and resume the standard gateway, preserve the volumes.

```bash
docker compose -f compose.yaml -f compose.observability.yaml down
docker compose up -d --wait
```

## Run only the monitoring services on a VM

Copy the `observability/` directory to the VM. From its parent directory,
set `OB_GRAFANA_PASSWORD` as above and run the following. This deployment
does not build or run the gateway. It uses a separate Compose project.

```bash
docker compose -f observability/compose.yaml up -d --wait
```

Keep VM firewall and cloud ingress closed for the monitoring ports. The
Collector has no client authentication. Only Grafana and the OTLP receiver
publish ports, both on loopback. Prometheus and Tempo have no host ports.
The defaults are 3000 and 4318. Change them with `OB_GRAFANA_PORT` and
`OB_OTLP_PORT` if required.

For a native gateway on your PC, run this SSH tunnel on the PC, replacing
the SSH destination with your VM login. Keep the tunnel running.

```bash
ssh -N -o ExitOnForwardFailure=yes \
  -L 127.0.0.1:3000:127.0.0.1:3000 \
  -L 127.0.0.1:4318:127.0.0.1:4318 user@vm-host
```

In a second terminal on the PC, start OpenBalancer from the source checkout.

```bash
OTEL_EXPORTER_OTLP_ENDPOINT=http://127.0.0.1:4318 python -m openbalancer
```

For a hosted gateway or another container, loopback refers to its own
network namespace. Provide a receiver URL reachable from that environment
over a private network or an authenticated HTTPS proxy. Route both
`/v1/metrics` and `/v1/traces` to the Collector. Use the gateway's
`OTEL_EXPORTER_OTLP_HEADERS` for proxy authentication if required.
Never expose the unauthenticated OTLP receiver directly to the internet.

## Storage and sizing

Prometheus retains up to seven days of data or 2 GB of blocks, whichever
limit is reached first. Allow additional disk for its write-ahead log and
active data. Tempo uses local disk with 24-hour block retention. Its disk
usage depends on trace volume and sampling. Monitor disk usage and adjust
retention before scaling traffic. The Collector has a 256 MiB container
memory limit. Check actual service use with `docker stats`.

The three named volumes hold Grafana settings, metrics and traces. Preserve
them on replacement. The stack is designed for a single host and has no
replication. Earlier OpenBalancer 0.2.1 images work with a single gateway.
Use the updated source build for distinct worker IDs when reporting to a
shared Collector from several gateways.

## Optional Langfuse integration

Only enable this if you want a second copy of sampled traces sent to
Langfuse. The standalone deployment supports a trace-only mirror. Metrics
continue to go to Prometheus. The default deployment sends nothing to
Langfuse.

Set `LANGFUSE_OTLP_ENDPOINT` to your project's [OTLP base URL](https://langfuse.com/docs/opentelemetry/get-started)
ending in `/api/public/otel`. Set `LANGFUSE_AUTH` to the single-line Base64
encoding of `public-key:secret-key` without the `Basic ` prefix. Treat the
encoded value as a secret. Use HTTPS for remote endpoints.

```bash
docker compose -f observability/compose.yaml \
  -f observability/compose.langfuse.yaml up -d --wait
```

Omit the second file and run `up -d` again to stop mirroring. The Collector
continues to send traces to Tempo in both modes.

## Test the integration

```bash
python3 tests/observability_smoke.py
```

The smoke test builds the current gateway, provisions an isolated project on
random loopback ports, and simulates rate limiting, failover and a stream.
It checks Prometheus metrics, looks up trace IDs in Tempo and executes the
dashboard queries through Grafana. It removes its temporary volumes on exit.
