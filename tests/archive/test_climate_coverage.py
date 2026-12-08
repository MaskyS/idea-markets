import re

import pytest

from idea_markets.retrieval.climate import CLIMATE_CONTEXT_PATTERN


@pytest.mark.parametrize(
    "text",
    [
        "Berkeley Earth warming estimates revised upward.",
        "We lost the GISTEMPv4 baseline.",
        "The recent anomaly map comes from HadCRUT5.",
        "The global warming estimate was 1.4°C.",
        "We crossed 1.5°C in 2024 and could reach 2°C in 2040.",
        "Estimated ocean heat content remains high.",
        "La Niña is back and temperatures have yet to fall.",
        "These maps show global temperature anomalies.",
    ],
)
def test_climate_measurement_context(text):
    assert re.search(CLIMATE_CONTEXT_PATTERN, text)


@pytest.mark.parametrize(
    "text",
    [
        "Copernicus studied astronomy.",
        "@Copernicus2013 climate was on the agenda.",
        "August is my hottest track on record.",
        "The air temperature at home was 1.5°C.",
        "New record at the local swim meet.",
        "I feel warmer than I did last year.",
    ],
)
def test_ambiguous_names_and_local_temperatures(text):
    assert not re.search(CLIMATE_CONTEXT_PATTERN, text)
