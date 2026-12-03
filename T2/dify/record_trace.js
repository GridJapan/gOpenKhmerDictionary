// T2: Dify のテスト実行を、字が読める細かさ（DPR 2）で連続して撮る（記事の「実行の追跡」の GIF の素材）。
// 動画ではなく、画面の写真（CDP の Page.captureScreenshot・2倍）を続けて撮り、時刻つきで保存する（画面の流しは 2倍にならなかった）。
// 場面ごとに、赤丸を付ける部品の位置（CSS の px）も marks.json に書く。GIF にするのは make_trace_gif.py。
//   cd ~/.claude/skills/playwright-skill/skills/playwright-skill && NODE_PATH=$PWD/node_modules node ~/claude/dev/gOpenKhmerDictionary/T2/dify/record_trace.js
// ログインの画面は撮らない。管理者のパスワードは ~/dev/dify/admin_account.txt から読み、画面にも出さない
const { chromium } = require('playwright');
const fs = require('fs');
const OUT = __dirname + '/trace_frames';
const acct = fs.readFileSync(process.env.HOME + '/dev/dify/admin_account.txt', 'utf8');
const email = /email: (.+)/.exec(acct)[1].trim(), pw = /password: (.+)/.exec(acct)[1].trim();
const APP_ID = fs.readFileSync(process.env.HOME + '/.config/gopenkhmerdictionary/dify_app_id', 'utf8').trim();
const BASE = 'http://127.0.0.1:8880', APP = BASE + '/app/' + APP_ID + '/workflow';
const W = 1440, H = 810;
const [JA, SCENE, RESPECT, LLM] = ['受験の前に、神社でお守りを買いました。', 'narration', '普通', 'q36'];

(async () => {
  fs.rmSync(OUT, { recursive: true, force: true });
  fs.mkdirSync(OUT, { recursive: true });
  const b = await chromium.launch({ headless: true, channel: 'chrome' });
  const c0 = await b.newContext({ locale: 'ja-JP' });
  const p0 = await c0.newPage();
  await p0.goto(BASE + '/signin');
  await p0.fill('input[type=email]', email);
  await p0.fill('input[type=password]', pw);
  await p0.keyboard.press('Enter');
  await p0.waitForURL(u => !u.pathname.includes('signin'), { timeout: 30000 });
  const state = await c0.storageState();
  await c0.close();

  const ctx = await b.newContext({ viewport: { width: W, height: H }, deviceScaleFactor: 2, locale: 'ja-JP', storageState: state });
  const p = await ctx.newPage();
  await p.goto(APP);
  await p.getByText('テスト実行').first().waitFor({ timeout: 120000 });
  await p.waitForTimeout(2000);
  await p.getByRole('button', { name: 'サイドバーを折りたたむ' }).click().catch(() => {});
  await p.getByText('クリア', { exact: true }).click().catch(() => {});
  await p.waitForTimeout(800);
  try {                                        // 図を画面に合わせる
    await p.getByText(/^\d+%$/).last().click({ timeout: 5000 });
    await p.waitForTimeout(600);
    await p.getByText('画面に合わせる', { exact: true }).last().click({ timeout: 5000 });
  } catch (e) { await p.keyboard.press('Escape').catch(() => {}); }
  await p.waitForTimeout(1200);

  // ここから撮る（Page.captureScreenshot を、範囲と 2倍を決めて続けて呼ぶ。1秒に 20コマほど）
  const cdp = await ctx.newCDPSession(p);
  const frames = [];
  let rec = true;
  const loop = (async () => {
    while (rec) {
      const t = Date.now() / 1000;
      const r = await cdp.send('Page.captureScreenshot', { format: 'jpeg', quality: 88, clip: { x: 0, y: 0, width: W, height: H, scale: 2 } }).catch(() => null);
      if (!r) continue;
      const name = `f${String(frames.length).padStart(5, '0')}.jpg`;
      fs.writeFileSync(`${OUT}/${name}`, Buffer.from(r.data, 'base64'));
      frames.push({ name, t });                // 1970 年からの秒（marks と同じ時計）
    }
  })();
  const start = Date.now();
  const now = () => Date.now() / 1000;
  const marks = [];
  const box = async loc => {                   // 同じ字が図とパネルの両方にあるので、当たった物を全部書く
    const out = [];
    for (const one of await loc.all().catch(() => [])) {
      const r = await one.boundingBox().catch(() => null);
      if (r) out.push({ x: r.x, y: r.y, w: r.width, h: r.height });
    }
    return out;
  };
  const mark = async (scene, items) => {
    const out = {};
    for (const [k, loc] of Object.entries(items)) out[k] = await box(loc);
    marks.push({ scene, t: now(), boxes: out });
  };
  await p.waitForTimeout(1500);

  // ① 文を入れて、実行開始
  await p.getByText('テスト実行').first().click();
  await p.waitForTimeout(1200);
  const input = p.getByPlaceholder('日本語の原文（1文）');
  await input.click();
  await input.fill('');
  await input.pressSequentially(JA, { delay: 70 });
  const vals = [SCENE, RESPECT, LLM];
  for (let k = 0; k < 3; k++) {
    await p.getByRole('combobox').nth(k).click();
    await p.waitForTimeout(400);
    await p.getByRole('option', { name: vals[k], exact: true }).click();
    await p.waitForTimeout(400);
  }
  try {
    await p.getByText(/^\d+%$/).last().click({ timeout: 5000 });
    await p.waitForTimeout(500);
    await p.getByText('画面に合わせる', { exact: true }).last().click({ timeout: 5000 });
  } catch (e) { await p.keyboard.press('Escape').catch(() => {}); }
  await p.waitForTimeout(800);
  await mark('form', { input, start: p.getByText('実行開始') });
  await p.waitForTimeout(1500);
  await p.getByText('実行開始').click({ timeout: 15000 });
  const tRun = now();

  // ② ノードが順に動く（図の上の、② の箱を印にする）
  await p.waitForTimeout(600);
  await mark('running', { write: p.getByText(/ローカル LLM が訳を書/), look: p.getByText(/辞書を引く/), loop: p.getByText(/LLM が訳し、辞書が答え合わせ/) });
  await p.waitForFunction(() => !/Running/.test(document.body.innerText.match(/Test Run[^\n]*/)?.[0] || ''), null, { timeout: 600000 }).catch(() => {});
  const tDone = now();
  await p.waitForTimeout(2000);

  // ③ 結果タブ
  await p.getByText('結果', { exact: true }).click().catch(() => {});
  await p.waitForTimeout(800);
  await mark('result', { tab: p.getByText('結果', { exact: true }), text: p.getByText(/មុនពេលប្រឡង/) });
  await p.waitForTimeout(4000);

  // ④ 実行追跡タブ
  await p.getByText('実行追跡', { exact: true }).click().catch(() => {});
  await p.waitForTimeout(1200);
  await mark('trace', { tab: p.getByText('実行追跡', { exact: true }), look: p.getByText(/辞書を引く（ヒントのカード）/), loop: p.getByText(/LLM が訳し、辞書が答え合わせ/), sec: p.getByText(/^\d+\.\d+ s$/) });
  await p.waitForTimeout(5000);

  rec = false;
  await loop;
  await p.waitForTimeout(500);
  fs.writeFileSync(`${OUT}/marks.json`, JSON.stringify({ W, H, dpr: 2, tRun, tDone, marks, frames }, null, 1));
  console.log('frames', frames.length, 'run', tRun, 'done', tDone);
  await ctx.close();
  await b.close();
})().catch(e => { console.error('ERR', e.message); process.exit(1); });
