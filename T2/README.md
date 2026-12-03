# T2：AWS を中継にして、Mac の Dify と辞書とローカル LLM で訳す

外から送られた日本語の文を、**Mac の中で**、辞書を引き（ヒントのカード）→ ローカル LLM が訳し → 辞書で答え合わせをして、クメール語の訳を返す仕組みです。

- **AWS は中継だけです。** 依頼を受け付けて Mac へ渡し、Mac が書いた結果を返します。辞書も LLM も、AWS には置きません
- **Mac の処理は Dify の流れ図で動かします。** AWS から届いた依頼がきっかけになり、Mac の作業役が Dify の流れ図を動かします。どの段を通ったかは、Dify の画面で見られます
- **決まりは Dify の側に書きません。** ヒントのカード・訳の取り出し方・答え合わせ・書き直しの依頼は、Mac の口（`server.py`）と辞書（`tools/kh.py`）の中にあります。Dify の流れ図は、Mac の口を呼ぶ順だけを持ちます
- 訳すのはローカル LLM（Qwen3.6・DeepSeek 9B・Inkling 2 Mini など）です。翻訳の API は使いません
- **いまどの段かは、独自の「進み具合の画面」（`monitor/`）で見られます。** Dify の元の画面は、API で流した実行を図の上で動かさないので、社内で作った、Dify の流れを回す自作の道具のフローの画面をまねて作りました

2026-12-03 の時点: **AWS（東京）に中継を作り、外から呼んで、Mac の Dify が訳した 3文を受け取れました**（2〜7秒。「8. 記録」の「AWS を通した試し」）。

## 1. システム構成図

```mermaid
flowchart LR
  C["呼ぶ側<br>AI・スクリプト<br>client.py"]
  subgraph AWS["AWS（中継だけ・東京）"]
    U["Lambda の関数 URL<br>relay/lambda_function.py<br>鍵 x-api-key を確かめる"]
    Q[("SQS<br>依頼の番号")]
    D[("DynamoDB<br>依頼と結果<br>1日で消える")]
  end
  subgraph MAC["Mac（M2 Max・96GB）"]
    W["作業役<br>worker.py"]
    subgraph DIFY["Dify（コンテナ）"]
      F["流れ図<br>gopen_flow.yml"]
    end
    S["Mac の口<br>server.py :8799"]
    K[("辞書<br>tools/kh.py・data/")]
    L["ローカル LLM<br>Qwen3.6 :58371<br>DeepSeek 9B :8220<br>Inkling 2 Mini :8230"]
    M["進み具合の画面<br>monitor/ :8800"]
  end
  C -- "POST /translate" --> U
  U -- "依頼を置く" --> D
  U -- "番号を入れる" --> Q
  W -- "番号を取りに行く<br>（Mac から外へ）" --> Q
  W -- "依頼を読む・結果を書く" --> D
  W -- "Dify の API で動かす" --> F
  F -- "host.docker.internal" --> S
  S --> K
  S --> L
  M -. "2秒ごとに段の状態を読む<br>（Dify の管理の API）" .-> F
  C -- "GET /jobs/番号" --> U
  U -- "結果を読む" --> D
```

| 部品 | 置き場所 | すること |
| --- | --- | --- |
| 関数 URL ＋ Lambda | AWS | 鍵を確かめ、依頼を DynamoDB に置き、番号を SQS に入れる。20秒まで結果を待ち、できていれば返す |
| SQS | AWS | 依頼の番号の列。Mac が取りに来るまで 1日残る |
| DynamoDB | AWS | 依頼と結果。1日で消える（TTL） |
| 作業役 `worker.py` | Mac | SQS から番号を取り、Dify の流れ図を API で動かし、結果を DynamoDB に書く。**Mac から AWS へ取りに行くので、Mac に外からの入口は要らない** |
| Dify の流れ図 `dify/gopen_flow.yml` | Mac（Dify 1.19.0・コンテナ） | ① 引く → ② LLM が書く → ③ 答え合わせ（②③ を 3回まで）→ ④ 訳を決める。どの段も Mac の口を呼ぶ |
| Mac の口 `server.py` | Mac（127.0.0.1:8799） | `/lookup`・`/write`・`/check`。中身は `engine.py`（辞書とローカル LLM を呼ぶ） |
| 辞書 `tools/kh.py`・`data/` | Mac | ヒントのカード（lookup）と答え合わせ（check） |
| ローカル LLM | Mac（gLocalLLMManager の管理ウィンドウ） | 訳を書く |
| 進み具合の画面 `monitor/` | Mac（127.0.0.1:8800） | Dify の流れ図を描き直し、いちばん新しい実行の段の状態を 2秒ごとに色で出す（動いている＝オレンジ・終わった＝緑・失敗＝赤）。原文・モデル・いまの段・訳と合否・ループの回数も出す |

