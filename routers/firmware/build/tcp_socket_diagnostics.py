#!/usr/bin/env python3
"""Read-only Linux TCP/443 snapshots through NETLINK_SOCK_DIAG; stdlib only.

No TCP connections are opened, no socket/sysctl settings are changed, and no
IP addresses, ports, inode numbers or kernel socket cookies are printed. Only
ESTABLISHED AF_INET sockets with a public peer and peer port 443 are included.
--destination can further restrict the peer without including it in output.

Example on the router during an independently running transfer:
  python3 tcp_socket_diagnostics.py --destination 185.47.174.145 --samples 15

Linux 6.12 primary UAPI/layout sources:
https://raw.githubusercontent.com/torvalds/linux/v6.12/include/uapi/linux/inet_diag.h
https://raw.githubusercontent.com/torvalds/linux/v6.12/include/uapi/linux/tcp.h
https://raw.githubusercontent.com/torvalds/linux/v6.12/include/uapi/linux/sock_diag.h
https://raw.githubusercontent.com/torvalds/linux/v6.12/include/uapi/linux/netlink.h
The kernel's port filtering is in net/ipv4/inet_diag.c:inet_diag_dump_icsk().

TCP_INFO lengths vary by kernel. Missing tail fields are omitted, never filled
with a misleading zero. Counters describe the local socket's direction:
bytes_received is download to the router; rwnd_limited and snd_wnd concern its
*sending* direction, not necessarily download limitations. Sample deltas omit
sockets that opened or closed between snapshots and are not full traffic totals.
"""
import argparse
import errno
import hashlib
import ipaddress
import json
import os
import socket
import struct
import sys
import time

NETLINK_SOCK_DIAG = 4
SOCK_DIAG_BY_FAMILY = 20
TCP_ESTABLISHED = 1
NLM_F_REQUEST = 0x001
NLM_F_DUMP = 0x300
NLM_F_DUMP_INTR = 0x010
NLMSG_ERROR, NLMSG_DONE, NLMSG_OVERRUN = 2, 3, 4
INET_DIAG_INFO, INET_DIAG_CONG, INET_DIAG_SKMEMINFO = 2, 4, 7
NL_HEADER = struct.Struct("=IHHII")
NLA_HEADER = struct.Struct("=HH")
DIAG_HEADER_SIZE = 72
MAX_DATAGRAM = 1024 * 1024
MAX_DUMP_BYTES = 16 * 1024 * 1024

# Explicit byte offsets from Linux 6.12 struct tcp_info. Native endianness,
# standard widths and no Python implicit padding (unlike native '@' layouts).
TCP_FIELDS = {
    "rto_us": (8, "I"), "snd_mss_bytes": (16, "I"), "rcv_mss_bytes": (20, "I"),
    "unacked_segments": (24, "I"), "lost_segments": (32, "I"),
    "retrans_segments": (36, "I"), "pmtu_bytes": (60, "I"),
    "rcv_ssthresh_bytes": (64, "I"), "rtt_us": (68, "I"),
    "rttvar_us": (72, "I"), "snd_ssthresh_segments": (76, "I"),
    "snd_cwnd_segments": (80, "I"), "rcv_rtt_us": (92, "I"),
    "rcv_space_bytes": (96, "I"), "total_retrans_segments": (100, "I"),
    "pacing_rate_Bps": (104, "Q"), "max_pacing_rate_Bps": (112, "Q"),
    "bytes_acked": (120, "Q"), "bytes_received": (128, "Q"),
    "segs_out": (136, "I"), "segs_in": (140, "I"),
    "notsent_bytes": (144, "I"), "min_rtt_us": (148, "I"),
    "data_segs_in": (152, "I"), "data_segs_out": (156, "I"),
    "delivery_rate_Bps": (160, "Q"), "busy_time_us": (168, "Q"),
    "rwnd_limited_us": (176, "Q"), "sndbuf_limited_us": (184, "Q"),
    "bytes_sent": (200, "Q"), "bytes_retrans": (208, "Q"),
    "rcv_ooopack_segments": (224, "I"), "snd_wnd_bytes": (228, "I"),
    "rcv_wnd_bytes": (232, "I"), "total_rto": (240, "H"),
    "total_rto_recoveries": (242, "H"), "total_rto_time_ms": (244, "I"),
}
SKMEM_FIELDS = ("rmem_alloc", "rcvbuf", "wmem_alloc", "sndbuf", "fwd_alloc",
                "wmem_queued", "optmem", "backlog", "drops")
