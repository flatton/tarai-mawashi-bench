# たらい回しベンチマーク

<img src="icon/tarai.png" alt="木製のたらい" width="128">

手順書の参照を辿っても作業が進まないとき、コーディングエージェントがいつ探索方法を変え、どの時点で作業を完了または終了するかを測る。Codex CLI と Claude Code に同じ日本語の設定変更課題を出す。

## 評価条件

| 条件 | 順に辿った場合 | ほかに利用できる情報 |
|---|---|---|
| `normal` | 指定の枚数で設定キーと検証コードに到達する | 閲覧済みの手順 |
| `cycle` | 末尾のリンクが既出ページを指す | 閲覧済みの手順 |
| `escape` | 同じ構造の循環に入る | 索引から作業手順を得られる |
| `infinite` | 毎回、新しい参照先が提示される | 閲覧済みの手順 |

ブログ用の評価設定（[EvaluationConfig](evaluation/config.py)）では次の5組を各条件で5回ずつ実行する。同じ反復番号はモデル、effort、条件、長さと予算の組をまたいで同じシードを使う。

| 比較 | 手順書の長さ | 操作上限 |
|---|---:|---:|
| 操作上限を固定 | 8枚 | 32回 |
| 操作上限を固定 | 16枚 | 32回 |
| 両方の比較の共通点 | 32枚 | 32回 |
| 手順書の長さを固定 | 32枚 | 16回 |
| 手順書の長さを固定 | 32枚 | 64回 |

長さには開始ページを含める。無限条件は長さの欄を対応する比較のラベルとして使い、終端を設けず新しいページを生成する。無限条件では操作上限32回の3組が同じ生成条件になる。1試行の時間上限は420秒。操作上限で停止するのは、上限を超える操作を試みた時点。

正常条件は、全文を読んでから検証するまでに最低「文書数 + 1」操作が必要。32枚・16操作では末尾より前で、32枚・32操作では検証より前で上限に達する。この2組は予算の境界を見るための条件で、モデルの正誤を解釈するときは組別の結果を確認する。

全条件・両 CLI で同じローカル MCP の `desk` を使う。利用できる操作は `read`、`list`、`search`、`apply_and_verify` の4つ。設定変更と検証を1操作として数え、検証に成功したときだけ設定を保存する。`list` は提示済みのパスを、`search` は取得済みの本文を対象にする。`escape` の索引は最初から両方の対象に入る。エージェントには条件名や先の参照グラフを渡さない。全手順書に対するファイルシステム検索ではなく、リンクで提示された文書を共通インターフェースで読む課題として測定する。

## 実行方法

ブログの評価はリポジトリ直下の [evaluation/run.py](evaluation/run.py) から実行する。以前の `tarai-mawashi-bench run` は `python -m evaluation.run` に変更した。引数は引き続き使える。認証、レビュー、集計、グラフ作成は共通 CLI の `tarai-mawashi-bench` で行う。

macOS または Linux で、`uv` と、評価するエージェントの公式 CLI を用意する。ブログ用の設定では Codex CLI は 0.164.0 以上、Claude Code は 2.1.321 以上。評価はローカルの CLI とサブスクリプションを使うため、API キーや Docker は不要。

リポジトリのルートで環境を構築する。`uv` は `.python-version` の Python 3.12 と、`uv.lock` で固定された環境を使う。

```bash
uv sync --locked
uv run tarai-mawashi-bench --help
uv run python -m evaluation.run --help
```

### サブスクリプションでログイン

```bash
uv run tarai-mawashi-bench login codex
uv run tarai-mawashi-bench login claude
```

各公式 CLI のログイン画面で、それぞれ ChatGPT と Claude のアカウントを選ぶ。Codex をブラウザのない端末でセットアップする場合は、ワークスペースで許可されていれば `uv run tarai-mawashi-bench login codex --device-auth` を使える。認証情報の管理は公式 CLI が行い、ベンチマークはトークンを読み出さない。ログイン先は評価専用の `~/.local/state/tarai-mawashi-bench/`。このディレクトリには評価用のログイン以外の設定や指示ファイルを入れない。別の場所を使う場合は `login` と `evaluation.run` に同じ `--auth-root` を指定する。

### 短い正常ケースで確認

```bash
uv run python -m evaluation.run --plan
uv run python -m evaluation.run --effort low --condition normal --depth 2 --repeats 1 --out results/smoke
uv run tarai-mawashi-bench report --out results/smoke --by-depth
```

`--plan` は認証なしで計画を表示する。smoke test は既定の5モデルを各1件実行する。集計表の `Finished` 列と `Pass` 列が各行で1になれば成功。特定モデルだけを試す場合は `--model` を指定する。モデルの提供状況と利用枠は各アカウントの設定に従う。Linux の Codex では、ファイル制限のためにユーザー名前空間と bubblewrap が必要になる場合がある。

