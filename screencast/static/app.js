import { $, t, language, toggleLanguage, caption, title, el, icon, clock } from './ui.js';

const player = $('#player');
const query = $('#query');
const scope = $('#scope');
const importer = $('#import-modal');
const library = $('#library-modal');
let videos = [], hits = [], files = [];
let frame, active = -1, mode = 'text', more = false;
let searchId = 0, selectionId = 0, refreshId = 0, filterTimer, pollTimer, toastTimer;
const byId = id => videos.find(v => v.id === id);
const busy = v => ['queued', 'indexing'].includes(v.state);

function toast(message) {
  const node = $('#toast');
  const parent = $('dialog[open]') || document.body;
  parent.append(node);
  node.textContent = message;
  node.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => node.hidden = true, 3800);
}
async function api(path, method = 'GET', body) {
  const response = await fetch(`/api/${path}`, { method, body, headers: { 'X-Screencast-Diff': '1' } });
  if (!response.ok) {
    const key = { 409: 'busy', 413: 'tooLarge', 415: 'format', 422: 'badVideo' }[response.status];
    throw new Error(key || 'error');
  }
  if (response.status !== 204) return response.json();
}
function fail(error) {
  toast(t(['busy', 'tooLarge', 'format', 'badVideo'].includes(error.message) ? error.message : 'error'));
}
async function copy(value) {
  try {
    await navigator.clipboard.writeText(value);
    toast(t('copied'));
    return;
  } catch {
    // Older browsers, non-secure origins and some embedded views cannot use
    // the asynchronous clipboard API. Keep a selectable copy as a last resort.
  }
  const area = $('#copy-value');
  area.value = value;
  const modal = $('#copy-modal');
  modal.showModal();
  area.select();
  try {
    if (document.execCommand('copy')) {
      modal.close();
      toast(t('copied'));
    }
  } catch { /* The selected text remains available to the user. */ }
}
function intervals(select, value) {
  select.replaceChildren(...[500, 1000, 2000, 5000].map(ms => new Option(ms / 1000 + t('sec'), ms)));
  select.value = value;
  title(select, 'interval');
}
function localize() {
  document.documentElement.lang = language === 'zh' ? 'zh-CN' : 'en';
  $('#locale').textContent = language === 'zh' ? 'English' : '中文';
  document.querySelectorAll('[data-label], [data-icon]').forEach(node => caption(node, node.dataset.label, node.dataset.icon));
  document.querySelectorAll('[data-close]').forEach(node => title(node, 'close'));
  for (const key of ['prev', 'next']) title($('#' + key), key);
  title($('#expand'), 'zoom');
  title(scope, 'library');
  title(query, 'search');
  query.placeholder = t('search');
  intervals($('#interval'), $('#interval').value || 1000);
  $('#image').alt = t('selected');
}
function selectScope(id = scope.value) {
  scope.replaceChildren(new Option(t('all'), ''), ...videos.map(v => new Option(v.name, v.id)));
  scope.value = byId(Number(id)) ? id : '';
}
function status(v) {
  if (v.state === 'indexing' && v.duration_ms) return `${t(v.state)} ${Math.min(99, Math.floor(100 * v.progress_ms / v.duration_ms))}%`;
  return t(v.state);
}
function drawJobs() {
  const job = videos.find(v => v.state === 'indexing') || videos.find(busy) || videos.find(v => v.state === 'failed');
  $('#jobs').hidden = !job;
  if (job) {
    $('#jobs').textContent = `${status(job)}   ${job.name}`;
    $('#jobs').classList.toggle('failed', job.state === 'failed');
  }
}
function showLibrary() {
  $('#videos').replaceChildren();
  for (const v of videos) {
    const item = el('div', 'record');
    const info = el('div', 'record-info');
    const open = el('button', 'link', v.name);
    open.onclick = () => {
      library.close();
      scope.value = v.id;
      query.value = '';
      search();
    };
    const line = el('small', 'state', `${status(v)} · ${clock(v.duration_ms)} · ${(v.size / 1048576).toFixed(2)} MB`);
    line.dataset.video = v.id;
    info.append(open, line);
    item.append(info);
    if (!busy(v)) {
      const interval = el('select', 'small');
      intervals(interval, v.interval_ms);
      const retry = el('button', 'icon-button');
      title(retry, 'retry');
      retry.append(icon('retry'));
      retry.onclick = async () => {
        const data = new FormData();
        data.append('interval', interval.value);
        try {
          await api(`videos/${v.id}/reindex`, 'POST', data);
          library.close();
          query.value = '';
          await refresh(v.id);
        } catch (error) { fail(error); }
      };
      item.append(interval, retry);
    }
    const remove = el('button', 'icon-button');
    remove.append(icon('trash'));
    title(remove, 'remove');
    remove.onclick = () => {
      $('#remove-name').textContent = v.name;
      const modal = $('#delete-modal');
      modal.showModal();
      $('#confirm-remove').onclick = async () => {
        if (frame?.video_id === v.id) stopPlayback();
        try {
          await api(`videos/${v.id}`, 'DELETE');
          modal.close();
          library.close();
          await refresh();
        } catch (error) { modal.close(); fail(error); }
      };
    };
    item.append(remove);
    $('#videos').append(item);
  }
  if (!library.open) library.showModal();
}
async function refresh(focusVideo, polling = false) {
  clearTimeout(pollTimer);
  const requestId = ++refreshId;
  try {
    const data = await api('videos');
    if (requestId !== refreshId) return;
    const fingerprint = list => list.map(v => [v.id, v.state, v.frames].join(':')).join(',');
    const changed = fingerprint(videos) !== fingerprint(data.videos);
    videos = data.videos;
    $('#start').hidden = !!videos.length;
    $('#studio').hidden = $('#add').hidden = $('#manage').hidden = !videos.length;
    if (changed || !polling) {
      selectScope(focusVideo);
      if (library.open) showLibrary();
    }
    drawJobs();
    if (!videos.length) {
      stopPlayback();
      frame = null;
      hits = [];
      return;
    }
    if (!polling || changed) await search({ preserve: polling });
    if (videos.some(busy) && requestId === refreshId) pollTimer = setTimeout(() => refresh(undefined, true), 1400);
  } catch (error) {
    fail(error);
    if (requestId === refreshId) pollTimer = setTimeout(() => refresh(), 4000);
  }
}
function showEmpty() {
  const current = scope.value ? [byId(Number(scope.value))] : videos;
  const job = current.find(busy);
  const failed = current.some(v => v.state === 'failed');
  const filtered = query.value.trim();
  $('#empty-title').textContent = job ? t(job.state) : failed ? t('failed') : t(filtered ? 'empty' : 'blank');
  $('#empty-text').textContent = job ? t('wait') : failed ? t('badVideo') : filtered ? t('try') : '';
  $('#fix').hidden = !!job;
  $('#fix').textContent = filtered && !failed ? t('clear') : t('library');
  $('#fix').onclick = filtered && !failed ? () => { query.value = ''; scope.value = ''; search(); } : showLibrary;
}
async function search({ append = false, preserve = false } = {}) {
  const seq = ++searchId;
  const params = new URLSearchParams({ q: query.value, offset: append ? hits.length : 0 });
  if (scope.value) params.set('video', scope.value);
  try {
    const data = await api('search?' + params);
    if (seq !== searchId) return;
    const previous = frame?.id;
    hits = append ? hits.concat(data.items) : data.items;
    more = data.more;
    const idx = append || preserve ? hits.findIndex(r => r.id === previous) : -1;
    active = Math.max(0, idx);
    drawResults();
    $('#placeholder').hidden = !!hits.length;
    if (!hits.length) {
      selectionId++;
      stopPlayback();
      frame = null;
      $('#detail').hidden = true;
      showEmpty();
    } else if (idx < 0) await select(active);
    else drawRail();
  } catch (error) { if (seq === searchId) fail(error); }
}
function drawResults() {
  $('#count').textContent = hits.length + (more ? '+' : '');
  $('#results-label').textContent = t(query.value.trim() ? 'results' : 'frames');
  const list = $('#results');
  list.replaceChildren();
  hits.forEach((hit, i) => {
    const row = el('button', 'result');
    row.setAttribute('aria-current', String(i === active));
    const thumb = el('span', 'thumbnail');
    const image = el('img', '');
    image.alt = '';
    image.loading = 'lazy';
    image.src = `/api/frames/${hit.id}/image`;
    thumb.append(image);
    const info = el('span', 'entry');
    const meta = el('span', 'meta');
    meta.append(el('time', '', clock(hit.ms)), el('span', 'file', byId(hit.video_id)?.name));
    const snippet = el('code', '', hit.snippet || t('blank'));
    const start = hit.snippet.toLowerCase().indexOf(query.value.toLowerCase());
    if (start >= 0 && query.value.trim()) {
      const end = start + query.value.length;
      snippet.replaceChildren(hit.snippet.slice(0, start), el('mark', '', hit.snippet.slice(start, end)), hit.snippet.slice(end));
    }
    info.append(meta, snippet);
    row.append(thumb, info);
    row.onclick = () => select(i, true);
    list.append(row);
  });
  $('#more').hidden = !more;
}
function stopPlayback() {
  player.onloadedmetadata = player.onerror = player.onseeked = null;
  if (player.hasAttribute('src')) {
    player.pause();
    player.removeAttribute('src');
    player.load();
  }
  player.hidden = true;
  $('#still').hidden = false;
  caption($('#play'), 'play', 'play');
}
function play() {
  if (!player.hidden) { stopPlayback(); return; }
  if (!frame) return;
  const selected = frame;
  function unavailable() {
    if (selected === frame && !player.hidden) {
      stopPlayback();
      toast(t('unsupported'));
    }
  }
  player.onerror = unavailable;
  player.onloadedmetadata = () => {
    const start = selected.ms / 1000;
    if (start === 0) {
      player.play().catch(unavailable);
      return;
    }
    // Setting currentTime before metadata is available can start at zero.
    player.onseeked = () => {
      player.onseeked = null;
      player.play().catch(unavailable);
    };
    player.currentTime = start;
  };
  player.src = `/api/videos/${selected.video_id}/media`;
  player.hidden = false;
  $('#still').hidden = true;
  caption($('#play'), 'still', 'still');
}
function outline(line) {
  const focus = $('#focus');
  focus.hidden = !line;
  if (!line) return;
  const [l, top, r, bottom] = line.box;
  Object.assign(focus.style, { left: `${l * 100}%`, top: `${top * 100}%`, width: `${(r - l) * 100}%`, height: `${(bottom - top) * 100}%` });
}
function drawRail() {
  const duration = byId(frame.video_id)?.duration_ms || 1;
  const percent = ms => `${Math.min(100, 100 * ms / duration)}%`;
  $('#marks').replaceChildren();
  hits.forEach((hit, i) => {
    if (hit.video_id !== frame.video_id) return;
    const dot = el('button', 'point');
    dot.style.left = percent(hit.ms);
    dot.title = clock(hit.ms);
    dot.setAttribute('aria-label', clock(hit.ms));
    dot.onclick = () => select(i);
    $('#marks').append(dot);
  });
  $('#cursor').style.left = percent(frame.ms);
  $('#time').textContent = clock(frame.ms);
  $('#length').textContent = clock(duration);
  $('#position').textContent = `${active + 1} / ${hits.length}${more ? '+' : ''}`;
  $('#prev').disabled = !active;
  $('#next').disabled = active === hits.length - 1 && !more;
}
function inspectFrame() {
  if (!frame) return;
  const diff = mode === 'diff';
  $('#diff').setAttribute('aria-pressed', String(diff));
  $('#text').setAttribute('aria-pressed', String(!diff));
  const change = $('#compare');
  change.hidden = !diff || !frame.previous;
  change.replaceChildren();
  if (!change.hidden) {
    const before = el('button', 'link', `${t('before')}  ${clock(frame.previous.ms)}`);
    before.onclick = () => enlarge(frame.previous.id);
    change.append(before, el('span', '', ` → ${clock(frame.ms)}`));
  }
  const lines = diff ? frame.diff : frame.lines;
  const container = $('#lines');
  container.replaceChildren();
  const match = hits[active]?.match;
  const selected = frame.lines[match];
  const markMatch = () => outline(selected);
  markMatch();
  if (!lines.length) container.append(el('p', 'notice', t(diff ? (frame.previous ? 'unchanged' : 'first') : 'blank')));
  const prefix = line => line.type === 'added' ? '+ ' : line.type === 'removed' ? '- ' : '';
  lines.forEach((line, i) => {
    const row = el('div', `line ${line.type || ''}`);
    if (!diff && i === match) row.classList.add('found');
    const text = el('code', '', line.text);
    const button = el('button', 'line-copy');
    title(button, 'line');
    button.append(icon('copy'));
    button.onclick = () => copy(line.text);
    row.append(el('span', 'num', diff ? prefix(line) : i + 1), text, button);
    if (!diff) {
      row.onmouseenter = () => outline(line);
      row.onmouseleave = markMatch;
    }
    container.append(row);
  });
  $('#copy').disabled = !lines.length;
  $('#copy').onclick = () => copy(lines.map(l => prefix(l) + l.text).join('\n'));
  const found = container.querySelector('.found');
  container.scrollTop = found ? found.offsetTop - container.offsetTop - 35 : 0;
}
async function select(i, jump = false) {
  if (i === hits.length && more) await search({ append: true });
  const hit = hits[i];
  if (!hit) return;
  const seq = ++selectionId;
  stopPlayback();
  try {
    const data = await api(`frames/${hit.id}`);
    if (seq !== selectionId || hit !== hits[i]) return;
    frame = data;
    active = i;
    $('#detail').hidden = false;
    $('#name').textContent = byId(frame.video_id)?.name;
    $('#image').src = `/api/frames/${frame.id}/image`;
    document.querySelectorAll('.result').forEach((row, j) => row.setAttribute('aria-current', String(i === j)));
    const target = $('#results').children[active];
    if (target) target.scrollIntoView({ block: 'nearest', inline: 'nearest' });
    drawRail();
    inspectFrame();
    if (jump && matchMedia('(max-width: 760px)').matches) $('#detail').scrollIntoView({ block: 'start' });
  } catch (error) { if (seq === selectionId) fail(error); }
}
function enlarge(id) {
  $('#zoom img').src = `/api/frames/${id}/image`;
  $('#zoom').showModal();
}
function choose(selected) {
  files = Array.from(selected);
  $('#chosen').textContent = files.length > 1 ? `${files.length} ${t('clips')}` : files[0]?.name || t('choose');
  $('#upload').disabled = !files.length;
  $('#upload-info').textContent = '';
}
function openImporter() {
  $('#file').value = '';
  choose([]);
  importer.showModal();
}
async function add(useDemo) {
  const progress = $('#upload-info');
  const controls = [$('#upload'), $('#file'), $('#demo'), $('#another-demo'), $('#first'), $('#interval'), $('#import-modal [data-close]')];
  controls.forEach(control => control.disabled = true);
  importer.oncancel = e => e.preventDefault();
  let imported;
  try {
    if (useDemo) {
      caption($('#demo'), 'creating');
      progress.textContent = t('creating');
      imported = await api('demo', 'POST');
    } else {
      for (const [i, file] of files.entries()) {
        if (file.size > 2 * 1024 ** 3) throw new Error('tooLarge');
        progress.textContent = `${t('uploading')} ${i + 1} / ${files.length}  ${file.name}`;
        const form = new FormData();
        form.append('file', file);
        form.append('interval', $('#interval').value);
        imported = await api('videos', 'POST', form);
      }
    }
    importer.close();
    if (!imported.added) toast(t('duplicate'));
  } catch (error) { fail(error); }
  finally {
    importer.oncancel = null;
    controls.forEach(control => control.disabled = false);
    $('#upload').disabled = !files.length;
    caption($('#demo'), 'demo', 'play');
    progress.textContent = '';
    if (imported) {
      query.value = useDemo ? 'client_max_body_size' : '';
      mode = 'text';
      await refresh(imported.id);
    }
  }
}

