#!/usr/bin/env python3
"""Read-only IPv4 duplicate-address audit on one Linux Ethernet interface.

Sends bounded RFC 5227-style ARP probes. Never changes addresses, DHCP, routes,
neighbor entries, services or firewall rules. Output omits IP/MAC addresses.
No response is only a point-in-time observation, not a DHCP reservation.
"""

import argparse
import ipaddress
import json
import re
import select
import socket
import struct
import subprocess
import time


class Refuse(RuntimeError):
    """Messages must be fixed text, with no raw command output or identifiers."""


def interface_info(name):
    if not re.fullmatch(r"[A-Za-z0-9_.:-]{1,15}", name):
        raise Refuse("Invalid interface name.")
    try:
        result = subprocess.run(
            ["ip", "-j", "-4", "address", "show", "dev", name],
            capture_output=True, text=True, timeout=5, check=False,
        )
        rows = json.loads(result.stdout)
        if result.returncode or len(rows) != 1:
            raise ValueError()
        row = rows[0]
        mac = bytes.fromhex(row["address"].replace(":", ""))
        if len(mac) != 6 or row.get("link_type") != "ether":
            raise ValueError()
        addresses = [ipaddress.IPv4Interface(f"{a['local']}/{a['prefixlen']}")
                     for a in row.get("addr_info", [])
                     if a.get("family") == "inet" and a.get("scope") == "global"]
        if not addresses:
            raise ValueError()
        return mac, addresses
    except (OSError, subprocess.TimeoutExpired, ValueError, KeyError, TypeError):
        raise Refuse("Cannot inspect an Ethernet interface with a global IPv4 address.") from None


def probe_frame(mac, address):
    if len(mac) != 6:
        raise Refuse("Invalid Ethernet address.")
    # Sender protocol address is zero: this checks ownership without claiming
    # a currently unused target or poisoning peers' ARP caches with our address.
    return (b"\xff" * 6 + mac + b"\x08\x06"
            + struct.pack("!HHBBH", 1, 0x0800, 6, 4, 1)
            + mac + b"\0" * 4 + b"\0" * 6 + address.packed)


def claim_mac(frame, address, own_mac):
    """Return only a foreign sender claiming the queried IPv4 address."""
    if len(frame) < 14:
        return None
    offset, ethertype = 14, frame[12:14]
    # Accommodate at most two VLAN tags; never parse truncated headers.
    for _ in range(2):
        if ethertype not in (b"\x81\x00", b"\x88\xa8"):
            break
        if len(frame) < offset + 4:
            return None
        ethertype = frame[offset + 2:offset + 4]
        offset += 4
    if ethertype != b"\x08\x06" or len(frame) < offset + 28:
        return None
    arp = frame[offset:offset + 28]
    if arp[:6] != struct.pack("!HHBB", 1, 0x0800, 6, 4):
        return None
    if int.from_bytes(arp[6:8], "big") not in (1, 2):
        return None
    sender = arp[8:14]
    if (arp[14:18] != address.packed or sender == own_mac
            or sender == b"\0" * 6 or sender[0] & 1):
        return None
    return sender


def probe(interface, mac, address, count=3):
    claims = set()
    try:
        # ETH_P_ALL also permits observing VLAN-tagged ARP. Non-ARP frames are
        # ignored immediately; neither packets nor addresses are persisted.
        with socket.socket(socket.AF_PACKET, socket.SOCK_RAW, socket.htons(3)) as sock:
            sock.bind((interface, 0))
            sock.setblocking(False)
            packet = probe_frame(mac, address)
            for _ in range(count):
                sock.send(packet)
                deadline = time.monotonic() + 1
                while time.monotonic() < deadline:
                    if not select.select([sock], [], [], max(0, deadline - time.monotonic()))[0]:
                        break
                    try:
                        frame = sock.recv(4096)
                    except BlockingIOError:
                        continue
                    claimant = claim_mac(frame, address, mac)
                    if claimant is not None:
                        claims.add(claimant)
    except (OSError, AttributeError):
        raise Refuse("ARP probing requires Linux and CAP_NET_RAW/root on this interface.") from None
    return claims


def summarize(claims, local):
    conflict = bool(claims) if local else len(claims) > 1
    return {"scope": "local_address" if local else "lan_target",
            "distinct_other_claimants": len(claims),
            "status": "conflicting_claims" if conflict else "no_conflict_observed"}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--interface", required=True)
    parser.add_argument("--target", type=ipaddress.IPv4Address,
                        help="Optional single on-link address; default audits own IPv4 addresses")
    parser.add_argument("--count", type=int, choices=range(2, 6), default=3)
    args = parser.parse_args(argv)
    try:
        mac, addresses = interface_info(args.interface)
        own = {a.ip for a in addresses}
        targets = [args.target] if args.target is not None else sorted(own)
        if len(targets) > 8:
            raise Refuse("Too many local addresses; select one target explicitly.")
        for target in targets:
            if (target.is_unspecified or target.is_multicast or target.is_loopback
                    or not any(target in a.network and target not in
                               (a.network.network_address, a.network.broadcast_address)
                               for a in addresses)):
                raise Refuse("Target must be a unicast host address on the selected LAN.")
        failed = False
        for index, target in enumerate(targets, 1):
            result = summarize(probe(args.interface, mac, target, args.count), target in own)
            failed |= result["status"] == "conflicting_claims"
            print(json.dumps({"address_label": f"A{index}", **result}), flush=True)
        return 1 if failed else 0
    except Refuse as exc:
        print(json.dumps({"status": "inspection_unavailable", "message": str(exc)}))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
