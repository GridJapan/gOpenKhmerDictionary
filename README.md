# gOpenKhmerDictionary

日本語をクメール語（カンボジア語）に訳すための、小さな辞書と仕組みです。会話・若者の言い方・SNS のコメントを対象にしています。

翻訳の API もネットも使いません。手元の AI（Claude Code や Codex など）が、このリポジトリの手順を読み、辞書を引き、自分で訳し、道具で確かめます。

> 実験の第1版（0.1.1）です。設計と実験のために公開しています。訳の良し悪しは、カンボジアの学生さんたちに協力してもらい、確かめている途中です。大事な文は、クメール語の分かる人に見てもらってください。

## 試し方

1. リポジトリを手元に置きます（Python 3.9 以上が要ります。ほかに入れるものはありません）

   ```bash
   git clone https://github.com/GridJapan/gOpenKhmerDictionary.git
   cd gOpenKhmerDictionary
   ```

2. このフォルダで Claude Code を開き、次のように頼みます

   ```text
   「推しが今日も最高、マジで神」を、友だちに言う若者言葉のクメール語に訳して
   ```

   Claude Code は `.claude/skills/khmer-translate/SKILL.md`（スキル）を読み、辞書を引いて訳し、確かめた訳を返します。Codex などほかの AI は `AGENTS.md` から同じ手順を読みます。

3. 道具を直接動かすこともできます

   ```bash
   python3 tools/kh.py card
   python3 tools/kh.py lookup --scene youth --respect くだけた --ja "この曲マジで神"
   python3 tools/kh.py check  --scene youth --respect くだけた --ja "この曲マジで神" --km "បទនេះឡូយកប់មែនទែន"
   ```

   `examples/文.jsonl` に、試し用の文が 24 あります。

## 仕組み

AI のモデルには手を入れません。追加の学習も、翻訳の API も使いません。訳す直前に要る分だけ辞書を見せ、書いたあとで機械が確実な誤りを止める、という作りです。

| 段 | AI が読むもの | 量 |
| --- | --- | --- |
| 1 | `SKILL.md`（`AGENTS.md`）の手順 | 約1,500字 |
| 2 | `lookup` の出力（原文に当たった表の行・場面と敬意の決まり・文の型） | 1文につき数百字 |
| 3 | `check` の出力（【OK】か【直す】と直す所） | 数行 |

辞書の全部を AI が読むことはありません。lookup が、原文に当たった分だけを切り出します。

- `lookup`：若者言葉・会話の決まり文句・口語と文語の言い換え・敬語・文の型のうち、原文に当たった行を出します
- `check`：口調（会話に書き言葉が混ざる）・敬意（友だちにだけ使う人称を目上に使う など）・原文に無い人称・過去の目印・SNS の綴りの崩れ・表の言い方の使い忘れを止めます。意味が合っているかは見ません

詳しくは [docs/設計と実験.md](docs/設計と実験.md) に、試した結果は [docs/実験/](docs/実験/) に書きました。

## 中身

| 場所 | 中身 |
| --- | --- |
| `data/youth.tsv` | 若者言葉（バズ・推し・神・マジ・エモ など 約70語） |
| `data/sns.tsv` | SNS で型になった書き方と語（約60） |
| `data/phrases.tsv` | 会話の決まり文句（あいさつ・あいづち・感情の一言 など 約170） |
| `data/register.tsv` | 口語と文語の言い換え（約20） |
| `data/honorifics.tsv` | 敬語（一般・丁寧・僧侶・王族。約10） |
| `data/patterns.jsonl` | 文の型（日本語の文の形と、クメール語の組み方。83） |
| `tools/kh.py` | 道具（card・lookup・check・selftest） |
| `.claude/skills/khmer-translate/SKILL.md` | 訳す手順（Claude Code のスキル） |
| `AGENTS.md` | 訳す手順（ほかの AI 向け） |
| `examples/` | 試し用の文 |
| `tests/` | 道具の出力を固定して確かめるための文（`python3 tools/kh.py selftest`） |

表の言い方は、AI（Claude）が候補を出して選び、クメール語の Web の文章で使われているかを数えて確かめたものです。数えるのに使った文章は、このリポジトリには入っていません。

## できないこと

- 表に無い語は、訳す AI の知識に任せます
- 記事・ニュースの文、ナレーションの場面には、まだ対応していません
- クメール語は語の間に空白を置かないので、check は語の切れ目を完全には見分けられません。迷う所は「注意」（--ok で通せる行）にとどめています

## ライセンス

- コード（`tools/`）・手順の文書：MIT License（[LICENSE](LICENSE)）
- 辞書のデータ（`data/`）：CC BY 4.0（[data/LICENSE](data/LICENSE)）

---

## English

A small Japanese → Khmer dictionary and workflow for local AI agents (Claude Code, Codex, etc.). No translation API and no network: the agent reads `SKILL.md` / `AGENTS.md`, looks up the tables with `tools/kh.py lookup`, writes the translation itself, and verifies it with `tools/kh.py check`. Python 3 standard library only.

This is an experimental first release (0.1.1). The translations are being reviewed with the help of Cambodian students; please have important text checked by a Khmer speaker.
