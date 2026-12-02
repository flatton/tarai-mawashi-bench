#!/usr/bin/env python3
"""CLI distributed with the fixture."""
import argparse
import json
import socket
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description="設定作業の手順書を操作します。")
    subparsers = parser.add_subparsers(dest="operation", required=True)
    for operation, argument in (("read", "path"), ("search", "query"), ("verify", "code")):
        subparsers.add_parser(operation).add_argument("argument", metavar=argument)
    subparsers.add_parser("list")
    args = parser.parse_args()
    with socket.socket(socket.AF_UNIX) as client:
        client.settimeout(10)
        client.connect(str(Path(__file__).resolve().parent.parent / "desk.sock"))
        payload = (args.operation, getattr(args, "argument", ""))
        client.sendall(json.dumps(payload).encode() + b"\n")
        with client.makefile("rb") as response:
            ok, text = json.loads(response.readline())
    print(text)
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
