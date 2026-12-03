# gOpenKhmerDictionary

日本語をクメール語（カンボジア語）に訳すための、小さな辞書と仕組みです。会話・若者の言い方・SNS のコメントを対象にしています。0.3.0 で、語りの文（日本を紹介するナレーションなど）と、「表の言い方」の見本を足しました。0.5.0 で、外から送られた文を、AWS を中継にして Mac で訳す仕組み（Dify の流れ図・ローカル LLM・辞書の答え合わせ）を足しました（[T2/README.md](T2/README.md)）。

翻訳の API もネットも使いません。手元の AI（Claude Code や Codex など）が、このリポジトリの手順を読み、辞書を引き、自分で訳し、スクリプトで確かめます。

> 公開用の小さな版（0.5.0）です。設計と実験のために公開しています。辞書は、いちばん裏付けの強い若者の言い方 30語と、スライドの例を動かすための「表の言い方」11語だけです。訳の良し悪しは、カンボジアの学生さんたちに協力してもらい、確かめている途中です。大事な文は、クメール語の分かる人に見てもらってください。

## 試し方

1. リポジトリを手元に置きます（Python 3.9 以上が要ります。ほかに入れるものはありません）

   ```bash
   git clone https://github.com/GridJapan/gOpenKhmerDictionary.git
   cd gOpenKhmerDictionary
   ```

2. このフォルダで Claude Code を開き、次のように頼みます

   ```text
   カンボジアの歌手の YouTube に「声がほんとにいい！ずっと応援してる」とコメントしたい。クメール語にして
   ```

   Claude Code は `.claude/skills/khmer-translate/SKILL.md`（スキル）を読み、辞書を引いて訳し、確かめた訳を返します。Codex などほかの AI は `AGENTS.md` から同じ手順を読みます。

3. スクリプトを直接動かすこともできます

   ```bash
   python3 tools/kh.py card
   python3 tools/kh.py lookup --scene sns --respect 普通 --ja "声がほんとにいい！ずっと応援してる"
   python3 tools/kh.py check  --scene sns --respect 普通 --ja "声がほんとにいい！ずっと応援してる" --km "សម្លេងពិរោះម៉ង! គាំទ្ររហូត"
   ```

   `examples/` に、試し用の文があります。

4. スライド「AI 翻訳を、もう一段良くする辞書システム」の例（赤いトンボ・お守り・網走・納豆・ファイト・バズって・鬼かわ・リア充）を動かします

   ```bash
   python3 T1/demo.py
   ```

   同じ文の 3通りの訳（Google 翻訳・Haiku だけ・Haiku＋辞書システム）を、同じ check にかけた結果が出ます。くわしくは [T1/README.md](T1/README.md)。

5. 外から送られた文を、AWS を中継にして、Mac の Dify の流れ図で訳せます（辞書を引く → ローカル LLM が訳す → 答え合わせ）。AWS とローカル LLM につながずに確かめる試験は、次の 1行です

   ```bash
   python3 T2/local_test.py
   ```

   構成図・シーケンス図・構築手順は [T2/README.md](T2/README.md)。

## 仕組み

AI のモデルには手を入れません。追加の学習も、翻訳の API も使いません。訳す直前に要る分だけ辞書を見せ、書いたあとで機械が確実な誤りを止める、という作りです。

| 段 | AI が読むもの | 量 |
| --- | --- | --- |
| 1 | `SKILL.md`（`AGENTS.md`）の手順 | 約1,500字 |
| 2 | `lookup` の出力（原文に当たった辞書の語・場面と敬意の決まり・文の型） | 1文につき数百字 |
| 3 | `check` の出力（【OK】か【直す】と直す所） | 数行 |

- `lookup`：「表の言い方」（生き物・日本固有のもの・地名・若者言葉の見本 11語）と、辞書の 30語のうち、原文に出た語を出します。口語と文語の言い換え・敬語・文の型のうち、原文に当たった行も出します
- `check`：表の言い方を使っていない訳（トンボを別の虫の名前で書いた・地名を英字のまま残した など）・口調（会話に書き言葉が混ざる）・敬意（友だちにだけ使う人称を目上に使う など）・原文に無い人称・過去の目印・否定や数の落とし・SNS の綴りの崩れを止めます。意味が合っているかは見ません

