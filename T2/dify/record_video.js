// T2: Dify の画面で、gOpenKhmerDictionary の流れ図（引く → ローカル LLM → 答え合わせ）が動く様子を動画に撮る。
// 下敷きは gKhmerDictionary の dify/record_video.js。流れ図がよく見えるように、実行中も図の全体（画面に合わせる）で撮る。
// 動かし方は T2/README.md の「Dify の動画を撮る」。アプリの番号は ~/.config/gopenkhmerdictionary/dify_app_id から読む
const { chromium } = require('playwright');
const fs = require('fs');
const OUT = __dirname;
const DRY = process.argv.includes('--dry');
const acct = fs.readFileSync(process.env.HOME + '/dev/dify/admin_account.txt', 'utf8');
const email = /email: (.+)/.exec(acct)[1].trim(), pw = /password: (.+)/.exec(acct)[1].trim();
const APP_ID = fs.readFileSync(process.env.HOME + '/.config/gopenkhmerdictionary/dify_app_id', 'utf8').trim();
const BASE = 'http://127.0.0.1:8880', APP = BASE + '/app/' + APP_ID + '/workflow';
const W = 1920, H = 1080;
const RUNS = [['受験の前に、神社でお守りを買いました。', 'narration', '普通', 'q36'], ['明日の試験、お互いファイトだよ！', 'youth', 'くだけた', 'deepseek9b']];

(async () => {
  const b = await chromium.launch({ headless: true, channel: 'chrome' });
  // ログインは、撮らない（パスワードの欄を動画に入れない）
  const c0 = await b.newContext({ locale: 'ja-JP' });
  const p0 = await c0.newPage();
  await p0.goto(BASE + '/signin');
  await p0.fill('input[type=email]', email);
  await p0.fill('input[type=password]', pw);
  await p0.keyboard.press('Enter');
  await p0.waitForURL(u => !u.pathname.includes('signin'), { timeout: 30000 });
  const state = await c0.storageState();
  await c0.close();

  const ctx = await b.newContext({ viewport: { width: W, height: H }, locale: 'ja-JP', storageState: state,
    ...(DRY ? {} : { recordVideo: { dir: OUT + '/video', size: { width: W, height: H } } }) });
  const p = await ctx.newPage();
  const shot = async n => p.screenshot({ path: `${OUT}/s_${n}.png` });
  await p.goto(APP);
  await p.getByText('テスト実行').first().waitFor({ timeout: 120000 });
  await p.waitForTimeout(2000);
  await p.getByRole('button', { name: 'サイドバーを折りたたむ' }).click().catch(() => {});
  await p.waitForTimeout(800);

  const zoom = async label => {               // 右下の拡大率のメニューから選ぶ（実行中に押せないときは、そのまま進む）
    try {
      await p.getByText(/^\d+%$/).last().click({ timeout: 5000 });
      await p.waitForTimeout(700);
      await p.getByText(label, { exact: true }).last().click({ timeout: 5000 });
    } catch (e) {
      await p.keyboard.press('Escape').catch(() => {});
      if (label === '画面に合わせる') { await p.mouse.click(700, 980).catch(() => {}); await p.keyboard.press('Shift+1').catch(() => {}); }   // Dify の「画面に合わせる」のキー
    }
    await p.waitForTimeout(1200);
  };
  await p.getByText('クリア', { exact: true }).click().catch(() => {});
  await p.waitForTimeout(800);
  await zoom('画面に合わせる');
  await shot('1_fit');
  await p.waitForTimeout(5000);               // 図の全体を見せる

  for (let i = 0; i < RUNS.length; i++) {
    const [ja, scene, respect, llm] = RUNS[i];
    await p.getByText('クリア', { exact: true }).click().catch(() => {});   // 前の実行の印（緑）を消す
    await p.waitForTimeout(800);
    await p.getByText('テスト実行').first().click();
    await p.waitForTimeout(1500);
    const box = p.getByPlaceholder('日本語の原文（1文）');
    await box.click();
    await box.fill('');
    await box.pressSequentially(ja, { delay: 60 });
    const vals = [scene, respect, llm];
    for (let k = 0; k < 3; k++) {
      await p.getByRole('combobox').nth(k).click();
      await p.waitForTimeout(600);
      await p.getByRole('option', { name: vals[k], exact: true }).click();
      await p.waitForTimeout(600);
    }
    await shot(`${i}_2_form`);
    await p.waitForTimeout(2000);
    if (DRY && i === 0) { await p.getByText('実行開始').click({ timeout: 15000 }); await p.waitForTimeout(6000); await shot('0_3_running'); }
    else await p.getByText('実行開始').click({ timeout: 15000 });
    // 実行中は、図の全体で見せる（動いている箱が青、終わった箱が緑。ループが回る所が見える）
    await p.waitForTimeout(1500);
    await zoom('画面に合わせる');
    await p.waitForTimeout(1500);
    await p.getByText('実行追跡', { exact: true }).click().catch(() => {});
    await p.getByText(/Test Run#\d+|SUCCESS|成功/).first().waitFor({ timeout: 900000 }).catch(() => {});
    await p.waitForFunction(() => !/Running/.test(document.body.innerText.match(/Test Run[^\n]*/)?.[0] || ''), null, { timeout: 900000 }).catch(() => {});
    await p.waitForTimeout(3000);
    await shot(`${i}_4_trace`);
    await p.waitForTimeout(4000);
    await p.getByText('結果', { exact: true }).click().catch(() => {});
    await p.waitForTimeout(1500);
    await shot(`${i}_5_result`);
    await p.waitForTimeout(6000);
    await p.mouse.click(W - 30, 85).catch(() => {});             // 実行のパネルを閉じる
    await p.waitForTimeout(1000);
    await zoom('画面に合わせる');               // 通った道（緑）を、図の全体で見せる
    await shot(`${i}_6_path`);
    await p.waitForTimeout(7000);
  }
  await p.waitForTimeout(2000);
  const v = p.video();
  await ctx.close();
  if (v) console.log('video', await v.path());
  await b.close();
})().catch(e => { console.error('ERR', e.message); process.exit(1); });