## 2. シーケンス図（1文を訳す）

```mermaid
sequenceDiagram
  autonumber
  participant C as 呼ぶ側
  participant R as AWS 中継<br>(Lambda)
  participant Q as SQS
  participant D as DynamoDB
  participant W as Mac 作業役<br>(worker.py)
  participant F as Dify 流れ図
  participant S as Mac の口<br>(server.py)
  participant L as ローカル LLM
  participant M as 進み具合の画面

  C->>R: POST /translate {ja, scene, respect, llm}・x-api-key
  R->>D: 依頼を置く（status=queued）
  R->>Q: 番号を入れる
  W->>Q: 番号を取りに行く（20秒まで待つ）
  Q-->>W: 番号
  W->>D: 依頼を読む・status=working
  W->>F: POST /v1/workflows/run（流しで受け取る）
  F->>S: ① POST /lookup
  S-->>F: ヒントのカード・LLM への依頼
  loop ②③ 合格するまで（3回まで）
    F->>S: ② POST /write {llm, messages}
    S->>L: chat/completions
    L-->>S: 訳
    S-->>F: 訳文（取り出した 1行）
    F->>S: ③ POST /check
    S-->>F: 合格か・指摘・書き直しの依頼
  end
  loop 2秒ごと
    M->>F: 段の状態を読む（node-executions）
  end
  F-->>W: ④ km・passed・note・attempts
  W->>D: 結果を書く（status=done）
  alt 20秒以内に終わった
    R->>D: 結果を読む
    R-->>C: 200 訳
  else まだ
    R-->>C: 202 jobId
    C->>R: GET /jobs/jobId（5秒ごと）
    R->>D: 結果を読む
    R-->>C: 訳
  end
```

- **2分の壁**: Dify の外への呼び出しは、中継（squid）を通り、2分間なにも届かないと切られます（社内の自作の道具で分かったこと）。Mac の口の `/write` は、先に 200 を返し、待つ間は 30秒ごとに空白を送り、最後に JSON を送ります（JSON の前の空白は読むときに無視されます）。2026-12-03 に、DeepSeek 9B が 3回書いて 418.9秒かかった文が、切れずに最後まで通りました
- ローカル LLM は 1文に数秒〜数分かかります（Inkling 2 Mini は考えてから答えるので数分）。そのため、中継は 20秒だけ待ち、あとは番号で取りに来てもらいます
- Mac が止まっていると、依頼は queued のまま残ります（1日で消えます）

## 3. ファイル

| ファイル | 中身 |
| --- | --- |
| `engine.py` | Mac の処理の本体。辞書を引く・LLM に書かせる・訳文を取り出す・答え合わせ・書き直しの依頼。使うローカル LLM の一覧（`MODELS`） |
| `server.py` | Mac の口（127.0.0.1:8799）。Dify の流れ図が 1段ずつ呼ぶ |
| `dify/flow_build.py` | Dify の流れ図のファイル `dify/gopen_flow.yml` を作る（手で画面から直さず、これで作り直す） |
| `dify/env.example`・`dify/docker-compose.override.example.yaml` | Dify の `docker/.env` で変えた行（秘密でない物）と、上書きの設定の見本（手順4） |
| `dify/setup_dify.py` | Dify に流れ図を取り込み、公開し、作業役の鍵を作る |
| `dify/run_dify.py` | Dify の API で流れ図を 1回動かす |
| `dify/record_video.js` | Dify の画面で流れ図が動く所を、動画に撮る |
| `worker.py` | Mac の作業役（SQS → Dify → DynamoDB） |
| `monitor/monitor.py`・`monitor/index.html` | 進み具合の画面（127.0.0.1:8800） |
| `monitor/record_monitor.js` | 進み具合の画面を、Dify の API で文を流しながら動画に撮る |
| `relay/lambda_function.py` | AWS の中継 |
| `relay/deploy.sh` | AWS の中継（SQS・DynamoDB・Lambda・関数 URL）を作る |
| `client.py` | 呼ぶ側の例（中継に送り、結果を待つ） |
| `local_test.py` | ローカル LLM と AWS につながない試験（偽の LLM・偽の SQS と DynamoDB） |
| `llm_test.py` | ローカル LLM を替えて、少しの文を Dify で訳す試し |
| `trust_policy.json` | Lambda の実行ロールの信頼ポリシー |

