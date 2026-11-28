"""Grant verification against really signed nanopublications.

Unlike test_grant_verification.py, signature checking is not stubbed: the
policy and grants are signed with throwaway RSA keys by the nanopub library,
so a tampered record or a grant signed with another key must be refused.
Only the network (fetching, SPARQL search) is replaced.
"""

import pytest
from nanopub import Nanopub, NanopubConf, Profile
from nanopub.profile import generate_keyfiles
from rdflib import RDF, Graph, URIRef

from fair_data_access import grant as g

DATASET = "https://fair2adapt.eu/data/hamburg-buildings"
DID = "did:web:example.org:consumer"
ORCID = "https://orcid.org/0000-0002-1784-2920"
TEMP = "http://purl.org/nanopub/temp/"


def _profile(directory):
    generate_keyfiles(directory)
    return Profile(orcid_id=ORCID, name="Test", private_key=directory / "id_rsa")


@pytest.fixture(scope="module")
def keys(tmp_path_factory):
    """The provider's key, and an attacker's key claiming the same ORCID."""
    return (
        _profile(tmp_path_factory.mktemp("provider")),
        _profile(tmp_path_factory.mktemp("attacker")),
    )


def _sign(profile, assertion: Graph) -> tuple[str, str]:
    np_ = Nanopub(
        assertion=assertion,
        conf=NanopubConf(profile=profile, attribute_assertion_to_profile=True),
    )
    np_.sign()
    return np_.source_uri, np_.rdf.serialize(format="trig")


def _policy(profile):
    a = Graph()
    a.add((URIRef(TEMP + "policy"), RDF.type, g.ODRL.Offer))
    a.add((URIRef(TEMP + "policy"), g.ODRL.target, URIRef(DATASET)))
    return _sign(profile, a)


def _grant(profile, policy_uri):
    a = Graph()
    grant = URIRef(TEMP + "grant")
    a.add((grant, RDF.type, g.ODRL.Agreement))
    a.add((grant, g.ODRL.target, URIRef(DATASET)))
    a.add((grant, g.ODRL.assignee, URIRef(DID)))
    a.add((grant, g.FAIR.underPolicy, URIRef(policy_uri)))
    return _sign(profile, a)


@pytest.fixture(scope="module")
def signed(keys):
    provider, attacker = keys
    policy_uri, policy_trig = _policy(provider)
    grant_uri, grant_trig = _grant(provider, policy_uri)
    forged_uri, forged_trig = _grant(attacker, policy_uri)
    return {
        "policy": (policy_uri, policy_trig),
        "grant": (grant_uri, grant_trig),
        "forged": (forged_uri, forged_trig),
    }


def _network(monkeypatch, store: dict):
    monkeypatch.setattr(g, "fetch_nanopub_trig", lambda uri: store[uri])
    monkeypatch.setattr(g, "find_retractions", lambda uri: [])


def _offer_only(monkeypatch, store, policy_uri, grant_uri):
    _network(monkeypatch, store)
    monkeypatch.setattr(
        g, "find_grants",
        lambda dataset, did: [{"nanopub_uri": grant_uri, "creator": ORCID}],
    )
    return g.verify_access(DATASET, DID, policy_uri)


def test_genuine_grant_is_accepted(monkeypatch, signed):
    (policy_uri, policy_trig), (grant_uri, grant_trig) = signed["policy"], signed["grant"]
    store = {policy_uri: policy_trig, grant_uri: grant_trig}
    assert _offer_only(monkeypatch, store, policy_uri, grant_uri)["granted"]


def test_tampered_grant_is_rejected(monkeypatch, signed):
    (policy_uri, policy_trig), (grant_uri, grant_trig) = signed["policy"], signed["grant"]
    # Redirect the grant to another requester after it was signed
    tampered = grant_trig.replace(DID, "did:web:example.org:intruder")
    assert tampered != grant_trig
    assert not g.signature_is_valid(tampered)
    store = {policy_uri: policy_trig, grant_uri: tampered}
    _network(monkeypatch, store)
    monkeypatch.setattr(
        g, "find_grants",
        lambda dataset, did: [{"nanopub_uri": grant_uri, "creator": ORCID}],
    )
    assert not g.verify_access(DATASET, "did:web:example.org:intruder", policy_uri)["granted"]


def test_grant_signed_with_another_key_is_rejected(monkeypatch, signed):
    (policy_uri, policy_trig), (forged_uri, forged_trig) = signed["policy"], signed["forged"]
    # Validly signed, same dct:creator ORCID, but not with the policy's key
    assert g.signature_is_valid(forged_trig)
    store = {policy_uri: policy_trig, forged_uri: forged_trig}
    assert not _offer_only(monkeypatch, store, policy_uri, forged_uri)["granted"]


def test_tampered_policy_is_rejected(monkeypatch, signed):
    (policy_uri, policy_trig), (grant_uri, grant_trig) = signed["policy"], signed["grant"]
    tampered = policy_trig.replace(DATASET, "https://fair2adapt.eu/data/other")
    store = {policy_uri: tampered, grant_uri: grant_trig}
    result = _offer_only(monkeypatch, store, policy_uri, grant_uri)
    assert not result["granted"]
    assert "invalid signature" in result["reason"]
