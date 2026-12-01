"""Tests for errors found in the W48 re-run (30 Nov - 1 Dec 2026). Synthetic inputs; no network, no bodies."""
import json

import pytest

from conftest import issue, story
from mondayview import validate


def _load(tmp_path, stories):
    iss = issue("Techmeme", "2026-11-26", stories)
    iss.pop("_file", None)
    p = tmp_path / "x.json"
    p.write_text(json.dumps(iss), encoding="utf-8")
    return validate.load_issue(p)


# ---------------------------------------------------------------- W48 error 1: valuation_basis nested in valuation

@pytest.mark.parametrize("key", ["valuation_basis", "basis"])
def test_w48_1_basis_written_inside_valuation_is_moved_to_the_sibling_field(tmp_path, key):
    """Five W48 extractions put `valuation_basis` (or `basis`) inside `valuation`, where the schema forbids it.
    The format slip is repaired and flagged; the figure itself is unchanged."""
    s = story("Cohere", quote="Cohere raised money at a $33B valuation",
              valuation={"amount": 33_000_000_000, "currency": "USD", "qualifier": "exact", key: "post_money"})
    issue_, errs, _ = _load(tmp_path, [s])
    assert errs == []
    st = issue_["stories"][0]
    assert st["valuation"] == {"amount": 33_000_000_000, "currency": "USD", "qualifier": "exact"}
    assert st["valuation_basis"] == "post_money"


def test_w48_1_an_existing_sibling_basis_is_not_overwritten(tmp_path):
    s = story("Cohere", quote="Cohere raised money at a $33B valuation", valuation_basis="pre_money",
              valuation={"amount": 33_000_000_000, "currency": "USD", "qualifier": "exact", "basis": "post_money"})
    issue_, errs, _ = _load(tmp_path, [s])
    assert errs == []
    assert issue_["stories"][0]["valuation_basis"] == "pre_money"


def test_w48_1_an_unknown_basis_value_is_still_refused(tmp_path):
    s = story("Cohere", quote="Cohere raised money at a $33B valuation",
              valuation={"amount": 33_000_000_000, "currency": "USD", "qualifier": "exact", "valuation_basis": "whatever"})
    _, errs, _ = _load(tmp_path, [s])
    assert errs
