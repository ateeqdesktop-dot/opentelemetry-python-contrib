import unittest

import quart

import opentelemetry.instrumentation.quart as otel_quart
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from opentelemetry.semconv._incubating.attributes.http_attributes import HTTP_ROUTE
from opentelemetry.trace import SpanKind


class TestQuartInstrumentation(unittest.IsolatedAsyncioTestCase):
    @staticmethod
    def _create_app():
        app = quart.Quart(__name__)

        @app.get("/items/<int:item_id>")
        async def item(item_id: int) -> str:
            return str(item_id)

        return app

    def setUp(self):
        self.exporter = InMemorySpanExporter()
        self.tracer_provider = TracerProvider()
        self.tracer_provider.add_span_processor(SimpleSpanProcessor(self.exporter))
        self.instrumentor = otel_quart.QuartInstrumentor()

    def _server_spans(self):
        return [span for span in self.exporter.get_finished_spans() if span.kind is SpanKind.SERVER]

    async def test_manual_instrumentation_uses_parameterized_route(self):
        app = self._create_app()
        self.instrumentor.instrument_app(app, tracer_provider=self.tracer_provider)

        response = await app.test_client().get("/items/42")

        self.assertEqual(response.status_code, 200)
        server_spans = self._server_spans()
        self.assertEqual(len(server_spans), 1)
        self.assertEqual(server_spans[0].name, "GET /items/<int:item_id>")
        self.assertEqual(server_spans[0].attributes[HTTP_ROUTE], "/items/<int:item_id>")
        self.assertEqual(server_spans[0].kind, SpanKind.SERVER)

    async def test_unmatched_route_falls_back_without_route_attribute(self):
        app = self._create_app()
        self.instrumentor.instrument_app(app, tracer_provider=self.tracer_provider)

        response = await app.test_client().get("/missing")

        self.assertEqual(response.status_code, 404)
        server_spans = self._server_spans()
        self.assertEqual(len(server_spans), 1)
        self.assertEqual(server_spans[0].name, "GET /missing")
        self.assertNotIn(HTTP_ROUTE, server_spans[0].attributes)

    async def test_manual_instrumentation_does_not_wrap_twice(self):
        app = self._create_app()
        self.instrumentor.instrument_app(app, tracer_provider=self.tracer_provider)
        self.instrumentor.instrument_app(app, tracer_provider=self.tracer_provider)

        await app.test_client().get("/items/42")

        spans = self.exporter.get_finished_spans()
        self.assertEqual(len([span for span in spans if span.kind is SpanKind.SERVER]), 1)

    async def test_uninstrument_app_restores_original_asgi_app(self):
        app = self._create_app()
        original_asgi_app = app.asgi_app
        self.instrumentor.instrument_app(app, tracer_provider=self.tracer_provider)
        self.instrumentor.uninstrument_app(app)

        self.assertIs(app.asgi_app.__func__, original_asgi_app.__func__)
        self.assertIs(app.asgi_app.__self__, original_asgi_app.__self__)
        await app.test_client().get("/items/42")
        self.assertEqual(self.exporter.get_finished_spans(), ())

    async def test_auto_instrumentation_wraps_new_quart_apps(self):
        self.instrumentor.instrument(tracer_provider=self.tracer_provider)
        try:
            app = self._create_app()
            await app.test_client().get("/items/42")

            server_spans = self._server_spans()
            self.assertEqual(len(server_spans), 1)
            self.assertEqual(server_spans[0].name, "GET /items/<int:item_id>")
        finally:
            self.instrumentor.uninstrument()


if __name__ == "__main__":
    unittest.main()
