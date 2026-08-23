#!/usr/bin/env python3
# Copyright The OpenTelemetry Authors
# SPDX-License-Identifier: Apache-2.0

"""Validate the package boundaries used by the repository-wide release bump."""

from __future__ import annotations

import sys
from configparser import ConfigParser
from pathlib import Path

# These packages are released independently from the repository-wide bump. Keep this
# explicit list in sync with the release policy documented in eachdist.ini so that
# accidentally removing an entry becomes a visible CI failure.
INDEPENDENTLY_RELEASED_PACKAGES = frozenset(
    {
        "opentelemetry-instrumentation-google-genai",
        "opentelemetry-instrumentation-openai-agents-v2",
        "opentelemetry-instrumentation-openai-v2",
        "opentelemetry-instrumentation-test",
        "opentelemetry-instrumentation-vertexai",
        "opentelemetry-opamp-client",
        "opentelemetry-propagator-aws-xray",
        "opentelemetry-resource-detector-azure",
        "opentelemetry-resourcedetector-gcp",
        "opentelemetry-sdk-extension-aws",
        "opentelemetry-util-genai",
    }
)


def _configured_packages(config: ConfigParser, section: str) -> set[str]:
    return set(config[section].get("packages", "").split())


def validate_release_config(root: Path) -> list[str]:
    config = ConfigParser()
    config.read(root / "eachdist.ini")

    excluded = _configured_packages(config, "exclude_release")
    missing = sorted(INDEPENDENTLY_RELEASED_PACKAGES - excluded)
    if missing:
        return [
            "The following independently released packages are missing from [exclude_release]: " + ", ".join(missing)
        ]

    explicitly_bumped = (_configured_packages(config, "stable") | _configured_packages(config, "prerelease")) - {"all"}
    overlap = sorted(excluded & explicitly_bumped)
    if overlap:
        return [
            "The following packages are both excluded from and explicitly selected "
            "for release bumps: " + ", ".join(overlap)
        ]

    return []


def main() -> int:
    root = Path(__file__).resolve().parents[1]
    errors = validate_release_config(root)
    if errors:
        for error in errors:
            print(f"ERROR: {error}", file=sys.stderr)
        return 1

    print("Release package exclusions are consistent.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