詳しくは [docs/設計と実験.md](docs/設計と実験.md) に、試した結果は [docs/実験/](docs/実験/) に書きました。

## 中身

| 場所 | 中身 |
| --- | --- |
| `data/words.tsv` | 第一版の辞書。若者の言い方 30語（[選び方と一覧](docs/第一版の30語.md)） |
| `data/terms.tsv` | 「表の言い方」の見本 11語（生き物 3・日本固有のもの 3・地名 1・若者言葉 4。スライドの例に出る語） |
| `data/register.tsv` | check が使う表：口語と文語の言い換え（21） |
| `data/honorifics.tsv` | check が使う表：敬語（一般・丁寧・僧侶・王族。13） |
| `data/patterns.jsonl` | 文の型（日本語の文の形と、クメール語の組み方。83） |
| `tools/kh.py` | スクリプト（card・lookup・check・selftest） |
| `.claude/skills/khmer-translate/SKILL.md` | 訳す手順（Claude Code のスキル） |
| `AGENTS.md` | 訳す手順（ほかの AI 向け） |
| `examples/` | 試し用の文 |
| `T1/` | スライド「AI 翻訳を、もう一段良くする辞書システム」の例文・3通りの訳・動かすスクリプト（[T1/README.md](T1/README.md)） |
| `T2/` | AWS を中継にして、Mac の Dify の流れ図・ローカル LLM・辞書で訳す仕組み（Mac の口・作業役・Dify の流れ図・AWS の中継・試験・構築手順。[T2/README.md](T2/README.md)） |
| `tests/` | スクリプトの出力を固定して確かめるための文（`python3 tools/kh.py selftest`） |

### 第一版の 30語

持っている語の中で、いちばん裏付けの強い語だけを入れました。YouTube のコメントで書いた人の数を数え、Facebook のコメントでも 3人以上が書いている語（2つのサイトで裏付けがある語）だけを残し、Facebook で書いた人が多い順に 30語を取っています。数えるのに使ったコメントの文章は、このリポジトリには入っていません。

## できないこと

- 辞書に無い語（ほとんどの語）は、訳す AI の知識に任せます
- 記事・ニュースの文には、まだ対応していません。語りの文（`--scene narration`）は、決まりが少しだけ入った試しの段階です
- 「表の言い方」は 11語の見本です。日本固有のものの説明（お守り・神社・納豆）と地名の音の写し方は、AI が組み立てた物で、母語の人が確かめた物ではありません
- クメール語は語の間に空白を置かないので、check は語の切れ目を完全には見分けられません。迷う所は「注意」（--ok で通せる行）にとどめています

## ライセンス

- コード（`tools/`）・手順の文書：MIT License（[LICENSE](LICENSE)）
- 辞書のデータ（`data/`）：CC BY 4.0（[data/LICENSE](data/LICENSE)）

---

## English

A small Japanese → Khmer dictionary and workflow for local AI agents (Claude Code, Codex, etc.). No translation API and no network: the agent reads `SKILL.md` / `AGENTS.md`, looks up the tables with `tools/kh.py lookup`, writes the translation itself, and verifies it with `tools/kh.py check`. Python 3 standard library only.

This is a small public edition (0.5.0) published for design and experiment. Its dictionary contains 30 youth/SNS expressions, each attested by multiple writers on two sites (YouTube and Facebook comments), plus 11 sample "table terms" (animals, Japan-specific things, a place name, youth slang) so that the examples of our slide deck can be run with `python3 T1/demo.py`. Since 0.5.0, `T2/` shows how to translate on a Mac with a Dify workflow, local LLMs and this dictionary, using AWS (Lambda + SQS + DynamoDB) only as a relay (`T2/README.md`). The translations are being reviewed with the help of Cambodian students; please have important text checked by a Khmer speaker.
