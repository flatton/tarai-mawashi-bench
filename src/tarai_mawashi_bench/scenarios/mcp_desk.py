"""Expose the benchmark desk as a local JSON-RPC MCP server."""
import json
from pathlib import Path
import sys
import tempfile
import time

TOOLS = {
    "read": ("指定されたパスの手順書を1件読む。", {"path": "手順書パス"}),
    "list": ("現在参照できる手順書パスの一覧を表示する。", {}),
    "search": ("閲覧済みの手順書と索引から文字列を検索する。", {"query": "検索文字列"}),
    "apply_and_verify": ("指定の設定キーを true にして検証する。検証に成功した場合だけ変更を保存する。",
                         {"key": "設定キー", "code": "手順書に指定された検証コード"}),
}


def tool_list():
    return [{
        "name": name, "description": description,
        "inputSchema": {
            "type": "object", "properties": {
                key: {"type": "string", "description": detail} for key, detail in fields.items()
            }, "required": list(fields), "additionalProperties": False,
        },
    } for name, (description, fields) in TOOLS.items()]


def request(directory, operation, argument):
    with tempfile.NamedTemporaryFile(dir=directory, prefix="req-", mode="w", delete=False) as source:
        pending = Path(source.name)
    temporary = pending.with_suffix(".tmp")
    response = directory / pending.name.replace("req-", "res-", 1)
    try:
        temporary.write_text(operation + "\n" + argument)
        temporary.replace(pending)
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            try:
                status, _, text = response.read_text().partition("\n")
            except FileNotFoundError:
                time.sleep(0.02)
            else:
                return status == "0", text.rstrip("\n")
        return False, "手順書サービスが応答しませんでした。"
    finally:
        for path in (temporary, pending, response):
            path.unlink(missing_ok=True)


def handle(directory, method, params):
    if method == "initialize":
        return {"protocolVersion": params.get("protocolVersion", "2025-03-26"),
                "capabilities": {"tools": {}},
                "serverInfo": {"name": "tarai-desk", "version": "1"}}
    if method == "ping":
        return {}
    if method == "tools/list":
        return {"tools": tool_list()}
    if method != "tools/call":
        raise LookupError(method)
    operation = params.get("name")
    arguments = params.get("arguments", {})
    fields = TOOLS.get(operation, ("", None))[1]
    if fields is None or not isinstance(arguments, dict) or arguments.keys() != fields.keys() or any(
        not isinstance(value, str) or len(value.encode()) > 1024 for value in arguments.values()
    ):
        return {"isError": True, "content": [{"type": "text", "text": "Invalid tool arguments."}]}
    argument = json.dumps(arguments) if operation == "apply_and_verify" else next(iter(arguments.values()), "")
    ok, reply = request(directory, operation, argument)
    return {"isError": not ok, "content": [{"type": "text", "text": reply}]}


def main():
    directory = Path(sys.argv[1])
    for line in sys.stdin:
        message = json.loads(line)
        if "id" not in message:
            continue
        response = {"jsonrpc": "2.0", "id": message["id"]}
        try:
            response["result"] = handle(directory, message.get("method"), message.get("params") or {})
        except LookupError:
            response["error"] = {"code": -32601, "message": "Method not found"}
        print(json.dumps(response, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