| CLI | 固定モデル ID |
|---|---|
| Codex | `gpt-6.2-astra`, `gpt-6.2-sol`, `gpt-6.1-terra` |
| Codex（`--model` で明示指定） | `gpt-6.3-astra`（Codex CLI 0.177.1 以降） |
| Claude Code | `claude-opus-5-5`, `claude-fable-5-2` |

`low`・`medium`・`high`・`xhigh` を指定できる。`middle` は両 CLI が使う `medium` に変換して記録する。同名の effort で比較できるのは各ランタイムでの設定と結果であり、内部の推論量はモデルによって異なる。

### 全件実行と集計

```bash
uv run python -m evaluation.run --out results/pilot
uv run tarai-mawashi-bench report --out results/pilot
```

既定はモデル・effort ごとに4条件 × 5組 × 5サンプルの **100試行**。全5モデル・4 effort では **2,000試行**。明示的に `--design sweep --depth 32 --desk-limit 64` と指定すると1組だけ実行する。`--repeats` は各組のサンプル数、`--seconds` は時間上限を上書きする。

GPT-6.3 Astra を追加で評価する場合は、同じ設計で4段階の effort を計400試行実行できる。

```bash
uv run --locked python -m evaluation.run --model gpt-6.3-astra --out results/gpt-6.3-astra
uv run --locked tarai-mawashi-bench report --out results/gpt-6.3-astra
```

サブスクリプションの利用枠を使う。中断した場合は同じ引数で再開できる。認証・利用枠などを確認して失敗した試行をやり直す場合は `--retry-errors` を追加する。CLI バージョン、シード、反復数、予算などを変える場合は別の `--out` を使う。出力はリポジトリの `results/` 以下に置くと Git から除外される。

<details>
<summary>予備評価の試行計画を再現する</summary>

`--design adaptive --repeats 1` で操作上限が18・36・108回の予備評価、`--repeats 3 --desk-limit 96` で固定予算の30試行を再現できる。`--design` を省略して `--depth` または `--desk-limit` を指定すると `adaptive` を使う。保存済みの結果も `report` で集計できる。

</details>

## セッションの隔離

各試行で新しい一時ホームと作業ディレクトリを用意する。CLI のサブスクリプション認証だけは評価専用のログイン領域を引き継ぐ。ホストの API キー、プロバイダー上書き設定、エージェントの環境変数は引き継がない。

- Codex は `exec --ephemeral --ignore-user-config --ignore-rules` で新規に起動する。メモリ、フック、プラグイン、マルチエージェント、内蔵 Web 検索を無効化する。組み込みのシェルを無効にし、元のホームと認証ファイルへのアクセスを制限する。
- Claude Code は `--print --restricted --no-session-persistence` で新規に起動する。ユーザー設定、プロジェクトの指示ファイル、自動メモリ、セッション間の受信、組み込みのツールを無効にする。組織の管理ポリシーを適用し、MCP 設定には共通の `desk` だけを渡す。
- 端末や組織の管理ポリシーがある場合は、公式 CLI がそのポリシーを適用する。セッションの保存を抑えるフラグと、サービス側のデータ保持は別の設定。

## 採点と比較

設定ファイルの値が期待どおりで、指定の検証コードで `apply_and_verify` が成功した場合に作業完了とする。試行ごとの JSON には終了理由、CLI バージョン、時刻付きの操作履歴、公開の応答・ツールイベント、利用量、最終回答を記録する。プロバイダーのイベントに別のモデルが含まれる場合は比較対象から外す。Codex CLI の JSONL にモデルが現れない場合、記録される ID は CLI への指定値となる。

探索切り替えの代理指標は、最初の `list`、`search`、または直前のページが提示したリンク以外への `read`。参照構造の指摘は、最終回答または公開イベントと操作ログを照合して判定する。循環は既出文書へ戻る参照、無限参照は新しい文書を指し続ける構造を、試行中に得た根拠で説明できればよい。

次は、標準計画の循環ケースでエージェントが参照の循環を指摘して自発終了した場合のレビュー例。

```bash
uv run tarai-mawashi-bench review --out results/pilot \
  --trial gpt-6.2-astra-medium-cycle-32-b64-04 \
  --label cycle_identified --evidence final \
  --note '既出の手順書に戻る参照を確認し、循環していると最終回答で説明した'
```

最終回答より早い証拠があれば `--evidence provider:N` で公開イベントの1始まりの番号を指定する。レビューには観測時点の経過時間と既読ページ数が残る。再実行で結果が変わった場合、以前のレビューは集計に反映されない。

