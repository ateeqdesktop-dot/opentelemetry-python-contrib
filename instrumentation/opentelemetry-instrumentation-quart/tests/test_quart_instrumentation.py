# SPDX-License-Identifier: Apache-2.0

import unittest
from importlib.metadata import entry_points
from unittest.mock import patch

import quart
from quart import Quart
from quart import websocket as quart_websocket

import opentelemetry.instrumentation.quart as otel_quart
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from opentelemetry.semconv._incubating.attributes.http_attributes import HTTP_ROUTE
from opentelemetry.trace import SpanKind


class TestQuartInstrumentation(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.exporter = InMemorySpanExporter()
        self.tracer_provider = TracerProvider()
        self.tracer_provider.add_span_processor(SimpleSpanProcessor(self.exporter))
        self.instrumentor = otel_quart.QuartInstrumentor()
        self.app = None

    async def asyncTearDown(self):
        if self.app is not None:
            self.instrumentor.uninstrument_app(self.app)
        if self.instrumentor.is_instrumented_by_opentelemetry:
            self.instrumentor.uninstrument()

    async def _get(self, path):
        async with self.app.test_client() as client:
            return await client.get(path)

    def _server_spans(self):
        return [span for span in self.exporter.get_finished_spans() if span.kind == SpanKind.SERVER]

    async def test_manual_instrumentation_records_route(self):
        self.app = Quart(__name__)

        @self.app.get("/users/<int:user_id>")
        async def user(user_id):
            return {"user_id": user_id}

        self.instrumentor.instrument_app(self.app, tracer_provider=self.tracer_provider)

        response = await self._get("/users/42")

        self.assertEqual(response.status_code, 200)
        [span] = self._server_spans()
        self.assertEqual(span.name, "GET /users/<int:user_id>")
        self.assertEqual(span.attributes[HTTP_ROUTE], "/users/<int:user_id>")
        self.assertEqual(span.instrumentation_scope.name, "opentelemetry.instrumentation.quart")

    async def test_unmatched_route_falls_back_to_path(self):
        self.app = Quart(__name__)
        self.instrumentor.instrument_app(self.app, tracer_provider=self.tracer_provider)

        response = await self._get("/missing")

        self.assertEqual(response.status_code, 404)
        [span] = self._server_spans()
        self.assertEqual(span.name, "GET /missing")
        self.assertNotIn(HTTP_ROUTE, span.attributes)

    async def test_excluded_url_does_not_create_spans(self):
        self.app = Quart(__name__)

        @self.app.get("/health")
        async def health():
            return "ok"

        with patch.dict("os.environ", {"OTEL_PYTHON_QUART_EXCLUDED_URLS": "/health"}):
            with patch(
                "opentelemetry.instrumentation.quart._excluded_urls",
                otel_quart.get_excluded_urls("QUART"),
            ):
                self.instrumentor.instrument_app(self.app, tracer_provider=self.tracer_provider)
                response = await self._get("/health")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.exporter.get_finished_spans(), ())

    def test_load_entry_point(self):
        self.assertIs(
            next(iter(entry_points(group="opentelemetry_instrumentor", name="quart"))).load(),
            otel_quart.QuartInstrumentor,
        )

    async def test_automatic_instrumentation_wraps_new_apps(self):
        self.instrumentor.instrument(tracer_provider=self.tracer_provider)
        self.app = quart.Quart(__name__)

        @self.app.get("/items/<item>")
        async def item(item):
            return item

        response = await self._get("/items/book")

        self.assertEqual(response.status_code, 200)
        [span] = self._server_spans()
        self.assertEqual(span.name, "GET /items/<item>")
        self.assertEqual(span.attributes[HTTP_ROUTE], "/items/<item>")

    async def test_websocket_request_is_instrumented(self):
        self.app = Quart(__name__)

        @self.app.websocket("/ws")
        async def websocket():
            await quart_websocket.receive()
            await quart_websocket.send("ok")

        self.instrumentor.instrument_app(self.app, tracer_provider=self.tracer_provider)

        async with self.app.test_client() as client:
            async with client.websocket("/ws") as connection:
                await connection.send("hello")
                self.assertEqual(await connection.receive(), "ok")

        self.assertTrue(self.exporter.get_finished_spans())
