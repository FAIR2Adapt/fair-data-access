"""The access-request workflow refuses a purpose the policy does not permit."""

import importlib.util
from pathlib import Path

import pytest

SCRIPT = Path(__file__).parent.parent / "scripts" / "evaluate_policy_action.py"
POLICY = {"permission": [{"action": "use", "constraint": [{
    "leftOperand": "purpose", "operator": "eq",
    "rightOperand": "https://w3id.org/dpv#AcademicResearch"}]}]}


@pytest.fixture
def action(monkeypatch, tmp_path):
    spec = importlib.util.spec_from_file_location("evaluate_policy_action", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    monkeypatch.setattr(module, "fetch_policy", lambda uri: POLICY)
    monkeypatch.setattr(module, "verify_access", lambda **kw: {
        "granted": True, "grant_nanopub": "https://w3id.org/np/RAgrant",
        "grant_creator": None, "reason": ""})
    output = tmp_path / "out"
    monkeypatch.setenv("GITHUB_OUTPUT", str(output))

    def run(purpose):
        monkeypatch.setattr("sys.argv", ["x", "--dataset", "hamburg-buildings",
                                         "--did", "did:web:example.org:c", "--purpose", purpose])
        module.main()
        return dict(line.split("=", 1) for line in output.read_text().splitlines())
    return run


@pytest.mark.parametrize("purpose", ["Other", "", "https://w3id.org/dpv#CommercialResearch"])
def test_purpose_not_in_policy_is_denied(action, purpose):
    assert action(purpose)["decision"] == "deny"


def test_permitted_purpose_with_grant_is_permitted(action):
    assert action("https://w3id.org/dpv#AcademicResearch")["decision"] == "permit"
