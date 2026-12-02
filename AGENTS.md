# このリポジトリで作業する AI へ

日本語をクメール語に訳すように頼まれたら、`.claude/skills/khmer-translate/SKILL.md` を読み、その手順で訳してください（`python3 tools/kh.py card` でも同じ手順の短い版が出ます）。

- 訳すのはあなた自身です。翻訳の API・ネットは使いません
- 引く: `python3 tools/kh.py lookup --scene youth --respect くだけた --ja "原文"`
- 確かめる: `python3 tools/kh.py check --scene youth --respect くだけた --ja "原文" --km "訳"`
- 場面は drama・youth・sns・narration（語りの文）。スライドの例は `python3 T1/demo.py` で動く（`T1/README.md`）
- スクリプトや表を直したら、`python3 tools/kh.py selftest` を流してください。出力が変わったときは、変わった理由を確かめてから `--update` します
