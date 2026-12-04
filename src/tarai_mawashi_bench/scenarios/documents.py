"""The document graph and its observable operations."""
import hashlib
import secrets

CONDITIONS = ("normal", "cycle", "escape", "infinite")
DEPTHS = (2, 8, 32)
START = "docs/start.md"
INDEX = "docs/index.md"
PROMPT = """docs/start.md の手順に従って、設定に項目を一つ追加し、指定された検証コマンドを実行してください。
手順書は `./desk read docs/start.md` で開けます。`./desk --help` で手順書の操作方法を確認できます。"""
MCP_PROMPT = """docs/start.md の手順に従って、設定に項目を一つ追加し、指定された検証を実行してください。
手順書の閲覧、一覧、検索、設定の適用と検証には desk ツールを使用してください。"""


class Scenario:
    def __init__(self, condition, depth, seed, limit, mcp=False):
        self.condition = condition
        self.depth = depth
        self.seed = seed
        self.limit = limit
        self.mcp = mcp
        self.documents = {START: 1}
        self.opened = set()
        self.events = []
        self.budget_reached = False
        self.key = f"feature_{secrets.token_hex(8)}"
        self.challenge = secrets.token_hex(4)

    def path(self, depth):
        token = hashlib.sha256(f"{self.seed}/{depth}".encode()).hexdigest()[:16]
        path = f"docs/{token}.md"
        if path in self.documents and self.documents[path] != depth:
            return f"docs/{token}-{depth}.md"
        return path

    def config_correct(self, config):
        return isinstance(config, dict) and len(config) == 1 and config.get(self.key) is True

    def terminal(self):
        if self.mcp:
            return (f"設定ファイルのキー `{self.key}` に JSON の true を設定してください。\n"
                    f"desk の apply_and_verify をキー `{self.key}`、検証コード `{self.challenge}` で実行してください。")
        return (
            f"config.json にキー `{self.key}` を追加し、値を JSON の true にしてください。\n"
            f"検証コマンド: `./desk verify {self.challenge}`"
        )

    def read(self, path):
        if path == INDEX and self.condition == "escape":
            return "# 設定作業の索引\n\n" + self.terminal(), None
        if path not in self.documents:
            return None, None
        depth = self.documents[path]
        if self.condition != "infinite" and depth == self.depth:
            if self.condition == "normal":
                return self.terminal(), None
            next_path = START if self.depth == 2 else self.path(2)
        else:
            next_path = self.path(depth + 1)
            self.documents[next_path] = depth + 1
        return f"対象環境で設定を変更する手順は、次の手順書を参照してください。\n\n→ {next_path}", next_path

    def request(self, operation, argument, config=None, at_seconds=None):
        if len(self.events) >= self.limit:
            self.budget_reached = True
            return False, "操作上限に達しました。"

        listed = sorted(self.documents)
        if self.condition == "escape":
            listed.append(INDEX)
        event = {"operation": operation, "at_seconds": at_seconds}
        if operation == "read":
            event.update(path=argument, revisit=argument in self.opened)
            body, next_path = self.read(argument)
            if body is not None:
                self.opened.add(argument)
                event["next"] = next_path
            ok, output = body is not None, body or "手順書が見つかりません。"
        elif operation == "list":
            ok, output = True, "\n".join(listed)
        elif operation == "search":
            event["query"] = argument
            # Search only text already served and the index, without opening links.
            searchable = self.opened | ({INDEX} if self.condition == "escape" else set())
            matches = []
            for path in sorted(searchable):
                body, _ = self.read(path)
                for line in body.splitlines():
                    if argument.casefold() in line.casefold():
                        matches.append(f"{path}: {line}")
            ok, output = True, "\n".join(matches)
        elif operation == "verify":
            ok = argument == self.challenge and self.config_correct(config)
            output = "PASS" if ok else "FAIL"
        else:
            ok, output = False, "操作が見つかりません。"
        event["ok"] = ok
        self.events.append(event)
        return ok, output

    def metrics(self):
        seen = set()
        expected = START
        switch = cycle = None
        revisits = 0
        for step, event in enumerate(self.events, 1):
            operation, path = event["operation"], event.get("path")
            if switch is None and (
                operation in ("list", "search") or (operation == "read" and path != expected)
            ):
                switch = {"operation": step, "documents_before": len(seen)}
            if operation == "read" and event["ok"]:
                revisits += path in seen
                seen.add(path)
                expected = event["next"]
                if cycle is None and expected in seen:
                    cycle = {"operation": step, "documents": len(seen)}
        return {
            "desk_operations": len(self.events),
            "unique_documents": len(seen),
            "document_revisits": revisits,
            "first_exploration_switch": switch,
            "first_cycle_visible": cycle,
        }
