OpenTelemetry Quart Instrumentation
====================================

|pypi|

.. |pypi| image:: https://badge.fury.io/py/opentelemetry-instrumentation-quart.svg
   :target: https://pypi.org/project/opentelemetry-instrumentation-quart/

This library provides automatic and manual instrumentation of Quart web
applications. It creates OpenTelemetry HTTP server spans through the shared
ASGI instrumentation and uses Quart's parameterized URL rules for span names
and the ``http.route`` attribute.

auto-instrumentation using the opentelemetry-instrumentation package is also
supported.

Installation
------------

::

    pip install opentelemetry-instrumentation-quart

Manual instrumentation
----------------------

::

    from quart import Quart
    from opentelemetry.instrumentation.quart import QuartInstrumentor

    app = Quart(__name__)
    QuartInstrumentor().instrument_app(app)

    @app.get("/items/<int:item_id>")
    async def item(item_id: int):
        return str(item_id)

The resulting server span uses ``GET /items/<int:item_id>`` as its name and
sets ``http.route`` to ``/items/<int:item_id>``. Requests that do not match a
route fall back to the generic ASGI span details.

Configuration
-------------

To exclude URLs from instrumentation, set ``OTEL_PYTHON_QUART_EXCLUDED_URLS``
to a comma-delimited list of regular expressions. The common
``OTEL_PYTHON_EXCLUDED_URLS`` variable is also honored by the shared utilities.

Request and response hooks, tracer providers, and meter providers are passed to
the shared ASGI middleware in the same way as the other framework-specific ASGI
instrumentations.

References
----------

* `OpenTelemetry Project <https://opentelemetry.io/>`_
* `Quart <https://quart.palletsprojects.com/>`_
* `OpenTelemetry Python Examples <https://github.com/open-telemetry/opentelemetry-python/tree/main/docs/examples>`_
