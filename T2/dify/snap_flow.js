// T2: Dify の流れ図の全体を 2倍の細かさで撮り、ノードごとの位置（CSS の px）を flow_nodes.json に書く。
// make_step_gif.py が、赤い枠をノードの順に動かす GIF を作るのに使う。ログインの画面は撮らない
//   cd ~/.claude/skills/playwright-skill/skills/playwright-skill && NODE_PATH=$PWD/node_modules node ~/claude/dev/gOpenKhmerDictionary/T2/dify/snap_flow.js
const { chromium } = require('playwright');
const fs = require('fs');
const OUT = __dirname + '/flow_snap';
const acct = fs.readFileSync(process.env.HOME + '/dev/dify/admin_account.txt', 'utf8');
const email = /email: (.+)/.exec(acct)[1].trim(), pw = /password: (.+)/.exec(acct)[1].trim();
const APP_ID = fs.readFileSync(process.env.HOME + '/.config/gopenkhmerdictionary/dify_app_id', 'utf8').trim();
const BASE = 'http://127.0.0.1:8880', APP = BASE + '/app/' + APP_ID + '/workflow';
const W = 1440, H = 810;

(async () => {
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
  await p.getByText('クリア', { exact: true }).click().catch(() => {});   // 前の実行の印（緑）を消す
  await p.waitForTimeout(800);
  try {
    await p.getByText(/^\d+%$/).last().click({ timeout: 5000 });
    await p.waitForTimeout(600);
    await p.getByText('画面に合わせる', { exact: true }).last().click({ timeout: 5000 });
  } catch (e) { await p.keyboard.press('Escape').catch(() => {}); }
  await p.mouse.move(5, H - 5);
  await p.waitForTimeout(1500);
  await p.screenshot({ path: OUT + '/flow.png' });
  const nodes = await p.$$eval('.react-flow__node', els => els.map(e => {
    const r = e.getBoundingClientRect();
    return { id: e.getAttribute('data-id'), type: [...e.classList].find(c => c.startsWith('react-flow__node-')), title: (e.innerText || '').split('\n')[0], x: r.x, y: r.y, w: r.width, h: r.height };
  }));
  fs.writeFileSync(OUT + '/flow_nodes.json', JSON.stringify({ W, H, dpr: 2, nodes }, null, 1));
  console.log(nodes.map(n => `${n.id} ${Math.round(n.x)},${Math.round(n.y)} ${Math.round(n.w)}x${Math.round(n.h)} ${n.title}`).join('\n'));
  await b.close();
})().catch(e => { console.error('ERR', e.message); process.exit(1); });
