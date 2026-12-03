# T2：サーバーレス（AWS Lambda）で通信して、辞書を引く

公開版の辞書（`tools/kh.py` の lookup・check）を、AWS Lambda に置き、HTTPS で呼んで引けるようにするためのフォルダです。手元に辞書を置かなくても、URL に JSON を送れば、手元で `python3 tools/kh.py` を動かしたときと同じ文字が返ります。

- **訳すのは、呼んだ側の AI です。** Lambda は辞書を引く（lookup）・確かめる（check）だけで、訳しません。翻訳の API も呼びません
- 辞書の中身は、このリポジトリの `tools/kh.py` と `data/` を、そのまま zip に入れた物です。Lambda の出す文字は、手元の出力と 1字も違いません（`T2/local_test.py` で確かめる）
- 外の部品は要りません（Python の標準ライブラリだけ）。zip は約 29KB です

2026-12-03 に、手順と道具を作り、AWS につながない試験（349件）が通ったところまでです。**AWS に関数を作って呼んだ記録は、まだありません**（作ったら、下の「8. 記録」に書きます）。

## 1. 仕組み

```text
 呼ぶ側（AI・スクリプト・Dify など）
      │  HTTPS の POST（JSON）
      ▼
 Lambda の関数 URL ── Lambda（Python 3.13・arm64）
                        lambda_function.py
                          └ tools/kh.py の lookup_one・check_one を呼び、print した文字を返す
                        data/（表）
```

```mermaid
flowchart LR
  A[呼ぶ側<br>AI・スクリプト・Dify] -- POST JSON --> B[関数 URL]
  B --> C[Lambda<br>lambda_function.py]
  C --> D[tools/kh.py<br>lookup・check]
  D --> E[(data/<br>表)]
  C -- JSON<br>text・passed --> A
```

- API Gateway は使いません。Lambda の「関数 URL」で、HTTPS の入口を 1つ持たせます
- 関数は 1つです。依頼の `cmd` で、lookup・check・card を分けます
- 置く物は表と道具だけで、データベースも保存も使いません（依頼の中身は残しません。CloudWatch Logs には、Lambda の起動の記録だけが残ります）

## 2. 送る物と返る物

POST の本文（JSON）:

| cmd | 送る物 | 返る物 |
| --- | --- | --- |
| `lookup` | `scene`（drama・youth・sns・narration）・`respect`（くだけた・普通・丁寧。省くと普通）・`ja`（原文）・`brief`（省いてよい） | `version`・`cmd`・`text`（`kh.py lookup` と同じ文字） |
| `check` | lookup の物に、`km`（訳）・`ok`（注意を通す理由。省いてよい） | 上の物に、`passed`（【OK】なら true） |
| `card` | なし | `text`（訳す手順カード） |

- GET で呼ぶと、版と使える cmd だけを返します（生きているかの確かめ）
- 誤った依頼（JSON でない・scene や respect が違う・原文が無い・2,000字を超える）には、400 と `error` を返します

例:

```bash
curl -s -X POST "$KH_LAMBDA_URL" -H 'Content-Type: application/json' -d '{"cmd":"lookup","scene":"narration","respect":"普通","ja":"秋の空に、赤いトンボが飛んでいます。"}'
```

## 3. ファイル

| ファイル | 中身 |
| --- | --- |
| `lambda_function.py` | Lambda の本体（入口は `lambda_function.lambda_handler`） |
| `local_test.py` | AWS につながずに確かめる試験。`tests/cases.jsonl` の全部の文で、Lambda の返す文字が手元の `kh.py` と同じか・誤った依頼に 400 を返すか |
| `build_zip.py` | Lambda に上げる zip を作る（`T2/build/khmer_dictionary_lambda.zip`。Git に入れない） |
| `client.py` | 呼ぶ側の例。`kh.py` と同じ引数で、関数 URL に送る |
| `trust_policy.json` | Lambda の実行ロールの信頼ポリシー（Lambda だけがこのロールを使える） |

## 4. 構築手順

要る物: AWS のアカウントと、AWS CLI（v2。`aws configure` 済み）。リージョンは東京（ap-northeast-1）で書きます。手順は、リポジトリの一番上のフォルダで動かします。

### 4.1 手元で確かめる

```bash
python3 T2/local_test.py
```

「合格」と出ることを確かめます。

### 4.2 zip を作る

```bash
python3 T2/build_zip.py
```

### 4.3 実行ロールを作る（初めの 1回だけ）

Lambda が動くときの権限です。ログを書く権限（AWSLambdaBasicExecutionRole）だけを付けます。

```bash
aws iam create-role --role-name gOpenKhmerDictionaryLambda --assume-role-policy-document file://T2/trust_policy.json
```

```bash
aws iam attach-role-policy --role-name gOpenKhmerDictionaryLambda --policy-arn arn:aws:iam::aws:policy/service-role/AWSLambdaBasicExecutionRole
```

作ったロールの ARN を、次の手順で使います。

```bash
ROLE_ARN=$(aws iam get-role --role-name gOpenKhmerDictionaryLambda --query Role.Arn --output text)
```

（ロールを作った直後は、Lambda から見えるまで 10秒ほどかかることがあります。次の手順で「ロールを引き受けられない」と出たら、少し待って同じ命令を動かします）

### 4.4 関数を作る

```bash
aws lambda create-function --region ap-northeast-1 --function-name gOpenKhmerDictionary --runtime python3.13 --architectures arm64 --handler lambda_function.lambda_handler --memory-size 256 --timeout 10 --role "$ROLE_ARN" --zip-file fileb://T2/build/khmer_dictionary_lambda.zip
```