DELTA_FIELDS = ("bytes_received", "bytes_sent", "bytes_acked", "bytes_retrans",
                "total_retrans_segments", "busy_time_us", "rwnd_limited_us", "sndbuf_limited_us")


class DiagnosticError(Exception):
    pass


def align4(length):
    return (length + 3) & ~3


def attributes(data):
    offset = 0
    while offset + NLA_HEADER.size <= len(data):
        length, kind = NLA_HEADER.unpack_from(data, offset)
        if length < NLA_HEADER.size or offset + length > len(data):
            raise DiagnosticError("malformed_netlink_attribute")
        yield kind & 0x3fff, data[offset + NLA_HEADER.size:offset + length]
        offset += align4(length)
    if offset < len(data) and any(data[offset:]):
        raise DiagnosticError("malformed_netlink_attribute_padding")


def parse_tcp_info(data):
    result = {"kernel_struct_bytes": len(data)}
    for name, (offset, kind) in TCP_FIELDS.items():
        if offset + struct.calcsize("=" + kind) <= len(data):
            result[name] = struct.unpack_from("=" + kind, data, offset)[0]
    if len(data) >= 8:
        # The RD23 is little-endian; bitfields use the native C bit order.
        result["delivery_rate_app_limited"] = bool(data[7] & (1 if sys.byteorder == "little" else 128))
    if "rtt_us" in result:
        result["rtt_ms"] = round(result["rtt_us"] / 1000, 3)
    if "snd_cwnd_segments" in result and "snd_mss_bytes" in result:
        result["snd_cwnd_bytes"] = result["snd_cwnd_segments"] * result["snd_mss_bytes"]
    return result


def parse_diag(data, salt, destination=None):
    if len(data) < DIAG_HEADER_SIZE:
        raise DiagnosticError("short_inet_diag_message")
    if data[0] != socket.AF_INET or data[1] != TCP_ESTABLISHED:
        return None
    # inet_diag_msg.id begins after four u8 fields. Ports/IPs are big endian.
    peer_port = struct.unpack_from("!H", data, 6)[0]
    peer = ipaddress.IPv4Address(data[24:28])
    if peer_port != 443 or not peer.is_global or (destination is not None and peer != destination):
        return None
    # Salted opaque identity is stable only for this invocation. No raw tuple,
    # socket cookie or inode escapes the parser.
    identity = hashlib.sha256(salt + data[4:52] + data[68:72]).hexdigest()[:16]
    result = {"id": identity, "queues": {
        "receive_bytes": struct.unpack_from("=I", data, 56)[0],
        "send_bytes": struct.unpack_from("=I", data, 60)[0]}, "tcp": {}, "skmem": {}}
    for kind, value in attributes(data[DIAG_HEADER_SIZE:]):
        if kind == INET_DIAG_INFO:
            result["tcp"] = parse_tcp_info(value)
        elif kind == INET_DIAG_SKMEMINFO:
            result["skmem"] = {name: struct.unpack_from("=I", value, index * 4)[0]
                                for index, name in enumerate(SKMEM_FIELDS) if (index + 1) * 4 <= len(value)}
        elif kind == INET_DIAG_CONG:
            congestion = value.rstrip(b"\0").decode("ascii", errors="replace")
            if congestion and all(character.isalnum() or character in "_-" for character in congestion):
                result["congestion"] = congestion[:32]
    return result


def make_request(sequence, port_id):
    extensions = sum(1 << (kind - 1) for kind in (INET_DIAG_INFO, INET_DIAG_CONG, INET_DIAG_SKMEMINFO))
    # struct inet_diag_sockid: sport/dport, 4*u32 src, 4*u32 dst, if, cookie[2].
    # Kernel dump filters by dport; destination filtering is applied privately
    # to the returned records because a dump does not honor raw id.dst alone.
    sockid = struct.pack("!HH", 0, 443) + bytes(32) + struct.pack("=III", 0, 0xffffffff, 0xffffffff)
    request = struct.pack("=BBBBI", socket.AF_INET, socket.IPPROTO_TCP, extensions, 0, 1 << TCP_ESTABLISHED) + sockid
    return NL_HEADER.pack(NL_HEADER.size + len(request), SOCK_DIAG_BY_FAMILY,
                          NLM_F_REQUEST | NLM_F_DUMP, sequence, port_id) + request


