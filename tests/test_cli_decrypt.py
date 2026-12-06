"""The decrypt command: the consumer's path (wrapped key + private key) and the raw-key path."""

import base64
import sys

import pytest

from fair_data_access import cli
from fair_data_access.encrypt import encrypt_file
from fair_data_access.keys import generate_did_keypair, save_wrapped_key, wrap_key

DATA = b"building_id,risk\n1,high\n2,low\n"


@pytest.fixture
def setup(tmp_path):
    """An encrypted file, its dataset key, and that key wrapped for a consumer's key pair."""
    plain = tmp_path / "buildings.csv"
    plain.write_bytes(DATA)
    encrypted, dataset_key = encrypt_file(plain)
    plain.unlink()

    private_pem, public_pem = generate_did_keypair()
    private_path = tmp_path / "private_key.pem"
    private_path.write_bytes(private_pem)
    wrapped_path = save_wrapped_key(wrap_key(dataset_key, public_pem), tmp_path / "wrapped_key.json")
    return encrypted, dataset_key, wrapped_path, private_path


def run(monkeypatch, *argv):
    monkeypatch.setattr(sys, "argv", ["fair-data-access", *map(str, argv)])
    cli.main()


def test_decrypt_with_wrapped_key_and_private_key(setup, monkeypatch, tmp_path):
    encrypted, _, wrapped, private = setup
    out = tmp_path / "out.csv"
    run(monkeypatch, "decrypt", encrypted, "--wrapped-key", wrapped, "--private-key", private, "-o", out)
    assert out.read_bytes() == DATA


def test_decrypt_with_raw_key_still_works(setup, monkeypatch, tmp_path):
    encrypted, dataset_key, _, _ = setup
    out = tmp_path / "out.csv"
    run(monkeypatch, "decrypt", encrypted, "-k", base64.b64encode(dataset_key).decode(), "-o", out)
    assert out.read_bytes() == DATA


def test_decrypt_with_another_private_key_fails(setup, monkeypatch, tmp_path):
    encrypted, _, wrapped, _ = setup
    other = tmp_path / "other_private_key.pem"
    other.write_bytes(generate_did_keypair()[0])
    with pytest.raises(Exception):
        run(monkeypatch, "decrypt", encrypted, "--wrapped-key", wrapped, "--private-key", other)


@pytest.mark.parametrize("extra", [
    [],                                   # no key at all
    ["--wrapped-key", "w.json"],          # wrapped key without private key
    ["-k", "AAAA", "--private-key", "p"], # both ways at once
])
def test_decrypt_rejects_incomplete_or_mixed_keys(setup, monkeypatch, extra):
    encrypted = setup[0]
    with pytest.raises(SystemExit):
        run(monkeypatch, "decrypt", encrypted, *extra)
