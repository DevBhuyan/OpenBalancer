"""End-to-end checks using a fresh Compose project, local storage and no live LLMs."""

import base64
import inspect
import json
import os
from pathlib import Path
import secrets
import subprocess
import time
from urllib.error import URLError
from urllib.parse import urlencode
from urllib.request import ProxyHandler, Request, build_opener


def generate_traffic():
    """Run inside a separate Python process in the disposable gateway container."""
    from fastapi.testclient import TestClient
    from openbalancer import app as api
    from openbalancer.models import ProviderResult
    from openbalancer.providers import ProviderError
    from openbalancer.router import LLMRouter
    from openbalancer.settings import Settings

    async def limited(request):
        raise ProviderError("groq", "synthetic error", 429)

    async def success(request):
        return ProviderResult(provider="openrouter", latency_ms=20, payload={
            "usage": {"prompt_tokens": 123, "completion_tokens": 34},
        })

    async def stream(request):
        yield b"data: [DONE]\n\n"

    router = LLMRouter(Settings(provider_order=["groq", "openrouter"],
                                groq_api_key="mock", openrouter_api_key="mock"))
    router.providers["groq"].chat = limited
    router.providers["openrouter"].chat = success
    router.providers["openrouter"].stream_chat = stream
    api.bootstrap_api_key = lambda db: None
    api.app.dependency_overrides[api.verify_api_key] = lambda: {}
    api.router_for_auth = lambda info: router
    with TestClient(api.app) as client:
        for streaming in (False, True):
            response = client.post("/v1/chat/completions", json={"messages": [], "stream": streaming})
            assert response.status_code == 200
            print(response.headers["x-trace-id"])


def wait_until(check):
    deadline = time.monotonic() + 100
    while True:
        try:
            if check():
                return
        except (URLError, ConnectionError, TimeoutError):
            if time.monotonic() >= deadline:
                raise
        if time.monotonic() >= deadline:
            raise AssertionError(f"Timed out waiting for {check.__name__}")
        time.sleep(2)


def main():
    project = "ob-monitor-test-" + secrets.token_hex(6)
    password = secrets.token_hex(20)
    env = dict(os.environ, OB_GRAFANA_PASSWORD=password, OTEL_TRACES_SAMPLER_ARG="1",
               OB_GRAFANA_PORT="0", OB_OTLP_PORT="0", OPENBALANCER_PORT="0")

    def compose(*args, capture=False, stdin=None):
        result = subprocess.run(
            ["docker", "compose", "--env-file", os.devnull, "-p", project,
             "-f", "compose.yaml", "-f", "compose.observability.yaml", *args],
            cwd=Path(__file__).resolve().parents[1], env=env, check=True, text=True,
            input=stdin, stdout=subprocess.PIPE if capture else None,
        )
        if capture:
            return result.stdout.strip()

    client = build_opener(ProxyHandler({}))
    auth = base64.b64encode(f"admin:{password}".encode()).decode()

    def get(path):
        request = Request(f"http://{grafana}/api/{path}", headers={"Authorization": f"Basic {auth}"})
        with client.open(request, timeout=5) as response:
            return json.load(response)

    def query(expr):
        return get("datasources/proxy/uid/ob-prometheus/api/v1/query?" +
                   urlencode({"query": expr}))["data"]["result"]

    def ready():
        return query('min(up{job="openbalancer"}) == 1') and get("dashboards/uid/openbalancer")

    def has_data():
        return query('sum(openbalancer_requests_total{exported_instance!=""}) == 2')

    try:
        compose("up", "-d", "--build", "--wait", "--wait-timeout", "120")
        grafana = compose("port", "grafana", "3000", capture=True)
        assert grafana.startswith("127.0.0.1:")
        assert compose("port", "collector", "4318", capture=True).startswith("127.0.0.1:")
        wait_until(ready)
        ids = compose("exec", "-T", "-e", "DATABASE_URL=sqlite:///:memory:", "openbalancer",
                      "python", "-", capture=True,
                      stdin=inspect.getsource(generate_traffic) + "\ngenerate_traffic()").splitlines()
        assert len(ids) == 2
        wait_until(has_data)
        assert query('sum(openbalancer_routing_transitions_total{transition="failover"}) == 1')
        assert query("sum(gen_ai_client_token_usage_sum) == 157")
        assert query("sum(gen_ai_client_operation_time_to_first_chunk_seconds_count) == 1")
        for trace_id in ids:
            path = "datasources/proxy/uid/ob-tempo/api/traces/" + trace_id
            wait_until(lambda: "chat openrouter" in json.dumps(get(path)))
        for panel in get("dashboards/uid/openbalancer")["dashboard"]["panels"]:
            target = panel["targets"][0]
            if "expr" in target:
                query(target["expr"])
            else:
                search = "datasources/proxy/uid/ob-tempo/api/search?" + urlencode({"q": target["query"]})
                wait_until(lambda: get(search).get("traces"))
        print("Verified Grafana dashboard, Prometheus metrics and Tempo traces.")
    finally:
        compose("down", "--volumes", "--rmi", "local")


if __name__ == "__main__":
    main()