- メモリ 256MB・時間の上限 10秒。表は小さいので、1回は数十ミリ秒で終わる見込みです（測ったら「8. 記録」に書く）

同時に動く数の上限を決めます。URL を知った人が大量に呼んでも、料金が増えすぎないようにするためです。

```bash
aws lambda put-function-concurrency --region ap-northeast-1 --function-name gOpenKhmerDictionary --reserved-concurrent-executions 2
```

### 4.5 関数 URL を付ける

認証の方式を、次の 2つから選びます。

| 方式 | だれが呼べるか | 向いている場面 |
| --- | --- | --- |
| `NONE` | URL を知っているだれでも | 公開の辞書（中身は公開済み）を、試す人に配る。上の同時の数の上限で、料金を抑える |
| `AWS_IAM` | AWS の権限を持つ人・物だけ（署名つきの依頼） | 社内だけで使う。呼ぶ側に AWS の署名が要る（`client.py` は、そのままでは使えない） |

`NONE` で付けるとき:

```bash
aws lambda create-function-url-config --region ap-northeast-1 --function-name gOpenKhmerDictionary --auth-type NONE
```

だれでも URL から呼べるように、権限を足します（関数 URL の権限と、関数を動かす権限の 2つ）。

```bash
aws lambda add-permission --region ap-northeast-1 --function-name gOpenKhmerDictionary --statement-id FunctionUrlPublic --action lambda:InvokeFunctionUrl --principal "*" --function-url-auth-type NONE
```

```bash
aws lambda add-permission --region ap-northeast-1 --function-name gOpenKhmerDictionary --statement-id FunctionUrlInvoke --action lambda:InvokeFunction --principal "*" --invoked-via-function-url
```

（2つめの命令が古い AWS CLI で通らないときは、CLI を新しくします。権限が足りないと、URL を呼んだときに 403 が返ります）

URL を取り出します。

```bash
export KH_LAMBDA_URL=$(aws lambda get-function-url-config --region ap-northeast-1 --function-name gOpenKhmerDictionary --query FunctionUrl --output text)
```

### 4.6 呼んで確かめる

生きているか:

```bash
curl -s "$KH_LAMBDA_URL"
```

引く（トンボの表の言い方 កន្ទុំរុយ が出る）:

```bash
python3 T2/client.py lookup --scene narration --respect 普通 --ja "秋の空に、赤いトンボが飛んでいます。"
```

確かめる（Google 翻訳の訳。トンボが ゴキブリ（កន្លាត）になっているので【直す】と出る）:

```bash
python3 T2/client.py check --scene narration --respect 普通 --ja "秋の空に、赤いトンボが飛んでいます。" --km "សត្វកន្លាតពណ៌ក្រហមកំពុងហើរនៅលើមេឃរដូវស្លឹកឈើជ្រុះ។"
```

手元の出力と同じかを比べます（何も出なければ同じ）。

```bash
diff <(python3 T2/client.py lookup --scene narration --respect 普通 --ja "秋の空に、赤いトンボが飛んでいます。") <(python3 tools/kh.py lookup --scene narration --respect 普通 --ja "秋の空に、赤いトンボが飛んでいます。")
```

## 5. 辞書を直したとき（入れ替え）

表（`data/`）や `tools/kh.py` を直したら、手元の試験を通してから、zip を作り直して入れ替えます。

```bash
python3 T2/local_test.py
```

```bash
python3 T2/build_zip.py
```

```bash
aws lambda update-function-code --region ap-northeast-1 --function-name gOpenKhmerDictionary --zip-file fileb://T2/build/khmer_dictionary_lambda.zip
```

返る `version` が、`VERSION` と同じになったことを確かめます。

```bash
curl -s "$KH_LAMBDA_URL"
```

## 6. 片付け（全部消す）

```bash
aws lambda delete-function-url-config --region ap-northeast-1 --function-name gOpenKhmerDictionary
```

```bash
aws lambda delete-function --region ap-northeast-1 --function-name gOpenKhmerDictionary
```

```bash
aws iam detach-role-policy --role-name gOpenKhmerDictionaryLambda --policy-arn arn:aws:iam::aws:policy/service-role/AWSLambdaBasicExecutionRole
```

```bash
aws iam delete-role --role-name gOpenKhmerDictionaryLambda
```

## 7. 気をつけること

- **料金**: Lambda は呼ばれた分だけ掛かります。上限は、同時に動く数（4.4 で 2）で抑えます。`NONE` の URL は、知った人ならだれでも呼べます
- **送った文**: Lambda は送られた文を保存しません。ただし、送る文は AWS を通ります。人に見せたくない文は送らないでください
- **できないこと**: 手元の `kh.py` と同じです（README の「できないこと」）。訳の良し悪しは決めません。check が止めるのは「確実な誤り」だけです
- 手元の `kh.py` の `--file`（2文以上をまとめて）は、まだ Lambda に入れていません。1回に 1文です

## 8. 記録

| 日 | したこと | 結果 |
| --- | --- | --- |
| 2026-12-03 | 本体・試験・zip を作る道具・呼ぶ側・この手順を作った | AWS につながない試験 349件が全部合った（tests/cases.jsonl の lookup・check と、card・base64 の本文・GET・誤った依頼 8種）。zip（10ファイル・29KB）を展開した中身だけで、check が【直す】を返した |
