OpenTelemetry Quart Instrumentation
====================================

This library provides OpenTelemetry instrumentation for `Quart <https://quart.palletsprojects.com/>`__ applications. It builds on the shared ASGI middleware and uses Quart's URL map to produce route-aware server spans.

Installation
------------

Install the instrumentation package and Quart:

.. code-block:: console

    pip install opentelemetry-instrumentation-quart["instruments"]

Usage
-----

Manual instrumentation wraps Quart's ``asgi_app`` while keeping the top-level application as a Quart instance:

.. code-block:: python

    from quart import Quart
    from opentelemetry.instrumentation.quart import QuartInstrumentor

    app = Quart(__name__)
    QuartInstrumentor().instrument_app(app)

For automatic instrumentation, install the package and run the application through ``opentelemetry-instrument``. The package registers the ``quart`` instrumentor entry point.

Configuration
-------------

Set ``OTEL_PYTHON_QUART_EXCLUDED_URLS`` to a comma-delimited list of regular expressions to exclude requests. ``OTEL_PYTHON_EXCLUDED_URLS`` can be used to apply exclusions to all instrumentations.

Request and response hooks, HTTP header capture, and sanitization are provided by the shared ASGI instrumentation. See the `ASGI instrumentation documentation <https://opentelemetry-python-contrib.readthedocs.io/en/latest/instrumentation/asgi/asgi.html>`__ for the common configuration options.

Development
-----------

Run the package tests from the repository root with:

.. code-block:: console

    tox -e py312-test-instrumentation-quart

The test suite verifies route-aware server spans, unmatched routes, excluded URLs, manual instrumentation, automatic entry-point discovery, and websocket compatibility.

References
----------

* `Quart documentation <https://quart.palletsprojects.com/>`__
* `OpenTelemetry ASGI instrumentation <https://opentelemetry-python-contrib.readthedocs.io/en/latest/instrumentation/asgi/asgi.html>`__
