# SPDX-License-Identifier: Apache-2.0

"""OpenTelemetry instrumentation for Quart applications.

This instrumentation wraps Quart's ``asgi_app`` with the shared ASGI
middleware and uses Quart's URL map to provide route-aware server spans.

Usage
-----

.. code-block:: python

    from quart import Quart
    from opentelemetry.instrumentation.quart import QuartInstrumentor

    app = Quart(__name__)
    QuartInstrumentor().instrument_app(app)

The package also registers an entry point for ``opentelemetry-instrument``.
"""

from __future__ import annotations

from functools import partial
from typing import TYPE_CHECKING, Any, Collection
from weakref import WeakSet

import quart
import quart.app
from quart import Quart
from werkzeug.exceptions import HTTPException

from opentelemetry.instrumentation.asgi import OpenTelemetryMiddleware
from opentelemetry.instrumentation.asgi.types import (
    ClientRequestHook,
    ClientResponseHook,
    ServerRequestHook,
)
from opentelemetry.instrumentation.instrumentor import BaseInstrumentor
from opentelemetry.instrumentation.quart.package import _instruments
from opentelemetry.instrumentation.quart.version import __version__
from opentelemetry.metrics import MeterProvider, get_meter
from opentelemetry.semconv._incubating.attributes.http_attributes import HTTP_ROUTE
from opentelemetry.trace import TracerProvider, get_tracer
from opentelemetry.util.http import get_excluded_urls, sanitize_method

if TYPE_CHECKING:
    from typing import TypedDict, Unpack

    class InstrumentKwargs(TypedDict, total=False):
        tracer_provider: TracerProvider
        meter_provider: MeterProvider
        server_request_hook: ServerRequestHook
        client_request_hook: ClientRequestHook
        client_response_hook: ClientResponseHook


_excluded_urls = get_excluded_urls("QUART")


def _decode(value: str | bytes) -> str:
    return value.decode("latin-1") if isinstance(value, bytes) else value


def _get_host(scope: dict[str, Any]) -> str:
    """Return the request host using the same precedence as Quart."""
    for key, value in scope.get("headers", []):
        if _decode(key).lower() == "host":
            return _decode(value)

    server = scope.get("server") or ("localhost", 80)
    host, port = server
    scheme = scope.get("scheme", "http")
    if (scheme in {"http", "ws"} and port == 80) or (scheme in {"https", "wss"} and port == 443):
        return str(host)
    return f"{host}:{port}"


def _get_path(scope: dict[str, Any]) -> str:
    """Return the path in the form expected by Quart's URL map."""
    path = scope.get("path", "")
    root_path = scope.get("root_path", "")
    if root_path and path.startswith(root_path):
        path = path[len(root_path) :] or "/"
    return path


def _get_route_details(app: Quart, scope: dict[str, Any]) -> str | None:
    """Match an ASGI scope against Quart's own URL map.

    The ASGI middleware runs before Quart creates a request context, so this
    function deliberately uses the same URL-map binding inputs without
    constructing a synthetic Quart request object.
    """
    try:
        adapter = app.url_map.bind(
            _get_host(scope),
            script_name=scope.get("root_path", ""),
            url_scheme=scope.get("scheme", "http"),
            default_method=scope.get("method", "GET"),
            path_info=_get_path(scope),
            query_args=_decode(scope.get("query_string", b"")),
        )
        rule, _ = adapter.match(
            return_rule=True,
            websocket=scope.get("type") == "websocket",
        )
    except HTTPException:
        return None
    return getattr(rule, "rule", None)


def _get_default_span_details(app: Quart, scope: dict[str, Any]) -> tuple[str, dict[str, Any]]:
    """Return a route-aware span name and HTTP route attribute."""
    route = _get_route_details(app, scope)
    method = sanitize_method(scope.get("method", "").strip())
    if method == "_OTHER":
        method = "HTTP"

    path = scope.get("path", "").strip()
    attributes: dict[str, Any] = {}
    if route:
        attributes[HTTP_ROUTE] = route

    if method and route:
        span_name = f"{method} {route}"
    elif method and path:
        span_name = f"{method} {path}"
    else:
        span_name = route or path or method
    return span_name, attributes


