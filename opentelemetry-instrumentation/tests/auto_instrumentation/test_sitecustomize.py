# Copyright The OpenTelemetry Authors
# SPDX-License-Identifier: Apache-2.0
# type: ignore

from unittest import TestCase
from unittest.mock import patch
import importlib


class TestSiteCustomize(TestCase):
    # pylint:disable=import-outside-toplevel,unused-import,no-self-use
    @patch("opentelemetry.instrumentation.auto_instrumentation.initialize")
    def test_sitecustomize_side_effects(self, initialize_mock):
        import opentelemetry.instrumentation.auto_instrumentation.sitecustomize
        importlib.reload(opentelemetry.instrumentation.auto_instrumentation.sitecustomize)

        initialize_mock.assert_called_once()

    @patch("gevent.monkey.patch_all")
    @patch("opentelemetry.instrumentation.auto_instrumentation.initialize")
    def test_sitecustomize_gevent_patch(self, initialize_mock, patch_all_mock):
        with patch("os.environ.get") as environ_get_mock:
            import opentelemetry.instrumentation.auto_instrumentation.sitecustomize
            
            # Test with patch_all
            environ_get_mock.return_value = "patch_all"
            importlib.reload(opentelemetry.instrumentation.auto_instrumentation.sitecustomize)
            patch_all_mock.assert_called_once()
            initialize_mock.assert_called()

