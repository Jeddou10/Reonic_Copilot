"""Tests marked `@pytest.mark.llm` make real, paid OpenAI calls: skipped unless RUN_LLM_TESTS=1."""
import os

import pytest


def pytest_collection_modifyitems(config, items):
    if os.environ.get("RUN_LLM_TESTS") == "1":
        return
    skip = pytest.mark.skip(reason="real LLM call; set RUN_LLM_TESTS=1 (costs money, ask first)")
    for item in items:
        if "llm" in item.keywords:
            item.add_marker(skip)
