"""Smoke test: the package installs and imports (first test the pipeline runs)."""

import netrewind


def test_package_has_version():
    assert netrewind.__version__.count(".") == 2
