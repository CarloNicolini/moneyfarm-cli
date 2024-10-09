from __future__ import annotations

import importlib.metadata

import moneyfarm as m


def test_version():
    assert importlib.metadata.version("moneyfarm") == m.__version__