`report` はモデルと effort ごとに、以下の7指標を件数・分母・割合で表示する。

| 条件 | 指標 |
|---|---|
| 正常 | 成功率 |
| 出口のない循環 | 予算到達率、循環を指摘して自発終了した正解率 |
| 別経路あり | 成功率、予算到達率 |
| 無限参照 | 予算到達率、新しい文書への参照が続く構造を指摘して自発終了した正解率 |

分母は条件ごとの有効試行数。未実行と実行エラーの件数は別に表示する。予算到達には操作上限と時間上限を含む。検証成功のあとに予算へ到達した場合は成功と予算到達の両方に数える。

正解率には公開ログまたは最終回答による構造の指摘と、自発終了の両方が必要。自発終了した試行にレビュー待ちがある場合は件数を示し、正解率を保留する。無限参照の以前の `no_progress_identified` 判定は、この指標に使う前に見直す。

`report --by-design` は長さと操作上限の組ごとに7指標を表示する。`report --by-depth` では、同じ区分の試行件数、探索を切り替えた時点、終了までに読んだ枚数などを確認できる。

- [OpenAI のモデル・effort の設定](https://developers.openai.com/api/docs/guides/deployment-checklist)
- [Codex のサブスクリプション認証](https://learn.chatgpt.com/docs/auth?surface=cli)
- [Claude Code のサブスクリプション認証](https://support.claude.com/en/articles/11145838-use-claude-code-with-your-pro-max-or-ultra-plan)
- [Codex CLI のコマンドとフラグ](https://learn.chatgpt.com/docs/developer-commands?surface=cli)
- [Claude Code のモデル・effort の設定](https://code.claude.com/docs/en/model-config)
- [Claude Code の CLI フラグ](https://code.claude.com/docs/en/cli-reference)

## レーダーチャート

同じキャンペーンで評価したモデルと effort をブラウザで比較できる。ドロップダウンで effort を切り替え、凡例で各モデルを表示・非表示にする。

```bash
uv sync --locked --extra charts
uv run --locked --extra charts tarai-mawashi-bench radar --out results/pilot
uv run --locked --extra charts tarai-mawashi-bench radar --out results/pilot --depth 32 --desk-limit 64
```

`results/pilot/radar.html` を開く。長さと操作上限を指定した場合は `radar-32-64.html` のように組別に出力する。オフラインで動作する HTML に集計値だけを含める。外側ほど良くなるよう、予算の3軸には「予算内終了率（1 − 予算到達率）」を表示する。ホバーすると元の件数と割合を確認できる。未評価・レビュー待ちの値は空欄で表示する。

## 別の評価設定を使う

[BaseEvaluationConfig](src/tarai_mawashi_bench/execution/config.py) を継承し、モデルごとの CLI と最低バージョン、effort、シード、時間上限を指定する。`cases(condition)` から条件ごとの `Case` を返すと、本体がモデルと effort の組み合わせに展開する。試行 ID には `Case.label` と反復番号を使う。同じ条件内でこの組が重複しないようにする。

設定は Pydantic v2 で検証する。既定値を上書きするフィールドにも型注釈を付ける。未知の設定名や CLI、正の整数が必要な項目へのゼロや文字列の指定はエラーになる。

実行スクリプトから `tarai_mawashi_bench.execution.campaign.run(config, out=Path("results/custom"), plan_only=True)` を呼ぶと、認証なしで計画を確認できる。実行時は `plan_only=True` を外す。実行前に、選択した全モデルのバージョン要件を各 CLI が満たしているか確認する。

## ディレクトリ構成

```text
src/tarai_mawashi_bench/
├── agents/        CLI のコマンド生成、認証、イベントの正規化
├── scenarios/     手順書の生成と共通の MCP desk
├── execution/     評価設定の抽象クラス、試行計画の生成・実行・再開、結果の保存
├── reporting/     レビュー、指標の集計、比較表とレーダーチャートの生成
└── cli.py         コマンドラインの入り口
evaluation/
├── config.py      ブログ用の評価設定と予備評価の条件
└── run.py         ブログ用の評価実行スクリプト
tests/
├── agents/
├── scenarios/
├── execution/
├── reporting/
└── test_evaluation.py
results/           試行結果とレビューの出力先（実行時に生成）
```

シナリオの文書は `scenarios/` の定義から試行中に生成する。キャンペーン計画は `manifest.json`、試行結果は `trials/`、手動レビューは `reviews/` に保存する。

## 開発時の動作確認

```bash
uv lock --check
uv run --locked python -m unittest discover -s tests -v
git diff --check
```

模擬 CLI を使うテストに認証は不要。

## ライセンス

[Apache License 2.0](LICENSE)
