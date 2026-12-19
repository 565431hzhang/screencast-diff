import { $, t, language, toggleLanguage, caption, title, el, icon, clock } from './ui.js';
import { selectView } from './selection.js';

const player = $('#player');
const query = $('#query');
const scope = $('#scope');
const importer = $('#import-modal');
const library = $('#library-modal');
let videos = [], hits = [], files = [], sidecars = [], source = 'all';
let view, active = -1, mode = 'text', more = false, direction = 'any';
let searchId = 0, selectionId = 0, refreshId = 0, filterTimer, pollTimer, toastTimer;
const byId = id => videos.find(v => v.id === id);
const busy = v => ['queued', 'indexing'].includes(v.state);
const speaking = v => ['queued', 'downloading', 'transcribing'].includes(v.speech_state);
const trackModal = $('#track-modal');
let modelReady = false;

function toast(message) {
  const node = $('#toast');
  const parent = $('#track-modal').open ? $('#track-modal') : $('dialog[open]') || document.body;
  parent.append(node);
  node.textContent = message;
  node.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => node.hidden = true, 3800);
}
async function api(path, method = 'GET', body) {
  const response = await fetch(`/api/${path}`, { method, body, headers: { 'X-Screencast-Diff': '1' } });
  if (!response.ok) {
    const { error } = await response.json().catch(() => ({}));
    const key = { 409: 'busy', 413: 'tooLarge', 415: 'format', 422: 'badVideo' }[response.status];
    throw new Error(['badSubtitles', 'largeSubtitles', 'subtitleTime', 'trackExists'].includes(error) ? error : key || 'error');
  }
  if (response.status !== 204) return response.json();
}
function fail(error) {
  const known = ['busy', 'tooLarge', 'format', 'badVideo', 'badSubtitles', 'largeSubtitles', 'subtitleTime', 'trackExists', 'batchHint'];
  toast(t(known.includes(error.message) ? error.message : 'error'));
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
  title($('#clear-sidecar'), 'clearTrack');
  title($('#copy-cue'), 'copyCue');
  $('#sources').setAttribute('aria-label', t('sources'));
  $('#directions').setAttribute('aria-label', t('direction'));
  $('#edit-sides').setAttribute('aria-label', t('range'));
  setSource(source);
  intervals($('#interval'), $('#interval').value || 1000);
  $('#image').alt = t('selected');
}
function setDirection(value) {
  direction = value;
  for (const btn of document.querySelectorAll('#directions button')) {
    btn.setAttribute('aria-pressed', String(btn.dataset.direction === direction));
  }
}
function setSource(value) {
  if (source !== value) {
    if (value === 'changes') mode = 'diff';
    else if (source === 'changes') mode = 'text';
    setDirection('any');
  }
  source = value;
  $('#directions').hidden = source !== 'changes';
  for (const btn of document.querySelectorAll('#sources button')) {
    btn.setAttribute('aria-pressed', String(btn.dataset.source === source));
  }
  const key = { all: 'search', screen: 'searchScreen', subtitles: 'searchTrack', changes: 'searchChanges' }[source];
  title(query, key);
  query.placeholder = t(key);
}
function selectScope(id = scope.value) {
  scope.replaceChildren(new Option(t('all'), ''), ...videos.map(v => new Option(v.name, v.id)));
  scope.value = byId(Number(id)) ? id : '';
}
function status(v) {
  if (v.state === 'indexing' && v.duration_ms) return `${t(v.state)} ${Math.min(99, Math.floor(100 * v.progress_ms / v.duration_ms))}%`;
  return t(v.state);
}
function speechStatus(v) {
  if (v.speech_state === 'failed') return t(v.speech_error || 'speechFailed');
  if (v.speech_state === 'queued') return t('speechQueued');
  return `${t(v.speech_state)} ${v.speech_percent}%`;
}
function drawJobs() {
  const audio = videos.find(speaking);
  const job = audio || videos.find(v => v.state === 'indexing') || videos.find(busy) || videos.find(v => v.state === 'failed');
  $('#jobs').hidden = !job;
  if (job) {
    $('#jobs').textContent = `${audio ? speechStatus(job) : status(job)}   ${job.name}`;
    $('#jobs').classList.toggle('failed', !audio && job.state === 'failed');
  }
}
function recordStatus(v) {
  const base = `${status(v)} · ${clock(v.duration_ms)} · ${(v.size / 1048576).toFixed(2)} MB`;
  if (v.subtitles) return `${base} · ${v.subtitles} ${t('trackCount')}${v.speech_state === 'ready' ? ' · ' + t('generated') : ''}`;
  return v.speech_state ? `${base} · ${speechStatus(v)}` : base;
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
    const line = el('small', 'state', recordStatus(v));
    line.dataset.video = v.id;
    info.append(open, line);
    const track = el('button', 'icon-button track-button');
    title(track, v.subtitles || speaking(v) ? 'subtitles' : 'addTrack');
    track.append(icon('subtitles'));
    track.classList.toggle('attached', !!v.subtitles);
    track.onclick = () => manageTrack(v);
    item.append(info, track);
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
        if (view?.hit.video_id === v.id) stopPlayback();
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
function updateTrackPanel(video) {
  const active = speaking(video);
  const generated = video.speech_state === 'ready';
  const needModel = !modelReady || video.speech_error === 'modelInvalid';
  const exportTrack = $('#export-track');
  exportTrack.hidden = !video.subtitles;
  exportTrack.href = `/api/videos/${video.id}/subtitles.vtt`;
  exportTrack.download = video.name.replace(/\.[^.]+$/, '') + '.vtt';
  $('#track-info').textContent = video.subtitles ?
    `${generated ? t('generated') + ' · ' : ''}${video.subtitles} ${t('trackCount')} · ${t('replaceInfo')}` : '';
  $('#remove-track').hidden = !video.subtitles;
  caption($('#save-track'), video.subtitles ? 'replaceTrack' : 'addTrack');
  $('#speech-panel').hidden = $('#manual-label').hidden = !!video.subtitles;
  $('#model-info').hidden = active;
  $('#model-info').textContent = t(needModel ? 'modelDownload' : 'modelLocal');
  const message = $('#speech-message');
  message.textContent = active || video.speech_error ? speechStatus(video) : '';
  message.classList.toggle('failed', !!video.speech_error);
  $('#speech-progress').hidden = !active;
  if (video.speech_percent) $('#speech-progress').value = video.speech_percent;
  else $('#speech-progress').removeAttribute('value');
  $('#speech-language').disabled = active;
  const action = $('#transcribe');
  action.className = active ? 'quiet' : 'primary';
  caption(action, active ? 'stopSpeech' : needModel ? 'downloadSpeech' : 'transcribe');
  action.onclick = async () => {
    action.disabled = true;
    try {
      const url = `videos/${video.id}/transcription`;
      if (active) await api(`${url}/${video.speech_id}`, 'DELETE');
      else {
        const form = new FormData();
        form.append('language', $('#speech-language').value);
        if (needModel) form.append('download', '1');
        await api(url, 'POST', form);
        query.value = '';
        setSource('subtitles');
      }
      await refresh(video.id);
    } catch (error) { fail(error); }
    finally { action.disabled = false; }
  };
}
function manageTrack(video) {
  const dialog = trackModal;
  dialog.dataset.video = video.id;
  title($('#speech-language'), 'speechLanguage');
  $('#speech-language').value = video.speech_language || 'auto';
  updateTrackPanel(video);
  const file = $('#track-file');
  const save = $('#save-track');
  const remove = $('#remove-track');
  file.value = '';
  $('#track-name').textContent = video.name;
  $('#track-chosen').textContent = t('chooseTrack');
  save.disabled = true;
  file.onchange = () => {
    $('#track-chosen').textContent = file.files[0]?.name || t('chooseTrack');
    save.disabled = !file.files.length;
  };
  async function update(clear) {
    const form = new FormData();
    if (clear) {
      if (!confirm(t('confirmTrack'))) return;
    } else {
      if (!file.files.length) return;
      if (file.files[0].size > 2 * 1024 ** 2) return toast(t('largeSubtitles'));
      form.append('subtitles', file.files[0]);
      if (byId(video.id)?.subtitles) form.append('replace', '1');
    }
    file.disabled = save.disabled = remove.disabled = true;
    try {
      await api(`videos/${video.id}/subtitles`, clear ? 'DELETE' : 'POST', clear ? undefined : form);
      dialog.close();
      library.close();
      query.value = '';
      setSource(clear ? 'all' : 'subtitles');
      await refresh(video.id);
      toast(t(clear ? 'trackRemoved' : 'trackSaved'));
    } catch (error) { fail(error); }
    finally {
      file.disabled = remove.disabled = false;
      save.disabled = !file.files.length;
    }
  }
  remove.onclick = () => update(true);
  save.onclick = () => update(false);
  dialog.showModal();
}
async function refresh(focusVideo, polling = false) {
  clearTimeout(pollTimer);
  const requestId = ++refreshId;
  try {
    const data = await api('videos');
    if (requestId !== refreshId) return;
    const fingerprint = list => list.map(v => [v.id, v.state, v.frames, v.subtitles, v.speech_id, v.speech_state].join(':')).join(',');
    const changed = fingerprint(videos) !== fingerprint(data.videos);
    // A short or silent clip can finish before the first poll sees the new job.
    const finished = data.videos.filter(v => {
      if (!['ready', 'failed'].includes(v.speech_state)) return false;
      const previous = byId(v.id);
      return speaking(previous || {}) || (v.id === focusVideo && v.speech_id !== previous?.speech_id);
    });
    modelReady = data.speech_model;
    videos = data.videos;
    if (trackModal.open) {
      const current = byId(Number(trackModal.dataset.video));
      if (current) updateTrackPanel(current);
      else trackModal.close();
    }
    for (const v of finished) toast(`${v.name} · ${v.speech_error ? speechStatus(v) : t('speechReady')}`);
    $('#start').hidden = !!videos.length;
    $('#studio').hidden = $('#add').hidden = $('#manage').hidden = !videos.length;
    if (changed || !polling) {
      selectScope(focusVideo);
      if (library.open) showLibrary();
    } else if (library.open) {
      for (const row of library.querySelectorAll('[data-video]')) {
        row.textContent = recordStatus(byId(Number(row.dataset.video)));
      }
    }
    drawJobs();
    if (!videos.length) {
      stopPlayback();
      searchId++;
      selectionId++;
      view = null;
      hits = [];
      more = false;
      return;
    }
    if (!polling || changed) await search({ preserve: polling });
    if (videos.some(v => busy(v) || speaking(v)) && requestId === refreshId) {
      pollTimer = setTimeout(() => refresh(undefined, true), 1400);
    }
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
  if (source === 'changes' && !job && !failed) {
    $('#empty-title').textContent = t('noEdits');
    $('#empty-text').textContent = t('editHint');
    $('#fix').hidden = false;
    $('#fix').textContent = t('seeScreen');
    $('#fix').onclick = () => { setSource('screen'); search(); };
    return;
  }
  if (source === 'subtitles' && !current.some(v => v.subtitles)) {
    const audio = current.find(speaking) || current.find(v => v.speech_error);
    $('#empty-title').textContent = audio && speaking(audio) ? t('generated') : t('noSubtitles');
    $('#empty-text').textContent = audio && speaking(audio) ? t('speechWait') : audio ? speechStatus(audio) : t('attachHint');
    $('#fix').hidden = false;
    $('#fix').textContent = current.length > 1 ? t('library') : t(audio ? 'subtitles' : 'addTrack');
    $('#fix').onclick = current.length === 1 ? () => manageTrack(byId(current[0].id)) : showLibrary;
    return;
  }
  $('#empty-title').textContent = job ? t(job.state) : failed ? t('failed') : t(filtered ? 'empty' : 'blank');
  $('#empty-text').textContent = job ? t('wait') : failed ? t('badVideo') : filtered ? t('try') : '';
  $('#fix').hidden = !!job;
  $('#fix').textContent = filtered && !failed ? t('clear') : t('library');
  $('#fix').onclick = filtered && !failed ? () => { query.value = ''; scope.value = ''; search(); } : showLibrary;
}
function openNotes(filters) {
  const dialog = $('#notes-modal');
  const hit = hits[active];
  const current = $('#notes-current');
  const include = $('#notes-subtitles');
  const recording = filters.get('video');
  const side = filters.get('direction');
  const labels = [recording ? byId(Number(recording))?.name : t('all'), t(side === 'any' ? 'anyEdit' : side), filters.get('q')];
  $('#notes-filters').textContent = labels.filter(Boolean).join(' · ');
  $('#notes-name').textContent = byId(hit.video_id)?.name;
  $('#notes-range').textContent = `${clock(hit.previous_ms)} → ${clock(hit.ms)}`;
  $('#notes-all').checked = true;
  include.checked = true;
  function updateLink() {
    const params = new URLSearchParams(filters);
    if (current.checked) {
      // An edit belongs to its newer frame, even while inspecting Before.
      params.set('video', hit.video_id);
      params.set('frame', hit.frame_id);
    }
    params.set('language', language);
    params.set('subtitles', include.checked ? '1' : '0');
    $('#download-notes').href = `/api/notes.md?${params}`;
  }
  dialog.onchange = updateLink;
  $('#download-notes').onclick = () => dialog.close();
  updateLink();
  dialog.showModal();
}
async function search({ append = false, preserve = false, debounce = false } = {}) {
  clearTimeout(filterTimer);
  const seq = ++searchId;
  const exportNotes = $('#export-notes');
  exportNotes.disabled = true;
  more = false;
  $('#more').hidden = true;
  // Invalidate the old query immediately, before waiting for the next keystroke.
  if (debounce) {
    filterTimer = setTimeout(search, 180);
    return;
  }
  const filters = new URLSearchParams({ q: query.value });
  if (scope.value) filters.set('video', scope.value);
  if (source === 'changes') filters.set('direction', direction);
  try {
    const data = await api(`search?${filters}&source=${source}&offset=${append ? hits.length : 0}`);
    if (seq !== searchId) return;
    const previous = hits[active];
    hits = append ? hits.concat(data.items) : data.items;
    more = data.more;
    const idx = (append || preserve) && previous ? hits.findIndex(r => r.source === previous.source && r.id === previous.id) : -1;
    active = Math.max(0, idx);
    drawResults();
    exportNotes.hidden = source !== 'changes' || !hits.length;
    exportNotes.disabled = false;
    exportNotes.onclick = () => openNotes(filters);
    $('#placeholder').hidden = !!hits.length;
    if (!hits.length) {
      selectionId++;
      stopPlayback();
      view = null;
      $('#edit-bar').hidden = true;
      $('#detail').hidden = true;
      showEmpty();
    } else if (idx < 0 || !view) await select(active);
    else if (view.frame.id !== hits[active].frame_id) await select(active, false, true);
    else drawRail();
  } catch (error) { if (seq === searchId) fail(error); }
}
function highlight(node, text) {
  const fold = value => value.normalize('NFKC').toLowerCase().replace(/\s/g, '');
  const needle = fold(query.value);
  if (!needle) return;
  const at = fold(text).indexOf(needle);
  if (at < 0) return;
  // Map the folded match back to the original spelling, spaces and line breaks.
  let start = 0, end = 0, length = 0;
  for (const char of text) {
    end += char.length;
    length += fold(char).length;
    if (length <= at) start = end;
    if (length >= at + needle.length) break;
  }
  node.replaceChildren(text.slice(0, start), el('mark', '', text.slice(start, end)), text.slice(end));
}
function drawResults() {
  $('#count').textContent = hits.length + (more ? '+' : '');
  $('#results-label').textContent = t(source === 'changes' ? 'edits' : query.value.trim() ? 'results' : 'frames');
  const list = $('#results');
  list.replaceChildren();
  hits.forEach((hit, i) => {
    const edit = hit.source === 'changes';
    const row = el('button', edit ? 'result edit' : 'result');
    row.setAttribute('aria-current', String(i === active));
    const info = el('span', 'entry');
    const meta = el('span', 'meta');
    const time = edit ? `${clock(hit.previous_ms)} → ${clock(hit.ms)}` : clock(hit.ms);
    meta.append(el('time', '', time), el('span', 'file', byId(hit.video_id)?.name));
    info.append(meta);
    if (edit) {
      for (const line of hit.preview) {
        const code = el('code', line.type);
        const text = el('span', '', line.text.trimStart());
        if (line.matched) highlight(text, text.textContent);
        code.append(line.type === 'added' ? '+' : '−', text);
        info.append(code);
      }
    } else {
      const thumb = el('span', 'thumbnail');
      if (hit.frame_id) {
        const image = el('img', '');
        image.alt = '';
        image.loading = 'lazy';
        image.src = `/api/frames/${hit.frame_id}/image`;
        thumb.append(image);
      } else thumb.append(icon('subtitles'));
      if (hit.source === 'subtitles') thumb.append(el('span', 'cue-badge', t('subtitles')));
      const snippet = el('code', hit.source === 'subtitles' ? 'spoken' : '', hit.snippet || t('blank'));
      highlight(snippet, hit.snippet);
      info.append(snippet);
      row.append(thumb);
    }
    row.append(info);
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
    player.replaceChildren();
    player.load();
  }
  player.hidden = true;
  showStill();
  caption($('#play'), 'play', 'play');
}
function showStill() {
  const hasStill = !!view?.screen.id;
  $('#still').hidden = !player.hidden || !hasStill;
  $('#no-still').hidden = !player.hidden || hasStill;
  $('#expand').disabled = !hasStill;
  $('.inspector').hidden = !hasStill;
}
function play(replay = false) {
  if (!player.hidden) {
    stopPlayback();
    if (!replay) return;
  }
  if (!view) return;
  const selected = view.hit;
  const start = (replay ? view.replayMs : view.ms) / 1000;
  function unavailable() {
    if (player.onerror === unavailable && !player.hidden) {
      stopPlayback();
      toast(t('unsupported'));
    }
  }
  player.onerror = unavailable;
  player.onloadedmetadata = () => {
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
  if (byId(selected.video_id)?.subtitles) {
    const track = document.createElement('track');
    track.kind = 'captions';
    track.label = t('subtitles');
    track.src = `/api/videos/${selected.video_id}/subtitles.vtt`;
    track.default = true;
    player.append(track);
    track.track.mode = 'showing';
  }
  player.src = `/api/videos/${selected.video_id}/media`;
  player.hidden = false;
  showStill();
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
  const { frame, ms } = view;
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
  $('#cursor').style.left = percent(ms);
  $('#time').textContent = clock(ms);
  $('#length').textContent = clock(duration);
  $('#position').textContent = `${active + 1} / ${hits.length}${more ? '+' : ''}`;
  $('#prev').disabled = !active;
  $('#next').disabled = active === hits.length - 1 && !more;
}
function showView(next) {
  view = next;
  const { edit, before, frame, screen } = view;
  $('#edit-bar').hidden = !edit;
  if (edit) {
    if (!player.hidden) stopPlayback();
    $('#side-before time').textContent = clock(frame.previous.ms);
    $('#side-after time').textContent = clock(frame.ms);
    $('#side-before').setAttribute('aria-pressed', String(before));
    $('#side-after').setAttribute('aria-pressed', String(!before));
  }
  $('#still').classList.toggle('before', before);
  if (screen.id) $('#image').src = `/api/frames/${screen.id}/image`;
  showStill();
  drawRail();
  inspectFrame();
}
function inspectFrame() {
  if (!view) return;
  const { hit, frame, screen, edit, match } = view;
  const diff = mode === 'diff';
  $('#diff').setAttribute('aria-pressed', String(diff));
  $('#text').setAttribute('aria-pressed', String(!diff));
  const change = $('#compare');
  change.hidden = !diff || !frame.previous || edit;
  change.replaceChildren();
  if (!change.hidden) {
    const before = el('button', 'link', `${t('before')}  ${clock(frame.previous.ms)}`);
    before.onclick = () => enlarge(frame.previous.id);
    change.append(before, el('span', '', ` → ${clock(frame.ms)}`));
  }
  const lines = diff ? frame.diff : screen.lines;
  const container = $('#lines');
  container.replaceChildren();
  const matches = new Set(diff ? hit.matches : [match]);
  const markMatch = () => outline(screen.lines[match]);
  markMatch();
  if (!lines.length) container.append(el('p', 'notice', t(diff ? (frame.previous ? 'unchanged' : 'first') : 'blank')));
  const prefix = line => line.type === 'added' ? '+ ' : line.type === 'removed' ? '- ' : '';
  lines.forEach((line, i) => {
    const row = el('div', `line ${line.type || ''}`);
    const matched = matches.has(i);
    if (matched) row.classList.add('found');
    const text = el('code', '', line.text);
    if (matched) highlight(text, line.text);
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
async function select(i, jump = false, keepPlaying = false) {
  if (i === hits.length && more) await search({ append: true });
  const hit = hits[i];
  if (!hit) return;
  const seq = ++selectionId;
  if (!keepPlaying) stopPlayback();
  try {
    const edit = hit.source === 'changes';
    const data = hit.frame_id ? await api(`frames/${hit.frame_id}${edit ? '?include_previous=1' : ''}`) :
      { id: null, video_id: hit.video_id, lines: [], diff: [] };
    if (seq !== selectionId || hit !== hits[i]) return;
    active = i;
    $('#detail').hidden = false;
    $('#name').textContent = byId(hit.video_id)?.name;
    $('#cue').hidden = hit.source !== 'subtitles';
    if (hit.source === 'subtitles') {
      $('#cue time').textContent = `${clock(hit.ms)} – ${clock(hit.end_ms)}`;
      $('#cue p').textContent = hit.snippet;
      highlight($('#cue p'), hit.snippet);
      $('#copy-cue').onclick = () => copy(hit.snippet);
    }
    document.querySelectorAll('.result').forEach((row, j) => row.setAttribute('aria-current', String(i === j)));
    const target = $('#results').children[active];
    if (target) target.scrollIntoView({ block: 'nearest', inline: 'nearest' });
    showView(selectView(hit, data));
    if (jump && matchMedia('(max-width: 760px)').matches) $('#detail').scrollIntoView({ block: 'start' });
  } catch (error) { if (seq === selectionId) fail(error); }
}
function enlarge(id) {
  $('#zoom img').src = `/api/frames/${id}/image`;
  $('#zoom').showModal();
}
const isTrack = file => /\.(srt|vtt)$/i.test(file.name);
const baseName = file => file.name.replace(/\.[^.]+$/, '').toLowerCase();
function showSelection() {
  $('#chosen').textContent = files.length > 1 ? `${files.length} ${t('clips')}` : files[0]?.name || t('choose');
  const label = sidecars.length > 1 ? `${sidecars.length} ${t('clips')}` : sidecars[0]?.name;
  const pick = $('#pick-sidecar');
  pick.replaceChildren(icon('subtitles'), el('span', '', label || t('optionalTrack')));
  $('#clear-sidecar').hidden = !sidecars.length;
  const hint = $('#batch-hint');
  hint.hidden = files.length === 1 || (!files.length && !sidecars.length);
  hint.textContent = t(files.length ? 'batchHint' : 'needVideo');
  $('#auto-speech').hidden = !!sidecars.length && files.length <= sidecars.length;
  $('#import-model-info').textContent = t(modelReady ? 'modelLocal' : 'modelDownload');
  $('#upload').disabled = !files.length;
  $('#upload-info').textContent = '';
}
function choose(selected) {
  const batch = Array.from(selected);
  const videos = batch.filter(f => !isTrack(f));
  const tracks = batch.filter(isTrack);
  if (videos.length) {
    if (files.length) sidecars = [];
    files = videos;
  }
  if (tracks.length) sidecars = tracks;
  showSelection();
}
function pairTracks() {
  const pairs = new Map();
  for (const track of sidecars) {
    if (!isTrack(track)) throw new Error('badSubtitles');
    if (track.size > 2 * 1024 ** 2) throw new Error('largeSubtitles');
    const matches = files.length === 1 ? files : files.filter(v => baseName(v) === baseName(track));
    if (matches.length !== 1 || pairs.has(matches[0])) throw new Error('batchHint');
    pairs.set(matches[0], track);
  }
  return pairs;
}
function openImporter() {
  files = [];
  sidecars = [];
  $('#file').value = $('#sidecar').value = '';
  $('#transcribe-import').checked = false;
  showSelection();
  importer.showModal();
}
async function add(useDemo) {
  const progress = $('#upload-info');
  const controls = [$('#demo'), $('#first'), ...importer.querySelectorAll('input, button, select')];
  controls.forEach(control => control.disabled = true);
  importer.oncancel = e => e.preventDefault();
  let imported, pairs, completed = 0;
  try {
    if (useDemo) {
      caption($('#demo'), 'creating');
      progress.textContent = t('creating');
      imported = await api('demo', 'POST');
    } else {
      pairs = pairTracks();
      for (const [i, file] of files.entries()) {
        if (file.size > 2 * 1024 ** 3) throw new Error('tooLarge');
        progress.textContent = `${t('uploading')} ${i + 1} / ${files.length}  ${file.name}`;
        const form = new FormData();
        form.append('file', file);
        if (pairs.has(file)) form.append('subtitles', pairs.get(file));
        else if ($('#transcribe-import').checked && !$('#auto-speech').hidden) {
          form.append('transcribe', '1');
          if (!modelReady) form.append('download', '1');
        }
        form.append('interval', $('#interval').value);
        imported = await api('videos', 'POST', form);
        completed++;
      }
    }
    importer.close();
    if (!imported.added && (useDemo || files.length === 1)) {
      toast(t(!useDemo && sidecars.length ? 'trackSaved' : 'duplicate'));
    }
  } catch (error) {
    // Retrying a partial batch must not submit already saved tracks again.
    if (completed) {
      files = files.slice(completed);
      sidecars = files.map(file => pairs.get(file)).filter(Boolean);
      showSelection();
    }
    fail(error);
  } finally {
    importer.oncancel = null;
    controls.forEach(control => control.disabled = false);
    $('#upload').disabled = !files.length;
    caption($('#demo'), 'demo', 'play');
    progress.textContent = '';
    if (imported) {
      setSource('all');
      query.value = useDemo ? (language === 'zh' ? '上传限制' : 'upload limit') : '';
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
for (const btn of document.querySelectorAll('#sources button')) btn.onclick = () => {
  setSource(btn.dataset.source);
  search();
};
for (const btn of document.querySelectorAll('#directions button')) btn.onclick = () => {
  setDirection(btn.dataset.direction);
  search();
};
$('#pick-sidecar').onclick = () => $('#sidecar').click();
$('#sidecar').onchange = e => {
  sidecars = Array.from(e.target.files);
  showSelection();
};
$('#clear-sidecar').onclick = () => {
  $('#sidecar').value = '';
  sidecars = [];
  showSelection();
};
$('#file').onchange = e => choose(e.target.files);
$('#drop').ondragover = e => { e.preventDefault(); $('#drop').classList.add('over'); };
$('#drop').ondragleave = () => $('#drop').classList.remove('over');
$('#drop').ondrop = e => {
  e.preventDefault();
  $('#drop').classList.remove('over');
  if (!$('#file').disabled) choose(e.dataTransfer.files);
};
$('#upload').onclick = () => add(false);
$('#expand').onclick = $('#still').onclick = () => enlarge(view.screen.id);
$('#side-before').onclick = () => showView(selectView(view.hit, view.frame, true));
$('#side-after').onclick = () => showView(selectView(view.hit, view.frame, false));
$('#play').onclick = () => play();
$('#replay').onclick = () => play(true);
$('#next').onclick = () => select(active + 1);
$('#prev').onclick = () => select(active - 1);
$('#more').onclick = () => search({ append: true });
$('#locale').onclick = () => { toggleLanguage(); localize(); refresh(); };
query.oninput = () => search({ debounce: true });
scope.onchange = () => search();
document.onkeydown = e => {
  if ($('dialog[open]') || e.target.matches('input, select, video') || e.altKey || e.metaKey || e.ctrlKey) return;
  if (e.key === '/' && videos.length) { e.preventDefault(); query.focus(); }
  if (e.key === 'ArrowLeft') select(active - 1);
  if (e.key === 'ArrowRight') select(active + 1);
};
localize();
refresh();
