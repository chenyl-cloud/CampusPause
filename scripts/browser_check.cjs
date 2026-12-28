// Dev-only browser UI smoke test (1440 / 390 / 320), no credentials, no remote network.
const {chromium}=require('playwright');
const {spawn}=require('node:child_process');
const assert=require('node:assert/strict');
const path=require('node:path'), fs=require('node:fs');
const out=process.env.CP_SCREENSHOTS;
const root=path.resolve(__dirname,'..');

async function run(empty) {
  const proc=spawn(process.env.PYTHON||'python3',['-m','checks.browser_server',...(empty?['--empty']:[])],{cwd:root,env:{...process.env,DEEPSEEK_API_KEY:''}});
  proc.stderr.pipe(process.stderr);
  let browser;
  try {
    const url=await new Promise((ok,no)=>{proc.stdout.once('data',b=>ok(String(b).trim()));proc.once('exit',c=>no(Error('Server failed '+c)))});
    browser=await chromium.launch({headless:true,...(process.env.CP_CHROME?{executablePath:process.env.CP_CHROME}:{})});
    for (let width of [1440,390,320]) {
      const page=await browser.newPage({viewport:{width,height:width===1440?920:800}});
      const errors=[];
      page.setDefaultTimeout(5000);
      page.on('pageerror',e=>errors.push(e.message));
      await page.route('**/*',route=>route.request().url().startsWith(url)?route.continue():route.abort());
      await page.goto(url);
      const sel=s=>page.locator(s).first();
      const click=async s=>{await sel(s).click();await page.waitForFunction(()=>!document.body.hasAttribute('aria-busy'))};
      const act=k=>click('[data-do="'+k+'"]');
      const snap=async key=>{
        const state=await page.evaluate(()=>[document.documentElement.scrollWidth,innerWidth]);
        assert(state[0]<=state[1],key+' horizontal overflow '+state);
        if(out){fs.mkdirSync(out,{recursive:true});await page.screenshot({path:path.join(out,width+'-'+key+'.png'),fullPage:true});}
      };
      if(empty) {
        await sel('[data-do="setup"]').waitFor();
        await snap('empty');
        await act('setup');
        assert(await sel('dialog').isVisible());
        await page.keyboard.press('Escape');
        await act('space');
        await sel('[data-do="example"]').waitFor();
        await act('example');
        await sel('[data-plan]').waitFor();
        await snap('demo');
        await act('trial');
        await sel('dialog [name=minutes]').fill('10');
        await click('dialog button[type=submit]');
        await act('apply');
        assert.match(await sel('[data-plan]').innerText(),/17:50/);
        await act('propose');
        await click('dialog button[type=submit]');
        await act('feedback');
        assert.equal(await page.locator('[data-plan]').count(),0);
        await act('arrange');
        await sel('dialog [name=activity]').selectOption('walk');
        await click('dialog button[type=submit]');
        await sel('[data-plan]').waitFor();
        await act('space');
        await click('dialog button[type=submit]');
        await sel('[data-do=setup]').waitFor();
      } else {
        await sel('.guide').waitFor();
        await snap('guide');
        assert.match(await sel('.guide').innerText(),/开始前三步/);
        await act('start');
        // Step 2: quick-fill yesterday's 4 basic fields
        await act('quickBasic');
        await sel('dialog select[name="q4"]').selectOption('2');
        await sel('dialog select[name="q2"]').selectOption('3');
        await sel('dialog select[name="q6_7"]').selectOption('2');
        await sel('dialog select[name="q6_6"]').selectOption('3');
        await click('dialog button[type=submit]');
        assert.match(await sel('[data-diary]').innerText(),/4\/6/);
        async function say(text) {
          await sel('#message').fill(text);
          await sel('#message').press('Enter');
          await page.getByText(text,{exact:true}).last().waitFor();
          await page.waitForFunction(()=>!document.body.hasAttribute('aria-busy'));
        }
        // Step 3: chat completes Q3/Q5 -> F6 runs (41.8%) -> 10m read -> guide auto-hides!
        await act('fillSample');
        await sel('#message').press('Enter');
        await page.waitForFunction(()=>!document.body.hasAttribute('aria-busy'));
        await sel('[data-forecast]').waitFor();
        const turnRect=await page.locator('.turn').last().evaluate(el=>{const r=el.getBoundingClientRect();return {top:r.top,bottom:r.bottom,vh:innerHeight};});
        assert(turnRect.bottom>0&&turnRect.top<turnRect.vh,'first reply scrolled out of viewport '+JSON.stringify(turnRect));
        assert.match(await sel('[data-forecast]').innerText(),/41\.8%/);
        assert.equal(await page.locator('[data-forecast] .prob-meter').count(),1);
        assert.match((await sel('.trail').innerText()).replace(/\s+/g,' '),/更新回顾 6\/6.*F6 自动计算 41\.8%.*10 分钟/);
        assert.match(await sel('[data-plan]').innerText(),/10 分钟/);
        assert.equal(await page.locator('.guide').count(),0);
        assert.match(await sel('.diary-bar').innerText(),/专注 2.*情绪 2/);
        await snap('v7-loop');
        // Undo diary update restores 4/6
        await act('undoDiary');
        assert.match(await sel('[data-diary]').innerText(),/4\/6/);
        await say("强调一处");
        assert.equal(await page.locator('details.guide.compact').count(),1);
        const emTurn=page.locator('.turn').filter({hasText:'强调一处'}).last();
        assert.equal(await emTurn.locator('.answer p strong').innerText(),'要点');
        assert.equal(await emTurn.locator('.answer p img').count(),0);
        assert.match(await emTurn.locator('.answer p').innerText(),/<img src=x/);
        const privateText='这轮别记，听我说说就好。';
        await sel('#message').fill(privateText);
        await sel('#message').press('Enter');
        await page.locator('.turn').getByText('你慢慢说。',{exact:true}).waitFor();
        await page.reload();
        await page.getByText('强调一处',{exact:true}).waitFor();
        assert.doesNotMatch(await sel('body').innerText(),/你慢慢说|听我说说就好/);
        await say("请安排阅读");
        assert.match(await sel('[data-plan]').innerText(),/首选[\s\S]*备选/);
        // Private suggestion renders separate read-only ephemeral card & preserves formal plan
        await sel('#message').fill('这轮别记，给个室内建议');
        await sel('#message').press('Enter');
        await page.waitForFunction(()=>!document.body.hasAttribute('aria-busy'));
        await sel('[data-ephemeral-plan]').waitFor();
        assert.match(await sel('[data-ephemeral-plan]').innerText(),/仅本次建议/);
        assert.equal(await page.locator('[data-ephemeral-plan] button').count(),0);
        assert.match(await sel('[data-plan]').innerText(),/读几页书/);
        await page.reload();
        assert.equal(await page.locator('[data-ephemeral-plan]').count(),0);
        assert.match(await sel('[data-plan]').innerText(),/读几页书/);
        await say("改成听歌");
        await snap('plan');
        assert.match(await sel('[data-plan]').innerText(),/听一会儿音乐/);
        await act('undo');
        assert.match(await sel('[data-plan]').innerText(),/读几页书/);
        // Check #diary 14-day energy bar chart at all widths
        await click('a[href="#diary"]');
        await sel('.energy-bars').waitFor();
        await snap('diary');
        await click('a[href="#today"]');
        await act('settings');
        await snap('settings');
        await act('prefs');
        await act('choose');
        await sel('#prefChatScope').check();
        await act('confirmPref');
        assert.match(await page.locator('dialog').innerText(),/本机排序 \+ 对话参考/);
        await act('togglePrefScope');
        assert.match(await page.locator('dialog').innerText(),/仅本机排序/);
        await act('removePref');
        assert.doesNotMatch(await page.locator('dialog').innerText(),/到期/);
        await page.keyboard.press('Escape');
        await act('new');
        if(await sel('dialog').isVisible())await click('dialog button[type=submit]');
        assert.equal(await page.locator('[data-plan]').count(),0);
        assert.equal(await page.locator('.turn').count(),0);
        await say('重发测试'+width);
        await act('retry');
        await page.getByText('你好，今天过得怎样？',{exact:true}).first().waitFor();
        await act('settings');await act('revoke');
        await click('dialog button[type=submit]');
        await sel('[data-do=start]').waitFor();
        assert.equal(await page.locator('#message').count(),0);
        await act('start');
        await sel('#message').waitFor();
        await click('a[href="#study"]');
        await page.getByText('0.5751',{exact:true}).first().waitFor();
        await snap('study');
      }
      assert.deepEqual(errors,[]);
      console.log('ok',width,empty?'no-key':'conversation');
      await page.close();
    }
  } finally {if(browser)await browser.close();proc.kill();}
}
run(true).then(()=>run(false)).catch(err=>{console.error(err);process.exitCode=1;});
