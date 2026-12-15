"""Opt-in inference telemetry. Never export request bodies, headers or exception text."""
from __future__ import annotations

import asyncio
import logging
import os
import time
from contextlib import contextmanager
from contextvars import ContextVar
from functools import wraps
from urllib.parse import urlsplit
from uuid import uuid4

from opentelemetry import trace
from opentelemetry.trace.propagation.tracecontext import TraceContextTextMapPropagator

from openbalancer import __version__
from openbalancer.providers.base import ProviderError, resolve_model

log = logging.getLogger(__name__)
_current: ContextVar[Inference | None] = ContextVar("ob_inference", default=None)
_ROUTE = "/v1/chat/completions"


def best_effort(fn):
    """Isolate SDK faults. Never wrap application code or log sensitive values."""
    @wraps(fn)
    def call(*args, **kwargs):
        try:
            return fn(*args, **kwargs)
        except Exception:
            log.warning("OpenTelemetry %s failed", fn.__name__)
    return call


class Telemetry:
    def __init__(self, traces, metrics):
        self.traces = traces
        self.metrics = metrics
        self.tracer = traces.get_tracer("openbalancer", __version__)
        meter = metrics.get_meter("openbalancer", __version__)

        def seconds(name):
            return meter.create_histogram(
                name, unit="s",
                explicit_bucket_boundaries_advisory=(
                    .005, .01, .025, .05, .1, .25, .5, 1, 2.5, 5, 10, 20, 30, 60, 120,
                ),
            )

        self.requests = meter.create_counter("openbalancer.requests")
        self.duration = seconds("openbalancer.request.duration")
        self.active = meter.create_up_down_counter("openbalancer.requests.active")
        self.attempts = meter.create_counter("openbalancer.provider.attempts")
        self.latency = seconds("gen_ai.client.operation.duration")
        self.first = seconds("gen_ai.client.operation.time_to_first_chunk")
        self.tokens = meter.create_histogram(
            "gen_ai.client.token.usage", unit="{token}",
            explicit_bucket_boundaries_advisory=tuple(2**n for n in range(0, 22)),
        )
        self.switches = meter.create_counter("openbalancer.routing.transitions")
        self.wait = seconds("openbalancer.routing.wait")
        self.skips = meter.create_counter("openbalancer.provider.skips")

    @best_effort
    def begin(self, scope):
        return Inference(self, scope)

    @best_effort
    def shutdown(self):
        try:
            self.traces.shutdown()
        finally:
            self.metrics.shutdown()


@best_effort
def configure():
    endpoint = os.getenv("OTEL_EXPORTER_OTLP_ENDPOINT", "").rstrip("/")
    if not endpoint or os.getenv("OTEL_SDK_DISABLED", "").lower() == "true":
        return None
    url = urlsplit(endpoint)
    if (url.scheme not in ("http", "https") or not url.hostname or url.username is not None
            or url.query or url.fragment or url.port == 0):
        raise ValueError("Invalid OTLP base URL")

    # Keep the SDK, HTTP exporters and background workers out of the default path.
    from opentelemetry.exporter.otlp.proto.http.metric_exporter import OTLPMetricExporter
    from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
    from opentelemetry.sdk.metrics import MeterProvider
    from opentelemetry.sdk.metrics.export import PeriodicExportingMetricReader
    from opentelemetry.sdk.resources import Resource
    from opentelemetry.sdk.trace import TracerProvider
    from opentelemetry.sdk.trace.export import BatchSpanProcessor
    from opentelemetry.sdk.trace.sampling import TraceIdRatioBased

    resource = Resource({
        "service.name": os.getenv("OTEL_SERVICE_NAME") or "openbalancer",
        "service.version": __version__,
        # Each worker exports independent cumulative counters to the Collector.
        "service.instance.id": str(uuid4()),
    })
    sampler = TraceIdRatioBased(float(os.getenv("OTEL_TRACES_SAMPLER_ARG", "0.1")))
    spans = OTLPSpanExporter(endpoint=endpoint + "/v1/traces", timeout=3)
    metrics = OTLPMetricExporter(endpoint=endpoint + "/v1/metrics", timeout=3)
    traces = TracerProvider(resource=resource, sampler=sampler, shutdown_on_exit=False)
    traces.add_span_processor(BatchSpanProcessor(spans, max_queue_size=512, max_export_batch_size=128))
    reader = PeriodicExportingMetricReader(metrics, export_interval_millis=60000)
    meters = MeterProvider(resource=resource, metric_readers=[reader], shutdown_on_exit=False)
    return Telemetry(traces, meters)


def _failure(exc):
    if isinstance(exc, (asyncio.CancelledError, GeneratorExit)):
        return "cancelled"
    if isinstance(exc, ProviderError) and exc.status_code:
        return str(exc.status_code)
    return "error"


