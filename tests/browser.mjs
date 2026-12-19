// Run against a fresh Compose library. The only recording is the built-in demo.
import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { chromium } from 'playwright-core';

const browser = await chromium.launch({ channel: 'chrome' });
try {
  const page = await browser.newPage({ locale: 'en-US', permissions: ['clipboard-read', 'clipboard-write'] });
  page.setDefaultTimeout(15000);
  const errors = [];
  page.on('pageerror', error => errors.push(error.message));
  const at = selector => page.locator(selector);
  const times = () => at('#results time').allTextContents();
  const count = n => page.waitForFunction(n => document.querySelectorAll('.result').length === n, n);
  const clock = value => page.waitForFunction(value => document.querySelector('#time').textContent === value, value);

  async function downloadNotes({ current = false, captions = true } = {}) {
    await at('#export-notes').click();
    await at('#notes-modal').waitFor();
    assert.ok(await at('#notes-modal').evaluate(d => d.scrollWidth <= d.clientWidth));
    assert.ok(await at('#notes-all').isChecked());
    assert.ok(await at('#notes-subtitles').isChecked());
    if (current) await at('#notes-current').check();
    if (!captions) await at('#notes-subtitles').uncheck();
    const pending = page.waitForEvent('download');
    await at('#download-notes').click();
    const file = await pending;
    assert.equal(file.suggestedFilename(), 'screencast-edits.md');
    const doc = await readFile(await file.path(), 'utf8');
    await file.delete();
    await at('#notes-modal').waitFor({ state: 'hidden' });
    console.log(`Downloaded ${current ? 'selected' : 'filtered'} notes: ${doc.match(/^### /gm)?.length} edits, ${doc.match(/^> \*\*/gm)?.length || 0} captions`);
    return doc;
  }

  // Measure the media clock on the first playing event, not the requested seek.
  async function playback(button, expected) {
    await at('#player').evaluate(video => {
      window.firstPlaying = null;
      video.addEventListener('playing', () => {
        window.firstPlaying = video.currentTime;
        video.pause();
      }, { once: true });
    });
    await at(button).click();
    await page.waitForFunction(() => window.firstPlaying !== null);
    const actual = await page.evaluate(() => window.firstPlaying);
    console.log(`${button} expected ${expected}s, playing at ${actual}s`);
    assert.ok(Math.abs(actual - expected) < 0.2);
    if (expected === 6.5) {
      await page.waitForFunction(() => document.querySelector('video').textTracks[0]?.activeCues?.length);
      assert.equal(await at('#player').evaluate(v => v.textTracks[0].activeCues[0].startTime), 6.5);
    }
    await at('#play').click();
    await at('#still').waitFor();
    assert.equal(await at('#player').getAttribute('src'), null);
  }

  await page.goto('http://127.0.0.1:7921');
  await at('#demo').click();
  await at('#cue p').filter({ hasText: 'upload limit' }).waitFor();
  await at('#jobs').waitFor({ state: 'hidden', timeout: 90000 });
  await at('#still').waitFor();
  await at('#query').clear();
  await count(8);
  assert.equal(await at('.cue-badge').count(), 4);
  await at('[data-source=changes]').click();
  await count(3);
  await at('#edit-bar').waitFor();
  await at('#query').fill('client_max_body_size');
  await count(2);
  assert.deepEqual(await times(), ['00:00 → 00:03', '00:03 → 00:06']);
  await at('#next').click();
  await clock('00:06');
  const after = await at('#image').getAttribute('src');
  const filtered = await downloadNotes();
  assert.match(filtered, /^# Edit notes\n\nAll edits · `client_max_body_size`/);
  assert.deepEqual(filtered.match(/^### .*$/gm), ['### 00:00 → 00:03', '### 00:03 → 00:06']);
  assert.match(filtered, /> \*\*00:03\.250\*\* 先把请求体上限提高到 10m。/);
  assert.match(filtered, /> \*\*00:06\.500\*\* 上传限制改为 100m/);
  assert.doesNotMatch(filtered, /proxy_read_timeout|00:09/);
  const single = await downloadNotes({ current: true, captions: false });
  assert.deepEqual(single.match(/^### .*$/gm), ['### 00:03 → 00:06']);
  assert.match(single, /-     client_max_body_size 10m;\n\+     client_max_body_size 100m;/);
  assert.doesNotMatch(single, /^> /m);
  await page.keyboard.press('ArrowLeft');
  await clock('00:03');
  const before = await at('#image').getAttribute('src');
  assert.notEqual(before, after);

  await at('#query').fill('10m');
  await at('#lines .added mark').filter({ hasText: '10m' }).waitFor();
  await at('[data-direction=added]').click();
  await count(1);
  assert.deepEqual(await times(), ['00:00 → 00:03']);
  await at('[data-direction=removed]').click();
  await at('#side-before[aria-pressed=true]').waitFor();
  assert.deepEqual(await times(), ['00:03 → 00:06']);
  assert.equal(await at('#lines .removed.found mark').textContent(), '10m');
  assert.equal(await at('#image').getAttribute('src'), before);
  await at('#image').evaluate(img => img.decode());
  await at('#focus').waitFor();
  await at('#expand').click();
  assert.equal(await at('#zoom img').getAttribute('src'), before);
  await at('#zoom button').click();
  await at('#text').click();
  const oldLine = '    client_max_body_size 10m;';
  assert.equal(await at('#lines .found code').textContent(), oldLine);
  await at('#lines .found .line-copy').click();
  await page.waitForFunction(async line => await navigator.clipboard.readText() === line, oldLine);
  await clock('00:03');
  await playback('#play', 3);
  await playback('#replay', 4);
  await at('#side-after').click();
  await clock('00:06');
  assert.equal(await at('#image').getAttribute('src'), after);
  await at('#image').evaluate(img => img.decode());
  assert.equal(await at('#focus').isVisible(), false);
  assert.match(await at('#lines').textContent(), /client_max_body_size 100m;/);
  await playback('#play', 6);

  await page.setViewportSize({ width: 375, height: 812 });
  for (const label of ['Edit history', '变更记录']) {
    if (label === '变更记录') await at('#locale').click();
    await at('#results-label').filter({ hasText: label }).waitFor();
    assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
    assert.ok(await at('#replay').isVisible());
  }
  const removed = await downloadNotes({ current: true });
  assert.match(removed, /^# 变更笔记\n\n匹配移除行 · `10m`/);
  assert.deepEqual(removed.match(/^### .*$/gm), ['### 00:03 → 00:06']);
  assert.match(removed, /-     client_max_body_size 10m;\n\+     client_max_body_size 100m;/);
  assert.match(removed, /> \*\*00:06\.500\*\*/);
  await at('#query').fill('server_name');
  await at('#fix').waitFor();
  assert.equal(await at('#export-notes').isVisible(), false);
  await at('#fix').click();
  await count(4);
  assert.equal(await at('[data-source=screen]').getAttribute('aria-pressed'), 'true');
  assert.equal(await at('#directions').isVisible(), false);
  await at('[data-source=subtitles]').click();
  await at('#query').fill('upload limit');
  await at('#cue p mark').waitFor();
  await clock('00:06.500');
  assert.equal(await at('#edit-bar').isVisible(), false);
  await playback('#play', 6.5);
  assert.deepEqual(errors, []);
  console.log('Edit filters, screenshots, copy, mobile layout and subtitle playback passed.');
} finally {
  await browser.close();
}
