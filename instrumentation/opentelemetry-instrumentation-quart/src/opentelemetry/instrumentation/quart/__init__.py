# Copyright The OpenTelemetry Authors
# SPDX-License-Identifier: Apache-2.0

"""OpenTelemetry Quart instrumentation.

This package instruments Quart applications by wrapping ``app.asgi_app`` with
:class:`opentelemetry.instrumentation.asgi.OpenTelemetryMiddleware` and adds
Quart's parameterized URL rule to the server span.
"""

from __future__ import annotations

from collections.abc import Collection
from typing import Any
from weakref import WeakSet

import quart
from quart import app as quart_app
from werkzeug.datastructures import Headers
from werkzeug.exceptions import HTTPException

from opentelemetry.instrumentation.asgi import OpenTelemetryMiddleware, get_default_span_details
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

_excluded_urls = get_excluded_urls("QUART")


class _RoutingRequest:
    """Minimal request shape required by QuartMap.bind_to_request."""

    def __init__(self, scope: dict[str, Any]) -> None:
        headers = Headers()
        for name, value in scope.get("headers", []):
            if isinstance(name, bytes):
                name = name.decode("latin1")
            if isinstance(value, bytes):
                value = value.decode("latin1")
            headers.add(name, value)

        host = headers.get("host")
        if host is None:
            server = scope.get("server")
            if server:
                host = str(server[0])
                if len(server) > 1 and server[1] not in (80, 443):
                    host = f"{host}:{server[1]}"
            else:
                host = ""

        self.host = host
        self.scheme = scope.get("scheme", "http")
        self.root_path = scope.get("root_path", "")
        self.method = scope.get("method", "GET")
        path = scope.get("path", "")
        if path == self.root_path or not path.startswith(self.root_path):
            self.path = " "
        else:
            self.path = path.removeprefix(self.root_path)
        self.query_string = scope.get("query_string", b"")


def _get_route_details(app: quart_app.Quart, scope: dict[str, Any]) -> str | None:
    """Return the parameterized Quart rule matching an ASGI scope."""
    try:
        request = _RoutingRequest(scope)
        subdomain = (app.url_map.default_subdomain or None) if not app.subdomain_matching else None
        adapter = app.url_map.bind_to_request(
            request,
            subdomain,
            app.config["SERVER_NAME"],
        )
        rule, _ = adapter.match(return_rule=True)
    except (AttributeError, HTTPException, TypeError, ValueError):
        return None
    return getattr(rule, "rule", None)


def _get_default_span_details(
    app: quart_app.Quart,
    scope: dict[str, Any],
) -> tuple[str, dict[str, Any]]:
    """Return a route-aware server span name and attributes for a Quart scope."""
    route = _get_route_details(app, scope)
    method = sanitize_method(scope.get("method", "").strip())
    if method == "_OTHER":
        method = "HTTP"

    attributes: dict[str, Any] = {}
    if route:
        attributes[HTTP_ROUTE] = route

    if method and route:
        return f"{method} {route}", attributes
    if route:
        return route, attributes
    return get_default_span_details(scope)


class QuartInstrumentor(BaseInstrumentor):
    """An instrumentor for Quart applications."""

    _original_quart = None
    _original_quart_app = None

    @staticmethod
    def instrument_app(
        app: quart_app.Quart,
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
        app._original_asgi_app = app.asgi_app
        app.asgi_app = OpenTelemetryMiddleware(
            app.asgi_app,
            excluded_urls=_excluded_urls,
            default_span_details=lambda scope: _get_default_span_details(app, scope),
            server_request_hook=server_request_hook,
            client_request_hook=client_request_hook,
            client_response_hook=client_response_hook,
            tracer=tracer,
            meter=meter,
        )
        app._is_instrumented_by_opentelemetry = True
        _InstrumentedQuart._instrumented_quart_apps.add(app)

    @staticmethod
    def uninstrument_app(app: quart_app.Quart) -> None:
        """Remove OpenTelemetry middleware from a Quart application."""
        if hasattr(app, "_original_asgi_app"):
            app.asgi_app = app._original_asgi_app
            del app._original_asgi_app
            app._is_instrumented_by_opentelemetry = False

    def instrumentation_dependencies(self) -> Collection[str]:
        return _instruments

    def _instrument(self, **kwargs: Any) -> None:
        self._original_quart = quart.Quart
        self._original_quart_app = quart_app.Quart
        _InstrumentedQuart._tracer_provider = kwargs.get("tracer_provider")
        _InstrumentedQuart._meter_provider = kwargs.get("meter_provider")
        _InstrumentedQuart._server_request_hook = kwargs.get("server_request_hook")
        _InstrumentedQuart._client_request_hook = kwargs.get("client_request_hook")
        _InstrumentedQuart._client_response_hook = kwargs.get("client_response_hook")
        quart.Quart = _InstrumentedQuart
        quart_app.Quart = _InstrumentedQuart

    def _uninstrument(self, **kwargs: Any) -> None:
        for app in list(_InstrumentedQuart._instrumented_quart_apps):
            self.uninstrument_app(app)
        _InstrumentedQuart._instrumented_quart_apps.clear()
        quart.Quart = self._original_quart
        quart_app.Quart = self._original_quart_app


class _InstrumentedQuart(quart_app.Quart):
    _tracer_provider: TracerProvider | None = None
    _meter_provider: MeterProvider | None = None
    _server_request_hook: ServerRequestHook = None
    _client_request_hook: ClientRequestHook = None
    _client_response_hook: ClientResponseHook = None
    _instrumented_quart_apps: WeakSet[quart_app.Quart] = WeakSet()

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        QuartInstrumentor.instrument_app(
            self,
            server_request_hook=_InstrumentedQuart._server_request_hook,
            client_request_hook=_InstrumentedQuart._client_request_hook,
            client_response_hook=_InstrumentedQuart._client_response_hook,
            meter_provider=_InstrumentedQuart._meter_provider,
            tracer_provider=_InstrumentedQuart._tracer_provider,
        )
