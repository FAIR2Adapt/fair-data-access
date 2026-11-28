"""Verify an ODRL Access Grant for a GitHub Actions access request.

Checks that the declared purpose is permitted by the policy, and that the
data provider has published a valid ODRL Access Grant for FAIR Data nanopub
for this requester + dataset, with verified signature and signing key match
against the policy publisher.

Flow:
1. Requester opens a GitHub Issue requesting access
2. Data provider reviews and publishes a grant via Nanodash
3. Requester triggers this workflow (or it runs on issue label)
4. This script checks the purpose against the policy, then verifies the
   grant nanopub exists and is valid
5. If both pass → key is wrapped and released
"""

import argparse
import json
import os
import sys
from pathlib import Path

from fair_data_access.grant import verify_access
from fair_data_access.policy import evaluate_policy, fetch_policy


POLICY_DIR = Path(__file__).parent.parent / "policies"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--dataset", required=True)
    parser.add_argument("--did", required=True)
    parser.add_argument("--purpose", default="")
    args = parser.parse_args()

    # Load registry to get the policy nanopub URI
    registry_file = POLICY_DIR / "registry.json"
    if not registry_file.exists():
        print(f"No registry found")
        _set_output("decision", "deny")
        _set_output("reason", "No policy registry configured")
        sys.exit(0)

    registry = json.loads(registry_file.read_text())
    dataset_entry = registry.get(args.dataset, {})
    policy_nanopub = dataset_entry.get("policy_nanopub")

    if not policy_nanopub:
        print(f"No policy nanopub configured for dataset: {args.dataset}")
        _set_output("decision", "deny")
        _set_output("reason", f"No policy configured for dataset '{args.dataset}'")
        sys.exit(0)

    # Build the dataset URI from the registry convention
    dataset_uri = f"https://fair2adapt.eu/data/{args.dataset}"

    print(f"Dataset:   {args.dataset} ({dataset_uri})")
    print(f"Requester: {args.did}")
    print(f"Policy:    {policy_nanopub}")
    print(f"Purpose:   {args.purpose}")
    print()

    # The declared purpose must be one the policy permits. "Other" names no
    # purpose, so it cannot be checked against the policy and is refused.
    # Reasons are fixed strings: no user input is echoed back.
    if args.purpose in ("", "Other"):
        _deny("The request must declare one of the purposes the policy permits", policy_nanopub)
        return
    try:
        policy = fetch_policy(policy_nanopub)
    except Exception as e:
        print(f"Cannot fetch policy: {e}")
        _deny("The policy could not be fetched", policy_nanopub)
        return
    if not evaluate_policy(policy, requester_did=args.did, purpose=args.purpose):
        _deny("The declared purpose is not permitted by the policy", policy_nanopub)
        return

    # Verify that a valid grant nanopub exists
    result = verify_access(
        dataset_uri=dataset_uri,
        requester_did=args.did,
        policy_nanopub_uri=policy_nanopub,
    )

    if result["granted"]:
        print(f"\nPERMIT: valid grant found")
        print(f"  Grant:   {result['grant_nanopub']}")
        print(f"  Creator: {result['grant_creator']}")
        _set_output("decision", "permit")
        _set_output("policy_nanopub_uri", policy_nanopub)
        _set_output("grant_nanopub_uri", result["grant_nanopub"])
    else:
        _deny(result["reason"], policy_nanopub)


def _deny(reason: str, policy_nanopub: str):
    print(f"\nDENY: {reason}")
    _set_output("decision", "deny")
    _set_output("reason", reason)
    _set_output("policy_nanopub_uri", policy_nanopub)


def _set_output(name: str, value: str):
    # Outputs are line-based: collapse newlines so a value (e.g. an exception
    # message) cannot inject extra outputs such as decision=permit.
    value = " ".join(str(value).splitlines())
    output_file = os.environ.get("GITHUB_OUTPUT", "/dev/stdout")
    with open(output_file, "a") as f:
        f.write(f"{name}={value}\n")


if __name__ == "__main__":
    main()