class Inference:
    def __init__(self, sdk, scope):
        self.sdk = sdk
        self.start = time.monotonic()
        self.status = 0
        self.labels = {}
        self.previous = None
        self.attempts = 0
        self.request_id = uuid4().hex
        # Only propagate traceparent. Ignore baggage, tracestate and caller-supplied IDs.
        parent = dict(scope["headers"]).get(b"traceparent", b"").decode("ascii", "ignore")
        context = TraceContextTextMapPropagator().extract({"traceparent": parent})
        self.span = sdk.tracer.start_span(
            "POST " + _ROUTE, context=context, kind=trace.SpanKind.SERVER,
            attributes={
                "http.route": _ROUTE,
                "http.request.method": "POST",
                "openbalancer.request.id": self.request_id,
            },
        )
        self.trace_id = trace.format_trace_id(self.span.get_span_context().trace_id)

    @best_effort
    def active(self, delta):
        self.sdk.active.add(delta)

    @best_effort
    def finish(self, failed, complete):
        outcome = "success"
        if failed or self.status >= 400:
            outcome = "error"
        elif not complete:
            outcome = "cancelled"
        attrs = {**self.labels, "outcome": outcome, "http.response.status_code": self.status}
        try:
            if outcome != "success":
                self.span.set_status(trace.StatusCode.ERROR)
            self.span.set_attributes(attrs)
            self.span.set_attribute("openbalancer.attempts", self.attempts)
            self.sdk.requests.add(1, attrs)
            self.sdk.duration.record(time.monotonic() - self.start, attrs)
        finally:
            self.span.end()

    @best_effort
    def start_attempt(self, provider, request):
        name = provider.name
        self.attempts += 1
        if self.previous:
            event = "retry" if self.previous == name else "failover"
            self.span.add_event(event, {"from": self.previous, "to": name})
            self.sdk.switches.add(1, {"transition": event})
        self.previous = name
        attrs = {"gen_ai.operation.name": "chat", "gen_ai.provider.name": name,
                 "gen_ai.request.stream": request.stream}
        profiles = getattr(provider, "model_profiles", {})
        model = resolve_model(request, profiles) if profiles else None
        # Free-form model selectors may carry private data.
        span_attrs = {**attrs, "openbalancer.attempt": self.attempts}
        if model and model in profiles.values():
            span_attrs["gen_ai.request.model"] = model
        child = self.sdk.tracer.start_span(
            "chat " + name, kind=trace.SpanKind.CLIENT,
            context=trace.set_span_in_context(self.span), attributes=span_attrs,
        )
        return Attempt(self, child, attrs)


class Attempt:
    def __init__(self, inference, span, attrs):
        self.inference = inference
        self.span = span
        self.attrs = attrs
        self.start = time.monotonic()

    @best_effort
    def first_chunk(self):
        elapsed = time.monotonic() - self.start
        self.span.add_event("first_chunk", {"elapsed_seconds": elapsed})
        self.inference.sdk.first.record(elapsed, self.attrs)

    @best_effort
    def usage(self, usage):
        if not isinstance(usage, dict):
            return
        for key, kind in (("prompt_tokens", "input"), ("completion_tokens", "output")):
            count = usage.get(key)
            if type(count) is int and 0 <= count < 2**63:
                self.span.set_attribute(f"gen_ai.usage.{kind}_tokens", count)
                self.inference.sdk.tokens.record(count, {**self.attrs, "gen_ai.token.type": kind})

    @best_effort
    def finish(self, error):
        attrs = self.attrs.copy()
        try:
            if error:
                attrs["error.type"] = error
                self.span.set_attribute("error.type", error)
                self.span.set_status(trace.StatusCode.ERROR)
            else:
                self.inference.span.set_attribute("gen_ai.provider.name", attrs["gen_ai.provider.name"])
            self.inference.sdk.attempts.add(1, attrs)
            self.inference.sdk.latency.record(time.monotonic() - self.start, attrs)
        finally:
            self.span.end()


@contextmanager
def attempt(provider, request):
    inference = _current.get()
    item = inference.start_attempt(provider, request) if inference else None
    try:
        yield item
    except BaseException as exc:
        if item:
            item.finish(_failure(exc))
        raise
    else:
        if item:
            item.finish(None)


@best_effort
def routing(request):
    inference = _current.get()
    if inference:
        inference.labels = {"openbalancer.routing": request.routing,
                            "gen_ai.request.stream": request.stream}
        inference.span.set_attributes(inference.labels)


@best_effort
def skipped(provider, reason):
    inference = _current.get()
    if inference:
        attrs = {"gen_ai.provider.name": provider, "reason": reason}
        inference.span.add_event("provider.skipped", attrs)
        inference.sdk.skips.add(1, attrs)


@best_effort
def waited(seconds):
    inference = _current.get()
    if inference:
        inference.span.add_event("retry.wait", {"elapsed_seconds": seconds})
        inference.sdk.wait.record(seconds)


@best_effort
def authenticated(seconds, success):
    inference = _current.get()
    if inference:
        inference.span.add_event("authentication", {"elapsed_seconds": seconds, "success": success})


class InferenceMiddleware:
    """Observe the entire ASGI response, including streaming after HTTP headers."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope["path"] != _ROUTE or scope["method"] != "POST":
            return await self.app(scope, receive, send)
        sdk = getattr(scope["app"].state, "telemetry", None)
        inference = sdk.begin(scope) if sdk else None
        if not inference:
            return await self.app(scope, receive, send)
        token = _current.set(inference)
        complete = failed = False

        async def tracked_send(message):
            nonlocal complete
            if message["type"] == "http.response.start":
                inference.status = message["status"]
                message["headers"].extend([
                    (b"x-request-id", inference.request_id.encode()),
                    (b"x-trace-id", inference.trace_id.encode()),
                ])
            await send(message)
            if message["type"] == "http.response.body" and not message.get("more_body"):
                complete = True

        try:
            inference.active(1)
            with trace.use_span(
                inference.span, record_exception=False, set_status_on_exception=False
            ):
                await self.app(scope, receive, tracked_send)
        except (asyncio.CancelledError, GeneratorExit):
            complete = False
            raise
        except BaseException:
            failed = True
            raise
        finally:
            _current.reset(token)
            inference.active(-1)
            inference.finish(failed, complete)
