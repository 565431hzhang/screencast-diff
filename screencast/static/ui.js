const messages = {
  library: ['录屏库', 'Library'], import: ['导入录屏', 'Import'],
  headline: ['在录屏里，\n找到那一行。', 'Find that line in your screencasts.'],
  intro: ['搜索画面里的代码和讲解内容。回到对应时刻，对照前后两帧，复制需要的内容。', 'Search code on screen and spoken explanations. Jump to a moment, compare edits and copy a line.'],
  local: ['在本机处理，支持中英文识别', 'Processed locally in Chinese and English'],
  demo: ['试用示例', 'Try the demo'], choose: ['选择文件，或拖到这里', 'Choose files or drop them here'],
  interval: ['采样间隔', 'Sample interval'], sec: [' 秒', ' s'], start: ['开始识别', 'Start indexing'],
  clips: ['个文件', 'files'], all: ['全部录屏', 'All recordings'], frames: ['时间线', 'Timeline'],
  results: ['搜索结果', 'Results'], more: ['显示更多', 'Load more'], search: ['搜索画面和字幕', 'Search text and subtitles'],
  sources: ['搜索来源', 'Search in'], both: ['全部', 'All'], screen: ['画面', 'Screen'], subtitles: ['字幕', 'Subtitles'],
  changes: ['变更', 'Edits'], searchChanges: ['搜索变更前后的文字', 'Search changed lines'],
  edits: ['变更记录', 'Edit history'], direction: ['匹配变更行', 'Match changed lines'],
  anyEdit: ['全部变更', 'All edits'], added: ['＋ 新增', '+ Added'], removed: ['− 移除', '− Removed'],
  editBefore: ['变更前', 'Before'], editAfter: ['变更后', 'After'], replay: ['回放变更', 'Replay edit'],
  noEdits: ['没有匹配的变更', 'No matching edits'], editHint: ['变更只匹配相邻画面中新增或移除的行。可切换到画面搜索。', 'Edits match lines added or removed between frames. Try searching the screen text.'],
  seeScreen: ['搜索画面', 'Search screen'],
  exportNotes: ['导出笔记', 'Export notes'], notes: ['变更笔记', 'Edit notes'],
  allMatches: ['全部匹配的变更', 'All matching edits'], thisEdit: ['仅当前变更', 'Selected edit only'],
  withSubtitles: ['包含字幕', 'Include subtitles'], downloadNotes: ['下载 Markdown', 'Download Markdown'],
  optionalTrack: ['添加字幕（可选）', 'Add subtitles (optional)'], chooseTrack: ['选择字幕文件', 'Choose a subtitle file'],
  addTrack: ['添加字幕', 'Add subtitles'], replaceTrack: ['替换字幕', 'Replace subtitles'], removeTrack: ['移除字幕', 'Remove subtitles'],
  trackCount: ['条字幕', 'cues'], copyCue: ['复制字幕', 'Copy subtitle'], trackSaved: ['字幕已导入', 'Subtitles imported'],
  trackRemoved: ['已移除字幕', 'Subtitles removed'], clearTrack: ['取消选择字幕', 'Clear subtitle selection'],
  confirmTrack: ['移除这条录屏的全部字幕？视频和画面索引会保留。', 'Remove all subtitles from this recording? The video and screen index will be kept.'],
  replaceInfo: ['选择新文件并确认替换后，原字幕将被移除。', 'Replacing the track removes the previous subtitles from the library.'],
  badSubtitles: ['请检查字幕时间和文本，使用 UTF-8 编码的 SRT 或 WebVTT 文件。', 'Check the cue times and text. Use a UTF-8 SRT or WebVTT file.'],
  largeSubtitles: ['字幕文件最大 2 MB', 'Subtitle files can be up to 2 MB'], subtitleTime: ['有字幕起点超出视频时长，请检查时间轴。', 'A subtitle starts past the end of the recording. Check its timing.'],
  trackExists: ['录屏已有字幕，可在录屏库中替换。', 'This recording has subtitles. Replace them in Library.'],
  noSubtitles: ['这条时间线还没有字幕', 'No subtitles on this timeline'], attachHint: ['可在本机转写录屏语音，或导入 SRT、WebVTT 字幕。', 'Transcribe the audio locally or import SRT or WebVTT subtitles.'],
  speechImport: ['为没有字幕的录屏转写语音', 'Transcribe recordings without subtitles'],
  speechWait: ['字幕生成后即可搜索，也可先查看画面。', 'Search the subtitles when ready or browse the screen text now.'],
  transcribe: ['转写语音', 'Transcribe audio'], generated: ['语音转写', 'Transcript'],
  speechLanguage: ['讲解语言', 'Spoken language'], auto: ['自动检测', 'Auto-detect'],
  modelLocal: ['使用本机 Whisper 模型，音视频留在本机。', 'Whisper runs locally. Audio and video stay on this device.'],
  modelDownload: ['首次转写会下载 Whisper 模型（约 190 MB），音视频留在本机。', 'First use downloads Whisper (190 MB). Audio and video stay on this device.'],
  downloadSpeech: ['下载并转写', 'Download and transcribe'], stopSpeech: ['取消转写', 'Cancel transcription'],
  speechQueued: ['等待转写', 'Transcription queued'], downloading: ['正在下载语音模型', 'Downloading speech model'],
  transcribing: ['正在转写语音', 'Transcribing audio'], speechReady: ['字幕已生成', 'Transcript ready'],
  noAudio: ['这段录屏没有音轨，可直接导入字幕。', 'No audio track. Import a subtitle file instead.'],
  noSpeech: ['未检测到语音，请检查录屏声音或导入字幕。', 'No speech detected. Check the audio or import subtitles.'],
  modelMissing: ['未找到语音模型，请下载后重试。', 'Download the speech model to try again.'],
  modelInvalid: ['语音模型校验失败，请重新下载。', 'Speech model verification failed. Download it again.'],
  downloadFailed: ['模型下载失败，请检查网络后重试。', 'Model download failed. Check your connection and try again.'],
  speechFailed: ['转写失败，请检查音轨后重试。', 'Transcription failed. Check the audio track and try again.'],
  importInstead: ['或导入字幕文件', 'Or import a subtitle file'], exportTrack: ['下载字幕', 'Download VTT'],
  batchHint: ['批量导入时，每个视频可配一个同名字幕文件。', 'For a batch, use one matching subtitle file per video.'],
  needVideo: ['请选择对应的视频。已有录屏可在录屏库中添加字幕。', 'Choose a video, or add subtitles to an existing recording in Library.'],
  noStill: ['此处暂无截图，可直接播放原视频', 'No indexed frame here yet. Play the original video.'],
  searchScreen: ['搜索画面文字', 'Search screen text'], searchTrack: ['搜索字幕', 'Search subtitles'],
  play: ['从此处播放', 'Play here'], still: ['返回画面', 'Back to frame'], zoom: ['放大画面', 'Enlarge frame'],
  text: ['画面文字', 'Text'], diff: ['前后变化', 'Changes'], copy: ['全部复制', 'Copy all'],
  line: ['复制这一行', 'Copy this line'], copied: ['已复制', 'Copied'], copyFailed: ['请手动复制选中的文字', 'Copy the selected text manually'],
  first: ['这是第一帧，选择下一个时间点查看变化。', 'First frame. Select a later moment to compare changes.'],
  before: ['查看上一帧', 'Previous frame'], unchanged: ['这两帧的文字相同', 'No changes between these frames'],
  blank: ['未识别到文字', 'No text detected'], empty: ['没有匹配的结果', 'No matching results'],
  try: ['换一个短一点的关键词，或切换到全部录屏。', 'Try fewer characters or search all recordings.'], clear: ['清空搜索', 'Clear search'],
  prev: ['上一条', 'Previous result'], next: ['下一条', 'Next result'], close: ['关闭', 'Close'], cancel: ['取消', 'Cancel'],
  uploading: ['正在上传', 'Uploading'], creating: ['正在生成示例', 'Preparing demo'], queued: ['等待识别', 'Queued'],
  indexing: ['正在识别画面文字', 'Indexing screen text'], ready: ['已完成', 'Ready'], failed: ['识别失败', 'Indexing failed'],
  retry: ['重新识别', 'Reindex'], wait: ['识别到的画面会陆续出现在这里。', 'Frames will appear as they are processed.'],
  remove: ['移除录屏', 'Remove recording'], removeInfo: ['将删除库中的视频副本、字幕、截图和文字索引。原始文件会保留。', 'Deletes the video copy, subtitles, frames and index from the library. Your original files stay in place.'],
  duplicate: ['录屏已在库中', 'Already in the library'], badVideo: ['无法解码，请检查视频或转为 H.264 MP4 后重试', 'Cannot decode. Check the file or try an H.264 MP4.'],
  unsupported: ['浏览器无法播放这个编码，仍可查看截图和识别文字', 'Playback unavailable for this codec. Frames and text are still accessible.'],
  busy: ['录屏正在使用，请稍后重试', 'Recording in use. Try again shortly.'],
  error: ['无法完成操作，请检查本地服务', 'Request failed. Check the local server.'],
  tooLarge: ['每个文件最大 2 GB', 'Each file can be up to 2 GB'], format: ['请选择 MP4、MOV、WebM 或 MKV 视频', 'Choose an MP4, MOV, WebM or MKV file'],
  loading: ['正在读取', 'Loading'], selected: ['已选画面', 'Selected frame'], range: ['上一帧与当前帧', 'Previous and current frame'],
};
export let language = localStorage.getItem('locale') || (navigator.language.startsWith('zh') ? 'zh' : 'en');
export const t = key => messages[key]?.[language === 'zh' ? 0 : 1] ?? key;
export function toggleLanguage() {
  language = language === 'en' ? 'zh' : 'en';
  localStorage.setItem('locale', language);
}
const paths = {
  plus: 'M12 5v14M5 12h14', upload: 'M12 16V3m-5 5 5-5 5 5M4 14v5a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-5',
  download: 'M12 3v12m-5-5 5 5 5-5M4 15v4a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-4',
  play: 'M6 4 20 12 6 20Z', still: 'M3 4h18v16H3ZM3 17l6-6 5 5 3-3 4 4',
  local: 'M4 3h16a1 1 0 0 1 1 1v12H3V4a1 1 0 0 1 1-1ZM8 21h8m-4-5v5m-4-12 3 3 5-5',
  library: 'M4 4v16M9 4v16M14 6l5 14', search: 'M18 10a8 8 0 1 1-16 0 8 8 0 1 1 16 0Zm-2 6 6 6',
  copy: 'M8 8h13v13H8ZM3 15V3h12', text: 'M4 5h16M4 10h16M4 15h16M4 20h10',
  voice: 'M3 10v4m4-8v12m5-15v18m5-15v12m4-8v4',
  subtitles: 'M3 5h18v14H3ZM6 11h2m3 0h7M6 15h7m3 0h2',
  left: 'm15 6-6 6 6 6', right: 'm9 6 6 6-6 6', close: 'm6 6 12 12M6 18 18 6',
  film: 'M2 4h20v16H2ZM6 4v16M18 4v16M2 9h4M2 15h4M18 9h4M18 15h4',
  expand: 'M9 4H4v5m11-5h5v5M4 15v5h5m6 0h5v-5', diff: 'M5 3v8m-4-4h8m6 10h8M19 3 5 21',
  trash: 'M3 6h18M6 6l1 15h10l1-15M9 6V3h6v3m-5 4v7m4-7v7', retry: 'M21 12a9 9 0 1 1-3-7l2 2M20 2v6h-6',
};
export const $ = selector => document.querySelector(selector);
export function icon(key) {
  const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
  svg.setAttribute('viewBox', '0 0 24 24');
  svg.setAttribute('aria-hidden', 'true');
  const path = document.createElementNS(svg.namespaceURI, 'path');
  path.setAttribute('d', paths[key]);
  svg.append(path);
  return svg;
}
export function caption(node, key, image) {
  node.textContent = key ? t(key) : '';
  if (image) node.prepend(icon(image));
}
export function title(node, key) {
  node.title = t(key);
  node.setAttribute('aria-label', t(key));
}
export function el(tag, className, content = '') {
  const node = document.createElement(tag);
  node.className = className;
  node.textContent = content;
  return node;
}
export function clock(ms) {
  const pad = value => String(Math.floor(value)).padStart(2, '0');
  return (ms >= 3600000 ? `${pad(ms / 3600000)}:` : '') +
    `${pad(ms / 60000 % 60)}:${pad(ms / 1000 % 60)}` + (ms % 1000 ? `.${String(ms % 1000).padStart(3, '0')}` : '');
}
