// T2: 進み具合の画面（monitor/index.html・http://127.0.0.1:8800）を動画に撮る。
// 依頼は Dify の API で流す（AWS の中継から来た依頼を、作業役が流すのと同じ道）。Dify の画面は API で流した実行を図の上で動かさないので、
// API で流した実行が、いまどの段かを見せるのは、この画面の役目（社内の自作の道具のフローの画面と同じ考え）。
// 動かし方（monitor.py・server.py・Dify・ローカル LLM が動いていること）:
//   cd ~/.claude/skills/playwright-skill/skills/playwright-skill && NODE_PATH=$PWD/node_modules node ~/claude/dev/gOpenKhmerDictionary/T2/monitor/record_monitor.js
const { chromium } = require('playwright');
const { spawn } = require('child_process');
const path = require('path');
const T2 = path.resolve(__dirname, '..');
const W = 1600, H = 1000;
const RUNS = [['受験の前に、神社でお守りを買いました。', 'narration', '普通', 'q36'],
              ['明日の試験、お互いファイトだよ！', 'youth', 'くだけた', 'deepseek9b']];

const runDify = ([ja, scene, respect, llm]) => new Promise((ok) => {
  const p = spawn('python3', [path.join(T2, 'dify', 'run_dify.py'), '--scene', scene, '--respect', respect, '--llm', llm, ja], { stdio: ['ignore', 'pipe', 'inherit'] });
  let out = '';
  p.stdout.on('data', (d) => (out += d));
  p.on('close', () => ok(out));
});

(async () => {
  const b = await chromium.launch({ headless: true, channel: 'chrome' });
  const ctx = await b.newContext({ viewport: { width: W, height: H }, locale: 'ja-JP', deviceScaleFactor: 1,
    recordVideo: { dir: path.join(__dirname, 'video'), size: { width: W, height: H } } });
  const p = await ctx.newPage();
  await p.goto('http://127.0.0.1:8800');
  await p.waitForTimeout(5000);                  // 前の実行の結果の画面を見せる
  for (const r of RUNS) {
    const out = await runDify(r);                // 終わるまで、画面は 2秒ごとに段の色を変える
    console.log(out.replace(/\s+/g, ' ').slice(0, 200));
    await p.waitForTimeout(8000);                // 終わった画面（訳と合否）を見せる
  }
  await p.screenshot({ path: path.join(__dirname, 's_end.png') });
  const v = p.video();
  await ctx.close();
  console.log('video', await v.path());
  await b.close();
})().catch((e) => { console.error('ERR', e.message); process.exit(1); });