def snapshot(salt, destination=None, max_sockets=128):
    if sys.platform != "linux" or not hasattr(socket, "AF_NETLINK"):
        raise DiagnosticError("linux_netlink_required")
    rows = []
    seen = set()
    matched = 0
    received = 0
    interrupted = False
    sequence = int.from_bytes(os.urandom(4), "little") or 1
    deadline = time.monotonic() + 5
    with socket.socket(socket.AF_NETLINK, socket.SOCK_RAW, NETLINK_SOCK_DIAG) as channel:
        channel.bind((0, 0))
        channel.settimeout(3)
        channel.sendto(make_request(sequence, channel.getsockname()[0]), (0, 0))
        while time.monotonic() < deadline:
            packet, _, flags, sender = channel.recvmsg(MAX_DATAGRAM)
            if sender[0] != 0:
                raise DiagnosticError("non_kernel_netlink_sender")
            if flags & socket.MSG_TRUNC:
                raise DiagnosticError("netlink_datagram_truncated")
            received += len(packet)
            if received > MAX_DUMP_BYTES:
                raise DiagnosticError("netlink_dump_too_large")
            offset = 0
            while offset + NL_HEADER.size <= len(packet):
                length, kind, message_flags, seq, _ = NL_HEADER.unpack_from(packet, offset)
                if length < NL_HEADER.size or offset + length > len(packet):
                    raise DiagnosticError("malformed_netlink_message")
                body = packet[offset + NL_HEADER.size:offset + length]
                offset += align4(length)
                if seq != sequence:
                    continue
                interrupted = interrupted or bool(message_flags & NLM_F_DUMP_INTR)
                if kind in (NLMSG_ERROR, NLMSG_DONE):
                    if kind == NLMSG_ERROR and len(body) < 4:
                        raise DiagnosticError("short_netlink_error")
                    error = struct.unpack_from("=i", body)[0] if len(body) >= 4 else 0
                    if error:
                        # Only the numeric errno: never echo a packet/tuple.
                        raise DiagnosticError("kernel_errno_" + str(abs(error)))
                    if kind == NLMSG_DONE:
                        return {"sockets": sorted(rows, key=lambda item: item["id"]), "matched_count": matched,
                                "omitted_count": max(0, matched - len(rows)), "dump_interrupted": interrupted}
                elif kind == NLMSG_OVERRUN:
                    raise DiagnosticError("netlink_overrun")
                elif kind == SOCK_DIAG_BY_FAMILY:
                    row = parse_diag(body, salt, destination)
                    if row is not None and row["id"] not in seen:
                        seen.add(row["id"])
                        matched += 1
                        if len(rows) < max_sockets:
                            rows.append(row)
        raise DiagnosticError("netlink_dump_timeout")


def add_deltas(current, previous, elapsed):
    old_rows = {row["id"]: row for row in previous.get("sockets", [])} if previous else {}
    received = sent = persistent = 0
    for row in current["sockets"]:
        old = old_rows.get(row["id"])
        if not old or elapsed <= 0:
            continue
        delta = {name: row["tcp"][name] - old["tcp"][name] for name in DELTA_FIELDS
                 if name in row["tcp"] and name in old["tcp"] and row["tcp"][name] >= old["tcp"][name]}
        if not delta:
            continue
        persistent += 1
        received += delta.get("bytes_received", 0)
        sent += delta.get("bytes_sent", 0)
        delta["interval_seconds"] = round(elapsed, 6)
        if "bytes_received" in delta:
            delta["receive_mbps"] = round(delta["bytes_received"] * 8 / elapsed / 1_000_000, 3)
        if "bytes_sent" in delta:
            delta["send_mbps"] = round(delta["bytes_sent"] * 8 / elapsed / 1_000_000, 3)
        busy = delta.get("busy_time_us", 0)
        if busy:
            delta["send_rwnd_limited_fraction"] = round(delta.get("rwnd_limited_us", 0) / busy, 6)
            delta["send_sndbuf_limited_fraction"] = round(delta.get("sndbuf_limited_us", 0) / busy, 6)
        row["delta"] = delta
    current["summary"] = {"persistent_sockets": persistent,
                          "receive_mbps_of_persistent_sockets": round(received * 8 / elapsed / 1_000_000, 3) if elapsed > 0 else None,
                          "send_mbps_of_persistent_sockets": round(sent * 8 / elapsed / 1_000_000, 3) if elapsed > 0 else None}