class QuartInstrumentor(BaseInstrumentor):
    """An instrumentor for Quart applications."""

    _original_quart = None

    @staticmethod
    def instrument_app(
        app: Quart,
        server_request_hook: ServerRequestHook = None,
        client_request_hook: ClientRequestHook = None,
        client_response_hook: ClientResponseHook = None,
        meter_provider: MeterProvider | None = None,
        tracer_provider: TracerProvider | None = None,
    ) -> None:
        """Instrument an uninstrumented Quart application."""
        if getattr(app, "_is_instrumented_by_opentelemetry", False):
            return

        tracer = get_tracer(
            __name__,
            __version__,
            tracer_provider,
            schema_url="https://opentelemetry.io/schemas/1.11.0",
        )
        meter = get_meter(
            __name__,
            __version__,
            meter_provider,
            schema_url="https://opentelemetry.io/schemas/1.11.0",
        )
        app.asgi_app = OpenTelemetryMiddleware(
            app.asgi_app,
            excluded_urls=_excluded_urls,
            default_span_details=partial(_get_default_span_details, app),
            server_request_hook=server_request_hook,
            client_request_hook=client_request_hook,
            client_response_hook=client_response_hook,
            tracer=tracer,
            meter=meter,
        )
        app._is_instrumented_by_opentelemetry = True
        _InstrumentedQuart._instrumented_quart_apps.add(app)

    @staticmethod
    def uninstrument_app(app: Quart) -> None:
        """Remove instrumentation from a previously instrumented app."""
        if not getattr(app, "_is_instrumented_by_opentelemetry", False):
            return
        if isinstance(app.asgi_app, OpenTelemetryMiddleware):
            app.asgi_app = app.asgi_app.app
        app._is_instrumented_by_opentelemetry = False

    def instrumentation_dependencies(self) -> Collection[str]:
        return _instruments

    def _instrument(self, **kwargs: Unpack[InstrumentKwargs]) -> None:
        self._original_quart = quart.Quart
        _InstrumentedQuart._tracer_provider = kwargs.get("tracer_provider")
        _InstrumentedQuart._meter_provider = kwargs.get("meter_provider")
        _InstrumentedQuart._server_request_hook = kwargs.get("server_request_hook")
        _InstrumentedQuart._client_request_hook = kwargs.get("client_request_hook")
        _InstrumentedQuart._client_response_hook = kwargs.get("client_response_hook")
        quart.Quart = _InstrumentedQuart
        quart.app.Quart = _InstrumentedQuart

    def _uninstrument(self, **kwargs: Any) -> None:
        for app in list(_InstrumentedQuart._instrumented_quart_apps):
            self.uninstrument_app(app)
        _InstrumentedQuart._instrumented_quart_apps.clear()
        quart.Quart = self._original_quart
        quart.app.Quart = self._original_quart


class _InstrumentedQuart(Quart):
    _tracer_provider: TracerProvider | None = None
    _meter_provider: MeterProvider | None = None
    _server_request_hook: ServerRequestHook = None
    _client_request_hook: ClientRequestHook = None
    _client_response_hook: ClientResponseHook = None
    _instrumented_quart_apps: WeakSet[Quart] = WeakSet()

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        tracer = get_tracer(
            __name__,
            __version__,
            self._tracer_provider,
            schema_url="https://opentelemetry.io/schemas/1.11.0",
        )
        meter = get_meter(
            __name__,
            __version__,
            self._meter_provider,
            schema_url="https://opentelemetry.io/schemas/1.11.0",
        )
        self.asgi_app = OpenTelemetryMiddleware(
            self.asgi_app,
            excluded_urls=_excluded_urls,
            default_span_details=partial(_get_default_span_details, self),
            server_request_hook=self._server_request_hook,
            client_request_hook=self._client_request_hook,
            client_response_hook=self._client_response_hook,
            tracer=tracer,
            meter=meter,
        )
        self._is_instrumented_by_opentelemetry = True
        self._instrumented_quart_apps.add(self)