## 4. 構築手順（Mac の側）

要る物: Python 3.9 以上・[uv](https://docs.astral.sh/uv/)（作業役が boto3 を使うため）・Dify（セルフホスト。この手順は 1.19.0）・OpenAI 互換の口を持つローカル LLM。

### 手順1　試験を通す

```bash
python3 T2/local_test.py
```

### 手順2　ローカル LLM を動かす

訳を書くのは、手元の Mac で動かすオープンウェイトのモデルです。T2 の記事と AWS を通した試しでは、**Qwen3.6**（下の表）を使いました。

| 項目 | 中身 |
| --- | --- |
| 使ったモデル | [froggeric/Qwen3.6-35B-A3B-Uncensored-Heretic-MLX-8bit](https://huggingface.co/froggeric/Qwen3.6-35B-A3B-Uncensored-Heretic-MLX-8bit)（Hugging Face） |
| 元のモデル | [Qwen/Qwen3.6-35B-A3B](https://huggingface.co/Qwen/Qwen3.6-35B-A3B)（Alibaba の Qwen チーム）。その派生の [llmfan46/Qwen3.6-35B-A3B-uncensored-heretic](https://huggingface.co/llmfan46/Qwen3.6-35B-A3B-uncensored-heretic)（断る働きを外した版）を、froggeric さんが Apple Silicon 用の MLX 形式・8bit にした物 |
| ライセンス | Apache-2.0（元の Qwen3.6 と同じ） |
| 作り | 全体 350億パラメータのうち、1語ごとに約 30億だけが動く MoE（専門家 256・1語に 8つ）。文脈は最大 262,144 トークン。画像も読める |
| 大きさ | 37.7GB。動かすと約 39GB のメモリを使う（64GB 以上の Mac 向け） |
| 動かし方 | [mlx-vlm](https://github.com/Blaizzy/mlx-vlm)（0.7.11）の OpenAI 互換のサーバー。この Mac では、社内のローカル LLM の管理ウィンドウが `127.0.0.1:58371` で起動する（モデル名 `froggeric8`） |
| 速さ | この T2 の文で、Dify の中の 1回が 2〜6秒（M2 Max・96GB。「8. 記録」） |

- 断る働きを外した派生を使ったのは、社内でほかの作業にも使っている物をそのまま使ったためです。訳す文は、辞書の決まりと答え合わせで縛っています
- 別のモデル・別のサーバーで動かすときは、OpenAI 互換の口（`/v1/chat/completions`）を用意し、`engine.py` の `MODELS` か、次の環境変数でつなぎ先を変えます: `KH_T2_Q36_URL`（例 `http://127.0.0.1:8080/v1`）・`KH_T2_Q36_MODEL`（サーバーに渡すモデル名）
- ほかに `MODELS` にあるモデル（DeepSeek 9B・Inkling 2 Mini・Qwen3.8 など）は、試しに流した物です。T2 の記事の比べには使っていません

動いているかは次で見ます。

```bash
python3 T2/engine.py --health
```

### 手順3　Mac の口を起動する

```bash
python3 T2/server.py
```

### 手順4　Dify を立てて、設定を足し、起動する

Dify は、LLM を使う仕組みを、画面の上で箱（ノード）と線をつないで組めるオープンソースの LLM アプリ開発プラットフォームです。この T2 では、そのワークフローの機能で、訳す流れ（`dify/gopen_flow.yml`）を組みました。使った版は **1.19.0**（Docker でこの Mac に立てたセルフホスト）です。

1つめ。Dify を取ってきて、版を 1.19.0 にそろえます。

```bash
git clone https://github.com/langgenius/dify.git ~/dev/dify
```

```bash
cd ~/dev/dify && git checkout 1.19.0
```

2つめ。`docker/.env` を作り、公式の見本から変える行を書き足します。変えた行は全部 [`dify/env.example`](dify/env.example) にあります（秘密でない行だけ）。

```bash
cd ~/dev/dify/docker && cp .env.example .env
```

| 行 | 値 | 理由 |
| --- | --- | --- |
| `EXPOSE_NGINX_PORT` | `127.0.0.1:8880` | Dify の画面を、この Mac の中からだけ開く（`http://127.0.0.1:8880`） |
| `EXPOSE_NGINX_SSL_PORT` | `127.0.0.1:8843` | 同じく、外に開かない |
| `SSRF_PROXY_ALLOW_PRIVATE_DOMAINS` | `host.docker.internal` | コンテナの中から、Mac の口（`server.py`）を呼べるようにする。既定では、内部のアドレスへの通信は止められる |
| `HTTP_REQUEST_MAX_READ_TIMEOUT` | `1800` | LLM の 1回が長くかかっても、HTTP リクエストのノードが待てるようにする（既定は 600秒） |

鍵・パスワードの行（`SECRET_KEY` など）は、見本のままか、自分で作った値にします。リポジトリには入れません。

3つめ。プラグインのデバッグの口（5003）も、この Mac の中だけにします。[`dify/docker-compose.override.example.yaml`](dify/docker-compose.override.example.yaml) を `docker/docker-compose.override.yaml` に写します。

```bash
cp ~/claude/dev/gOpenKhmerDictionary/T2/dify/docker-compose.override.example.yaml ~/dev/dify/docker/docker-compose.override.yaml
```

4つめ。起動して、`http://127.0.0.1:8880/install` で管理者のアカウントを作ります。作ったメールアドレスとパスワードは、`~/dev/dify/admin_account.txt` に `email: …`・`password: …` の 2行で書きます（手順5 の `setup_dify.py` と、動画を撮る道具が読みます。リポジトリには入れません）。

```bash
cd ~/dev/dify/docker && docker compose up -d
```

### 手順5　流れ図を取り込む

```bash
python3 T2/dify/flow_build.py
```

```bash
python3 T2/dify/setup_dify.py
```

Dify の管理者のアカウントを `~/dev/dify/admin_account.txt`（`email:`・`password:` の 2行）から読みます。作業役の鍵は `~/.config/gopenkhmerdictionary/dify_app_key` にできます（リポジトリに入れない）。

### 手順6　進み具合の画面を開く

```bash
python3 T2/monitor/monitor.py
```

ブラウザで `http://127.0.0.1:8800` を開きます。

### 手順7　Dify で 1文訳す

```bash
python3 T2/dify/run_dify.py --llm q36 --scene narration --respect 普通 "秋の空に、赤いトンボが飛んでいます。"
```

## 5. 構築手順（AWS の中継）

要る物: AWS CLI v2（`aws configure` 済み）。

### 手順1　中継を作る

```bash
bash T2/relay/deploy.sh
```

SQS・DynamoDB・Lambda の実行ロール・Lambda・関数 URL を作り、最後に中継の URL を出します。中継の鍵は `~/.config/gopenkhmerdictionary/relay_key` にできます（画面にもリポジトリにも出しません）。2回めからは、Lambda のコードと設定だけを入れ替えます。

- 関数 URL の認証は `NONE` で、Lambda の中で鍵（`x-api-key`）を確かめます。鍵の無い依頼は 401 で断り、SQS にも DynamoDB にも入れません
- 同時に動く数は 2 までにしています（大量に呼ばれても料金が増えすぎないように）

### 手順2　Mac の作業役を起動する

```bash
uv run --with boto3 python T2/worker.py
```

### 手順3　外から呼ぶ

```bash
export KH_RELAY_URL=$(aws lambda get-function-url-config --region ap-northeast-1 --function-name gOpenKhmerDictionaryRelay --query FunctionUrl --output text)
```

```bash
export KH_RELAY_KEY=$(cat ~/.config/gopenkhmerdictionary/relay_key)
```

```bash
python3 T2/client.py --llm q36 --scene narration --respect 普通 "受験の前に、神社でお守りを買いました。"
```

### 片付け（AWS の物を全部消す）

```bash
aws lambda delete-function --region ap-northeast-1 --function-name gOpenKhmerDictionaryRelay
```

```bash
aws sqs delete-queue --region ap-northeast-1 --queue-url $(aws sqs get-queue-url --region ap-northeast-1 --queue-name gOpenKhmerDictionary-jobs --query QueueUrl --output text)
```

```bash
aws dynamodb delete-table --region ap-northeast-1 --table-name gOpenKhmerDictionary-jobs
```

```bash
aws iam delete-role-policy --role-name gOpenKhmerDictionaryRelay --policy-name relay
```

```bash
aws iam detach-role-policy --role-name gOpenKhmerDictionaryRelay --policy-arn arn:aws:iam::aws:policy/service-role/AWSLambdaBasicExecutionRole
```

```bash
aws iam delete-role --role-name gOpenKhmerDictionaryRelay
```

## 6. 動画を撮る

Dify・Mac の口・進み具合の画面・ローカル LLM（Qwen3.6・DeepSeek 9B）が動いていることを確かめてから、Playwright で撮ります。入っている Chrome を、別の一時プロファイルで、画面を出さずに動かします（ログインの画面は撮りません）。

進み具合の画面（API で流した 2文。AWS から来た依頼と同じ道）:

```bash
cd ~/.claude/skills/playwright-skill/skills/playwright-skill && NODE_PATH=$PWD/node_modules node ~/claude/dev/gOpenKhmerDictionary/T2/monitor/record_monitor.js
```

Dify の元の画面（テスト実行の 2文。図の全体を出したまま撮る）:

```bash
cd ~/.claude/skills/playwright-skill/skills/playwright-skill && NODE_PATH=$PWD/node_modules node ~/claude/dev/gOpenKhmerDictionary/T2/dify/record_video.js
```

`T2/monitor/video/*.webm`・`T2/dify/video/*.webm` ができます（Git に入れない）。

## 7. 気をつけること

- **送った文**: 依頼の文と訳は、AWS の SQS と DynamoDB を通り、1日残ります。人に見せたくない文は送らないでください
- **鍵**: 中継の鍵と Dify の作業役の鍵は、`~/.config/gopenkhmerdictionary/` にだけ置きます
- **時間**: ローカル LLM は 1つずつ訳します。依頼が重なると、順に待ちます
- **できないこと**: 訳の意味の良し悪しは決めません。答え合わせが止めるのは「確実な誤り」（表の言い方を使っていない・口調・敬意・原文に無い人称 など）だけです

## 8. 記録

| 日 | したこと | 結果 |
| --- | --- | --- |
| 2026-12-03 | 0.4.0: 辞書そのものを Lambda に置く形を作った | 飛峪さんの指示（「AWS は中継に過ぎない」）で、0.5.0 で今の形に替えた（0.4.0 の部品は Git の履歴にある） |
| 2026-12-03 | 0.5.0: Mac の処理（engine・Mac の口）・Dify の流れ図・作業役・AWS の中継・進み具合の画面を作った | AWS につながない試験 23件が全部合った。Dify の流れ図を API で動かし、Qwen3.6 でトンボの文が 1回で合格した（25.1秒）。AWS の中継は、作る操作をこの環境で止められたので、まだ作っていない |
| 2026-12-03 | ローカル LLM の小さな試し（下の表） | Qwen3.6・DeepSeek 9B とも、4文すべて Dify の流れ図を最後まで通り、答え合わせに合格した |
| 2026-12-03 | 0.5.1: AWS（東京）に中継を作り、外から呼んだ（下の「AWS を通した試し」） | 鍵なしは 401 で断られた。鍵ありの 3文は、Mac の作業役が SQS から取り、Dify で訳し、20秒の待ちの中で訳が返った。途中で 2つ直した（下の表の下） |
| 2026-12-04 | 0.5.2: Dify の立て方（1.19.0・変えた設定の全部と見本のファイル）と、Qwen3.6 のモデルの情報（出どころ・ライセンス・大きさ・動かし方）を書いた。Qwen3.6 のつなぎ先を環境変数で変えられるようにした | 試験 23件が全部合った |

### AWS を通した試し（2026-12-03 23:48・Qwen3.6・語りの文・普通）

呼ぶ側（`client.py`）→ AWS の関数 URL → SQS・DynamoDB → Mac の作業役 → Dify の流れ図 → 訳、の全部の道を通しました。秒は、呼ぶ側で測った往復の時間です。

| 文 | 往復の秒 | Dify の中の秒 | 書いた回数 | 答え合わせ |
| --- | ---: | ---: | ---: | --- |
| 受験の前に、神社でお守りを買いました。 | 7 | 5.0 | 2 | 合格 |
| 秋の空に、赤いトンボが飛んでいます。 | 3 | 2.0 | 1 | 合格 |
| コンビニのおにぎりは、日本の朝ごはんの定番です。 | 2 | 1.9 | 1 | 合格 |

- 鍵（`x-api-key`）の無い依頼は、401 で断られ、SQS にも DynamoDB にも入らなかった
- 3文めの訳は「日本の朝ごはんは、日本でよく食べられる朝ごはんだ」になり、コンビニとおにぎりが抜けた。それでも答え合わせは合格にした（公開版の辞書は 30語と見本 11語で、おにぎりもコンビニも入っていない。答え合わせは意味を見ない）
- 直したこと 1: Lambda の返事で、DynamoDB が返す数（Decimal）を JSON にできず、502 になっていた。偽の DynamoDB を使う試験（`local_test.py`）では出なかった。`lambda_function.py` で int・float に戻すようにした
- 直したこと 2: 新しい AWS アカウントは Lambda の同時実行の上限が 10 で、「同時に 2つまで」の枠を付けると断られ、`deploy.sh` が止まった。枠を付けられないときは、注意を出して枠なしで進むようにした
- 呼ぶ側で `CERTIFICATE_VERIFY_FAILED` が出たら: python.org の Python は証明書を持っていない。`export SSL_CERT_FILE=/etc/ssl/cert.pem` を足すか、その Python の「Install Certificates.command」を一度動かす

### ローカル LLM の小さな試し（2026-12-03・T1 の例文 4文・Dify の流れ図を通した）

見たのは「流れ図が最後まで動くか・合格したか・何回書かせたか・時間」だけです。訳の意味の良し悪しは、この試しでは決めていません（母語の人は見ていません）。結果の全部は `tests_llm/結果.jsonl`。

| 文 | Qwen3.6（回・秒） | DeepSeek 9B（回・秒） |
| --- | --- | --- |
| C04 秋の空に、赤いトンボが飛んでいます。 | 合格 1回・25.8秒 | 合格 1回・48.9秒 |
| B08 受験の前に、神社でお守りを買いました。 | 合格 2回・5.6秒 | 合格 2回・85.2秒 |
| M38 明日の試験、お互いファイトだよ！ | 合格 1回・2.0秒 | 合格 3回・407.0秒 |
| C07 冬の網走では、海が氷でおおわれます。 | 合格 1回・2.2秒（訳にタイ文字が混ざっていた。下の 1つめ） | 合格 1回・53.7秒 |

- Qwen3.6 の C07 の訳に、タイ文字の語（เค็ม＝塩辛い）が混ざっていたのに、辞書の答え合わせ（`kh.py check`）は合格にした。T2 の訳の取り出し（`engine.extract`）で、クメール文字でない文字（タイ・ラオ・ミャンマー・ハングル・デーヴァナーガリー）が混ざった訳を書き直させるようにした。直したあと、同じ文は 2回めで、タイ文字の無い訳で合格した（44.2秒）。`kh.py check` の側は、まだ見落とす（直すと公開版の出力が変わるので、別に直す）
- DeepSeek 9B は、考えてから答えるので、1回に 1〜2分かかる。M38 は 3回書いて 407.0秒。1回が 2分を超えても、Mac の口の空白送りで、Dify の呼び出しは切れなかった
- 直したあとの C07 の 1回めは、Qwen3.6 が「メモリが足りない」（APC prefill memory budget）と返して止まった。この Mac に Inkling 2 Mini・DeepSeek 9B・Dify が同時に載っていたため。DeepSeek 9B が 5分使われずにメモリを空けたあとは、通った
- Inkling 2 Mini は、別の測定に使っている間なので、まだ流していない
- 動画（2026-12-03）: 進み具合の画面（API で 2文。約 3分）・Dify の元の画面（テスト実行の 2文。約 6分半）。置き場は、GridJapan/gj-project-5000-videos の `Qiita_Advent_Calendar/飛峪/media/gOpenKhmerDictionary/T2_AWS中継とDify_2026-12-03/`
