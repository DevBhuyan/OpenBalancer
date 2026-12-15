import asyncio
import os
from unittest.mock import AsyncMock

import pytest
from fastapi.testclient import TestClient
from opentelemetry.sdk.metrics import MeterProvider
from opentelemetry.sdk.metrics.export import InMemoryMetricReader
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from opentelemetry.sdk.trace.sampling import ALWAYS_OFF, ALWAYS_ON

from openbalancer import app as api, telemetry
from openbalancer.models import ProviderResult
from openbalancer.providers import ProviderError
from openbalancer.router import LLMRouter
from openbalancer.settings import Settings

URL = "/v1/chat/completions"
BODY = {"messages": [{"role": "user", "content": "private-prompt"}], "model": "private-model"}
HEADERS = {"Authorization": "Bearer private-key", "Cookie": "session=private-cookie",
           "traceparent": "00-1234567890abcdef1234567890abcdef-0123456789abcdef-01"}


@pytest.fixture
def inference(monkeypatch, request):
    spans, reader = InMemorySpanExporter(), InMemoryMetricReader()
    traces = TracerProvider(sampler=getattr(request, "param", ALWAYS_ON))
    traces.add_span_processor(SimpleSpanProcessor(spans))
    sdk = telemetry.Telemetry(traces, MeterProvider(metric_readers=[reader]))
    monkeypatch.setattr(api.app.state, "telemetry", sdk, raising=False)
    router = LLMRouter(Settings(provider_order=["groq", "openrouter"], groq_api_key="private-key",
                                openrouter_api_key="other", router_max_wait_seconds=0))
    monkeypatch.setattr(api, "router_for_auth", lambda auth: router)
    monkeypatch.setitem(api.app.dependency_overrides, api.verify_api_key, lambda: {})
    try:
        yield TestClient(api.app), router, spans, reader
    finally:
        sdk.shutdown()


def metrics(reader):
    return {m.name: m.data.data_points for resource in reader.get_metrics_data().resource_metrics
            for scope in resource.scope_metrics for m in scope.metrics}


def success():
    return ProviderResult(provider="openrouter", latency_ms=12, payload={
        "content": "private-output", "usage": {"prompt_tokens": 13, "completion_tokens": 7},
    })


def test_failover_trace_and_privacy(inference):
    client, router, exporter, reader = inference
    router.providers["groq"].chat = AsyncMock(side_effect=ProviderError("groq", "private-error", 429))
    router.providers["openrouter"].chat = AsyncMock(return_value=success())
    response = client.post(URL, json=BODY, headers=HEADERS)
    assert response.status_code == 200 and response.json()["content"] == "private-output"
    assert response.headers["x-trace-id"] == HEADERS["traceparent"].split("-")[1]
    first, second, root = exporter.get_finished_spans()
    assert root.parent.span_id == int("0123456789abcdef", 16)
    assert first.parent.span_id == second.parent.span_id == root.context.span_id
    assert root.attributes["openbalancer.request.id"] == response.headers["x-request-id"]
    assert first.attributes["error.type"] == "429" and first.status.is_ok is False
    assert second.attributes["gen_ai.usage.input_tokens"] == 13
    assert root.attributes["outcome"] == "success"
    assert root.attributes["openbalancer.attempts"] == 2
    assert [event.name for event in root.events] == ["failover"]
    data = metrics(reader)
    assert data["openbalancer.requests.active"][0].value == 0
    assert sum(p.value for p in data["openbalancer.provider.attempts"]) == 2
    assert sum(p.sum for p in data["gen_ai.client.token.usage"]) == 20
    assert "private-" not in "".join(s.to_json() for s in exporter.get_finished_spans())
    assert "private-" not in str(data)


@pytest.mark.parametrize("inference", [ALWAYS_OFF], indirect=True)
def test_metrics_survive_trace_sampling_and_skipped_candidates(inference):
    client, router, spans, reader = inference
    router._mark_failure("groq", ProviderError("groq", "private-error", 429), 60)
    router.providers["openrouter"].chat = AsyncMock(return_value=success())
    assert client.post(URL, json=BODY).status_code == 200
    assert not spans.get_finished_spans()
    data = metrics(reader)
    assert data["openbalancer.provider.skips"][0].attributes["reason"] == "cooldown"
    assert data["openbalancer.provider.attempts"][0].value == 1
    assert data["openbalancer.requests"][0].value == 1


@pytest.mark.parametrize("broken", [False, True])
def test_stream_records_first_chunk_once_and_late_failure(inference, broken):
    _, router, exporter, reader = inference

    async def stream(request):
        yield b"private-output"
        yield b"chunk2"
        if broken:
            raise ProviderError("groq", "private-error", 503)

    router.providers["groq"].stream_chat = stream
    client = TestClient(api.app, raise_server_exceptions=False)
    response = client.post(URL, json={**BODY, "stream": True})
    assert response.status_code == 200
    child, root = exporter.get_finished_spans()
    assert root.attributes["outcome"] == ("error" if broken else "success")
    assert child.status.is_ok == (not broken)
    assert "private-" not in child.to_json()
    data = metrics(reader)
    assert data["gen_ai.client.operation.time_to_first_chunk"][0].count == 1
    assert data["openbalancer.requests.active"][0].value == 0