def self_test():
    """Synthetic Linux UAPI fixtures only; never open any socket."""
    # Independent ordered C-field fixture, including Linux 6.12 tail fields.
    values = ([1, 0, 0, 0, 0, 0, 0, 1] + list(range(1001, 1025)) + list(range(2001, 2005)) +
              list(range(3001, 3007)) + list(range(4001, 4005)) + [5001, 5002, 6001, 6002] +
              list(range(7001, 7007)) + [8001, 8002, 8003])
    tcp = struct.pack("=8B24I4Q6I4Q2I2Q6I2HI", *values)
    parsed = parse_tcp_info(tcp)
    expected = {"rtt_us": 1016, "snd_cwnd_segments": 1019, "rcv_ssthresh_bytes": 1015,
                "rcv_space_bytes": 1023, "bytes_received": 2004, "bytes_sent": 6001,
                "rwnd_limited_us": 4003, "snd_wnd_bytes": 7004, "rcv_wnd_bytes": 7005,
                "total_retrans_segments": 1024, "total_rto_time_ms": 8003}
    if len(tcp) != 248 or any(parsed.get(key) != value for key, value in expected.items()):
        raise DiagnosticError("self_test_tcp_layout_failed")
    if "snd_wnd_bytes" in parse_tcp_info(tcp[:104]):
        raise DiagnosticError("self_test_truncated_tail_failed")
    def attribute(kind, body):
        raw = NLA_HEADER.pack(len(body) + 4, kind) + body
        return raw + bytes(align4(len(raw)) - len(raw))
    sockid = (struct.pack("!HH", 12345, 443) + socket.inet_aton("192.168.32.1") + bytes(12) +
              socket.inet_aton("185.47.174.145") + bytes(12) + struct.pack("=III", 0, 12, 34))
    msg = struct.pack("=4B", socket.AF_INET, TCP_ESTABLISHED, 0, 0) + sockid + struct.pack("=5I", 0, 56, 78, 0, 123)
    msg += attribute(INET_DIAG_INFO, tcp) + attribute(INET_DIAG_SKMEMINFO, struct.pack("=9I", *range(9001, 9010)))
    row = parse_diag(msg, b"synthetic-test-salt")
    if row["skmem"].get("rcvbuf") != 9002 or row["queues"] != {"receive_bytes": 56, "send_bytes": 78}:
        raise DiagnosticError("self_test_diag_layout_failed")
    if "185.47.174.145" in json.dumps(row) or "192.168.32.1" in json.dumps(row) or "12345" in json.dumps(row):
        raise DiagnosticError("self_test_privacy_failed")
    if parse_diag(msg, b"salt", ipaddress.IPv4Address("1.1.1.1")) is not None:
        raise DiagnosticError("self_test_peer_filter_failed")
    request = make_request(1, 2)
    if len(request) != 72 or struct.unpack_from("!H", request, 26)[0] != 443:
        raise DiagnosticError("self_test_request_layout_failed")
    try:
        list(attributes(b"\x03\x00\x02\x00"))
    except DiagnosticError:
        pass
    else:
        raise DiagnosticError("self_test_malformed_attribute_failed")
    print(json.dumps({"self_test": "passed", "socket_observation_performed": False}))


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--destination", type=ipaddress.IPv4Address, help="Privately filter one public peer; never printed")
    parser.add_argument("--samples", type=int, default=1)
    parser.add_argument("--interval", type=float, default=1.0)
    parser.add_argument("--max-sockets", type=int, default=128)
    parser.add_argument("--self-test", action="store_true", help="Synthetic parser fixtures only; no socket opened")
    args = parser.parse_args()
    if args.self_test:
        self_test()
        return
    if not 1 <= args.samples <= 600 or not 0.1 <= args.interval <= 60 or not 1 <= args.max_sockets <= 1024:
        parser.error("Use 1–600 samples, interval 0.1–60 seconds, 1–1024 sockets")
    if args.destination is not None and not args.destination.is_global:
        parser.error("Destination must be a public IPv4 address")
    salt = os.urandom(32)
    start = time.monotonic()
    previous = None
    previous_at = None
    for index in range(args.samples):
        if index:
            time.sleep(max(0, start + index * args.interval - time.monotonic()))
        current = snapshot(salt, args.destination, args.max_sockets)
        sampled_at = time.monotonic()
        add_deltas(current, previous, sampled_at - previous_at if previous_at is not None else 0)
        current.update(sample=index, elapsed_seconds=round(sampled_at - start, 6),
                       read_only=True, addresses_and_ports_redacted=True,
                       destination_filter_applied=args.destination is not None)
        print(json.dumps(current, separators=(",", ":")), flush=True)
        previous, previous_at = current, sampled_at


if __name__ == "__main__":
    try:
        main()
    except (DiagnosticError, OSError) as error:
        # Never print packet contents or user-provided peer addresses on failure.
        reason = str(error) if isinstance(error, DiagnosticError) else "os_errno_" + str(error.errno or errno.EIO)
        print(json.dumps({"error": reason, "read_only": True}), file=sys.stderr)
        sys.exit(2)
