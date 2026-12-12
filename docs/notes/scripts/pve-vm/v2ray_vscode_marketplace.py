#!/usr/bin/env python3
"""Inspect a V2Ray HTTP 11119 config or write a private candidate for validation.

An exact-domain rule sends VS Code's Marketplace and the Codex package hosts
to an independent HTTP outbound on 127.0.0.1:11111. The default outbound and
its transport relay can be managed separately with v2ray_11119_route.py.
"""
import argparse
import copy
import json
import os
from pathlib import Path


TAG = "vscode-marketplace-http-11111"
DOMAINS = (
    "full:marketplace.visualstudio.com",
    "full:openai.gallery.vsassets.io",
    "full:openai.gallerycdn.vsassets.io",
)


def contains_tag(value):
    if isinstance(value, dict):
        return any(contains_tag(item) for item in value.values())
    if isinstance(value, list):
        return any(contains_tag(item) for item in value)
    return value == TAG


def transform(config, action):
    """Return candidate, on-disk enabled state and rule scope. Never mutate input."""
    if action not in ("status", "enable", "disable"):
        raise ValueError("Unknown route action.")
    result = copy.deepcopy(config)
    inbounds = result["inbounds"]
    matching = [item for item in inbounds if item.get("port") == 11119 and item.get("protocol") == "http"]
    if len(matching) != 1:
        raise ValueError("Expected exactly one HTTP inbound on port 11119.")
    tag = matching[0].get("tag")
    rule = {"type": "field", "domain": list(DOMAINS), "outboundTag": TAG}
    scope = "all inbounds of this instance (HTTP 11119 is untagged)"
    if tag:
        if sum(item.get("tag") == tag for item in inbounds) != 1:
            raise ValueError("The HTTP 11119 inbound tag is ambiguous.")
        rule["inboundTag"] = [tag]
        scope = "tagged HTTP 11119 inbound only"

    outbounds = result["outbounds"]
    if not outbounds:
        raise ValueError("Expected an existing default outbound.")
    outbound = {"tag": TAG, "protocol": "http",
                "settings": {"servers": [{"address": "127.0.0.1", "port": 11111}]}}
    routing = result.get("routing", {})
    rules = routing.get("rules", [])
    owned = [item for item in outbounds if item.get("tag") == TAG]
    routes = [item for item in rules if item.get("outboundTag") == TAG]
    enabled = bool(owned or routes)
    # Prefix selectors can include a new outbound even without naming it exactly.
    selectors = [balancer.get("selector", []) for balancer in routing.get("balancers", [])]
    for name in ("observatory", "burstObservatory"):
        selectors.append(result.get(name, {}).get("subjectSelector", []))
    if any(TAG.startswith(prefix) for selector in selectors for prefix in selector):
        raise ValueError("An existing selector matches the reserved outbound tag.")
    if enabled:
        if owned != [outbound] or routes != [rule] or outbounds[0] is owned[0]:
            raise ValueError("Reserved entries conflict with the expected Marketplace route.")
        if rules[0] is not routes[0] and action != "disable":
            raise ValueError("The Marketplace rule has lost priority. Review or disable it first.")
        # Check for references left behind by a removal before changing anything.
        outbounds.remove(owned[0])
        rules.remove(routes[0])
    if contains_tag(result):
        raise ValueError("Another setting references the reserved Marketplace outbound tag.")
    if (enabled and action != "disable") or (not enabled and action != "enable"):
        return config, enabled, scope
    if action == "enable":
        result.setdefault("routing", {}).setdefault("rules", []).insert(0, rule)
        outbounds.append(outbound)
    return result, enabled, scope


def unique_keys(items):
    result = dict(items)
    if len(result) != len(items):
        raise ValueError("Duplicate JSON keys in the input config.")
    return result


def write_private(path, data):
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(fd, "wb") as output:
            output.write(data)
            output.flush()
            os.fsync(output.fileno())
    except BaseException:
        path.unlink()
        raise


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("status", "enable", "disable"))
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--output", type=Path, help="new private candidate file, never overwritten")
    args = parser.parse_args()
    if (args.action == "status") != (args.output is None):
        parser.error("enable/disable require --output, status takes only --config")
    try:
        raw = args.config.read_bytes()
        config = json.loads(raw, object_pairs_hook=unique_keys)
        candidate, enabled, scope = transform(config, args.action)
        print(f"On-disk Marketplace route: {'enabled' if enabled else 'disabled'}. Scope: {scope}.")
        if args.output is not None:
            data = raw if candidate is config else (json.dumps(candidate, ensure_ascii=False, indent=2) + "\n").encode()
            write_private(args.output, data)
            print("Candidate saved." if candidate is not config else "Already in requested state; candidate is identical.")
    except (ValueError, KeyError, TypeError, AttributeError, OSError) as error:
        # Never print a private config value or a parser excerpt on malformed input.
        message = str(error) if type(error) is ValueError else type(error).__name__
        parser.exit(1, f"Route action failed: {message}\n")


if __name__ == "__main__":
    main()