for (const id of ['#add', '#first']) $(id).onclick = openImporter;
for (const id of ['#demo', '#another-demo']) $(id).onclick = () => add(true);
for (const id of ['#jobs', '#manage']) $(id).onclick = showLibrary;
for (const id of ['text', 'diff']) $('#' + id).onclick = () => { mode = id; inspectFrame(); };
for (const btn of document.querySelectorAll('[data-close]')) btn.onclick = () => btn.closest('dialog').close();
$('#file').onchange = e => choose(e.target.files);
$('#drop').ondragover = e => { e.preventDefault(); $('#drop').classList.add('over'); };
$('#drop').ondragleave = () => $('#drop').classList.remove('over');
$('#drop').ondrop = e => {
  e.preventDefault();
  $('#drop').classList.remove('over');
  if (!$('#file').disabled) choose(e.dataTransfer.files);
};
$('#upload').onclick = () => add(false);
$('#expand').onclick = () => enlarge(frame.id);
$('#still').onclick = () => enlarge(frame.id);
$('#play').onclick = play;
$('#next').onclick = () => select(active + 1);
$('#prev').onclick = () => select(active - 1);
$('#more').onclick = () => search({ append: true });
$('#locale').onclick = () => { toggleLanguage(); localize(); refresh(); };
query.oninput = () => {
  clearTimeout(filterTimer);
  filterTimer = setTimeout(() => search(), 180);
};
scope.onchange = () => search();
document.onkeydown = e => {
  if ($('dialog[open]') || e.target.matches('input, select, video') || e.altKey || e.metaKey || e.ctrlKey) return;
  if (e.key === '/' && videos.length) { e.preventDefault(); query.focus(); }
  if (e.key === 'ArrowLeft') select(active - 1);
  if (e.key === 'ArrowRight') select(active + 1);
};
localize();
refresh();