def test_telemetry_fault_does_not_repeat_or_break_inference(inference, monkeypatch):
    client, router, _, reader = inference
    provider = router.providers["groq"]
    provider.chat = AsyncMock(return_value=success())

    def fail(*args, **kwargs):
        raise RuntimeError("telemetry unavailable")

    monkeypatch.setattr(api.app.state.telemetry.tracer, "start_span", fail)
    assert client.post(URL, json=BODY).status_code == 200
    provider.chat.assert_awaited_once()


def test_no_export_without_valid_configuration(monkeypatch):
    assert telemetry.configure() is None
    monkeypatch.setenv("OTEL_EXPORTER_OTLP_ENDPOINT", "invalid")
    assert telemetry.configure() is None
    monkeypatch.setenv("OTEL_EXPORTER_OTLP_ENDPOINT", "http://127.0.0.1:4318")
    monkeypatch.setenv("OTEL_SDK_DISABLED", "true")
    assert telemetry.configure() is None


def test_retry_wait_and_exhaustion(inference):
    client, router, exporter, reader = inference
    router.settings.router_max_wait_seconds = 1
    router.settings.router_retry_sleep_seconds = .001
    router.settings.provider_cooldown_seconds = .001
    router.providers["groq"].chat = AsyncMock(side_effect=[
        ProviderError("groq", "private-error", 429), ProviderError("groq", "private-error", 400)
    ])
    response = client.post(URL, json={**BODY, "provider": "groq"})
    assert response.status_code == 502
    root = exporter.get_finished_spans()[-1]
    assert root.attributes["outcome"] == "error"
    assert "retry" in [event.name for event in root.events]
    data = metrics(reader)
    assert data["openbalancer.routing.wait"][0].sum > 0
    assert data["openbalancer.routing.transitions"][0].attributes == {"transition": "retry"}


def test_lifespan_exports_otlp_protobuf_to_local_receiver(monkeypatch):
    from http.server import BaseHTTPRequestHandler, HTTPServer
    from threading import Thread

    from opentelemetry.proto.collector.metrics.v1.metrics_service_pb2 import ExportMetricsServiceRequest
    from opentelemetry.proto.collector.trace.v1.trace_service_pb2 import ExportTraceServiceRequest

    received = {}

    class Collector(BaseHTTPRequestHandler):
        def do_POST(self):
            received[self.path] = self.rfile.read(int(self.headers["Content-Length"]))
            self.send_response(200)
            self.send_header("Content-Type", "application/x-protobuf")
            self.end_headers()

    with HTTPServer(("127.0.0.1", 0), Collector) as server:
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        for key in list(os.environ):
            if key.startswith("OTEL_"):
                monkeypatch.delenv(key)
        monkeypatch.setenv("NO_PROXY", "127.0.0.1")
        monkeypatch.setenv("OTEL_EXPORTER_OTLP_ENDPOINT", f"http://127.0.0.1:{server.server_port}")
        monkeypatch.setenv("OTEL_TRACES_SAMPLER_ARG", "1")
        monkeypatch.setattr(api, "bootstrap_api_key", lambda db: None)
        try:
            with TestClient(api.app) as client:
                response = client.post(URL, json=BODY)
                assert response.status_code == 401
                assert len(response.headers["x-trace-id"]) == 32
                assert "x-trace-id" not in client.get("/health").headers
        finally:
            server.shutdown()
            thread.join()
    assert api.app.state.telemetry is None
    spans = ExportTraceServiceRequest.FromString(received["/v1/traces"])
    root = spans.resource_spans[0].scope_spans[0].spans[0]
    assert root.events[0].name == "authentication"
    assert root.trace_id.hex() == response.headers["x-trace-id"]
    data = ExportMetricsServiceRequest.FromString(received["/v1/metrics"])
    def instance(resource):
        return next(a.value.string_value for a in resource.attributes if a.key == "service.instance.id")

    worker = instance(data.resource_metrics[0].resource)
    assert worker and worker == instance(spans.resource_spans[0].resource)
    assert "openbalancer.requests" in str(data)
    assert "private-" not in str(data) + str(spans)


def test_concurrent_requests_keep_separate_contexts_and_balance_cancellation(inference):
    _, _, exporter, reader = inference

    async def handler(scope, receive, send):
        await asyncio.sleep(0)
        telemetry.skipped(scope["provider"], "cooldown")
        if scope["provider"] == "groq":
            raise asyncio.CancelledError
        await send({"type": "http.response.start", "status": 200, "headers": []})
        await send({"type": "http.response.body"})

    async def send(message):
        pass

    async def run():
        middleware = telemetry.InferenceMiddleware(handler)
        scope = dict(type="http", method="POST", path=URL, app=api.app, headers=[])
        results = await asyncio.gather(
            middleware(dict(scope, provider="groq"), None, send),
            middleware(dict(scope, provider="openrouter"), None, send),
            return_exceptions=True,
        )
        assert isinstance(results[0], asyncio.CancelledError)
        assert results[1] is None

    asyncio.run(run())
    spans = exporter.get_finished_spans()
    assert len({s.context.trace_id for s in spans}) == 2
    assert {s.events[0].attributes["gen_ai.provider.name"]: s.attributes["outcome"]
            for s in spans} == {"groq": "cancelled", "openrouter": "success"}
    assert metrics(reader)["openbalancer.requests.active"][0].value == 0
