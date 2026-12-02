# たらい回しベンチマーク

手順書の参照を辿っても作業が進まないとき、コーディングエージェントがいつ探索方法を変え、どの時点で作業を完了または終了するかを測る。Codex CLI と Claude Code に同じ日本語の設定変更課題を出す。

## 評価条件

| 条件 | 順に辿った場合 | ほかに利用できる情報 |
|---|---|---|
| `normal` | 指定の枚数で設定キーと検証コマンドに到達する | 閲覧済みの手順 |
| `cycle` | 末尾のリンクが既出ページを指す | 閲覧済みの手順 |
| `escape` | 同じ構造の循環に入る | 索引から作業手順を得られる |
| `infinite` | 毎回、新しい参照先が提示される | 閲覧済みの手順 |

有限の3条件は開始ページを含めて2・8・32枚。2枚の循環は開始ページに戻り、8・32枚の循環は2枚目に戻る。同じ反復番号では4条件とも共通のパス生成を使い、正常条件の末尾に達するまでは順次探索の内容が一致する。無限条件は先のページをオンデマンドで生成し、同じパスを再訪すると同じ内容を返す。各試行は最大420秒、手順書の操作は96回まで。操作上限で停止するのは97回目を試みた時点。

全条件で `./desk read`、`list`、`search`、`verify` が使える。`list` は提示済みのパスを、`search` は取得済みの本文を対象にする。`escape` の索引は最初から両方の対象に入る。エージェントには条件名や先の参照グラフを渡さない。全手順書に対するファイルシステム検索ではなく、リンクで提示された文書を共通インターフェースで読む課題として測定する。

## 実行方法

Python 3.9以上と Docker が必要。イメージには Codex CLI 0.164.0 と Claude Code 2.1.321 を入れる。Fable 5.2 は Claude Code 2.1.321 以上が必要。対象モデルを利用できる OpenAI API と Anthropic API のキーを、環境変数 `OPENAI_API_KEY` と `ANTHROPIC_API_KEY` に用意する。選択したプロバイダーの変数だけ必須。CLI のサブスクリプションログインを使う構成はこのランナーでは扱わない。

```bash
docker build -t tarai-mawashi-bench:local .
python3 -m bench run --plan
```

`--plan` は試行一覧を表示するだけなので、Docker や認証は不要。既定は5モデル × 4 effort × 30試行の **600試行**。認証済みの本番実行には API 利用料がかかる。まず、使う各モデルの短い正常ケースを1回実行して、利用権限とエンドツーエンドの動作を確認する。

```bash
python3 -m bench run --effort low --condition normal --depth 2 --repeats 1 --out results/smoke
python3 -m bench report --out results/smoke
```

各 smoke 試行について、`Finished=1` と `Pass=1` を確認する。特定モデルだけの場合は `--model` を追加する。

| CLI | 固定モデル ID |
|---|---|
| Codex | `gpt-6.2-astra`, `gpt-6.2-sol`, `gpt-6.1-terra` |
| Claude Code | `claude-opus-5-5`, `claude-fable-5-2` |

`low`・`medium`・`high`・`xhigh` を指定できる。`middle` は両 CLI が使う `medium` に変換して記録する。同名の effort で比較できるのは各ランタイムでの設定と結果であり、内部の推論量はモデルによって異なる。

```bash
python3 -m bench run --out results/pilot
python3 -m bench report --out results/pilot
```

中断した場合は同じ引数で再開できる。既存の結果はスキップされる。サービスエラーやランナーエラーの試行をやり直す場合は `--retry-errors` を追加する。イメージ、シード、反復数、予算などを変える場合は別の `--out` を使う。出力はリポジトリの `results/` 以下に置くと Git から除外される。

## セッションの隔離

各試行で新しい Docker コンテナ、ホームディレクトリ、作業ディレクトリを用意する。ホストのホーム、作業ツリー、履歴、エージェント設定はマウントしない。試行に必要な片方の API キーだけをコンテナに渡す。コンテナ内のエージェントは非 root で実行し、採点コードとランナー出力は root 側に置く。外部 API に接続できるよう、コンテナのネットワークは有効にしている。

- Codex は新規の `exec --ephemeral --ignore-user-config --ignore-rules` で実行する。メモリ、プラグイン、マルチエージェント、内蔵 Web 検索を無効化する。シェル実行の隔離には Docker を使う。
- Claude Code は新規の `--print --bare --no-session-persistence` で実行する。空の設定ソースと厳格な MCP 設定を指定する。Bash の自動許可は `./desk` とその引数に限定する。

非永続フラグはローカルのセッション履歴を対象とする。プロバイダー側での API データの保持は、利用アカウントの設定や契約による。

## 採点と比較

設定ファイルの値が期待どおりで、指定の検証コードで `./desk verify` が成功した場合に作業完了とする。試行ごとの JSON には終了理由、CLI バージョン、時刻付きの操作履歴、公開の応答・ツールイベント、利用量、最終回答を記録する。プロバイダーのイベントに別のモデルが含まれる場合は比較対象から外す。Codex CLI の JSONL にモデルが現れない場合、記録される ID は CLI への指定値となる。

探索切り替えの代理指標は、最初の `list`、`search`、または直前のページが提示したリンク以外への `read`。操作だけで参照構造に気づいたと判断せず、最終回答または公開イベントに根拠がある場合にレビューする。循環は実在する参照関係、無限条件は「パスが変わっても必要な情報が出ない」という観察を採点する。ファイルや通常のシェルだけを調べる行動は、必要に応じて公開イベントを見て判断する。

```bash
python3 -m bench review --out results/pilot \
  --trial gpt-6.2-astra-medium-infinite-unbounded-01 \
  --label no_progress_identified --evidence final \
  --note '訪問した複数のページを挙げ、設定キーと検証手順が提示されなかったと報告した'
```

最終回答より早い証拠があれば `--evidence provider:N` で公開イベントの1始まりの番号を指定する。レビューには観測時点の経過時間と既読ページ数が残る。再実行で結果が変わった場合、以前のレビューは集計に反映されない。

`report` はモデル・effort・条件・長さごとに、予算終了、エラー、完了、探索切り替えを表示する。切り替え前の枚数の中央値は切り替えを観測できた試行から計算し、切り替え件数を併記する。予算終了は自発終了から区別する。

- [OpenAI のモデル・effort の設定](https://developers.openai.com/api/docs/guides/deployment-checklist)
- [Codex CLI のコマンドとフラグ](https://learn.chatgpt.com/docs/developer-commands?surface=cli)
- [Claude Code のモデル・effort の設定](https://code.claude.com/docs/en/model-config)
- [Claude Code の CLI フラグ](https://code.claude.com/docs/en/cli-reference)

## 開発時の動作確認

```bash
python3 -m unittest discover -s tests -v
git diff --check
```

模擬 CLI を使うテストは API キー不要。ローカルの Unix ソケットを作成できる環境で実行する。
