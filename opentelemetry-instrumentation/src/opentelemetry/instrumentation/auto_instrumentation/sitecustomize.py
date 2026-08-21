# Copyright The OpenTelemetry Authors
# SPDX-License-Identifier: Apache-2.0

import os

# We need to patch gevent as early as possible, before any other imports
# that might import standard library modules like 'ssl' or 'threading'.
# This prevents RecursionError and other issues caused by late monkey-patching.
_gevent_patch = os.environ.get(
    "OTEL_PYTHON_AUTO_INSTRUMENTATION_EXPERIMENTAL_GEVENT_PATCH"
)
if _gevent_patch == "patch_all":
    try:
        from gevent import monkey

        monkey.patch_all()
    except ImportError:
        pass

from opentelemetry.instrumentation.auto_instrumentation import initialize

initialize()
