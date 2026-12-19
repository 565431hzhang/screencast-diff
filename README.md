# Screencast Diff

Find **what was on screen**, even when it was never spoken. Search code, configuration values and UI text alongside spoken explanations. RapidOCR reads the screen and an optional Whisper model transcribes the audio on your machine.

用画面文字和讲解内容检索本地录屏。记得命令就查代码，只记得讲解内容就查字幕。没有字幕的录屏也能在本机转写，再跳回对应的操作。

## Run with Docker Compose

```sh
git clone https://github.com/565431hzhang/screencast-diff.git
cd screencast-diff
docker compose up -d --build
```

Open [localhost:7921](http://localhost:7921) and click **Try the demo** to render a 12-second test clip. Search for `client_max_body_size`, select **00:06**, then open **Changes**. You can inspect the step from `10m` to `100m` against the previous frame, copy either line, or play the original from the selection.

**中文上手**：打开 [本地工作台](http://localhost:7921)，点击「试用示例」。搜索 `client_max_body_size`，选择 `00:06`，点击「前后变化」即可对照两次配置。点击「导入录屏」可批量选择自己的视频，识别过程中即可检索已完成的画面。点击「录屏库」可调整采样间隔并重新识别，或移除库中的副本。

对齐清楚的等宽代码会按画面恢复缩进和行内空格，合并同一行的识别片段。已有录屏可在「录屏库」中点击「重新识别」应用改进。

- Import MP4, MOV, MKV or WebM (up to 2 GiB per file via the web UI). Playback is browser-dependent; use H.264 in MP4 for broad support. Extracted stills remain available independently of playback.
- Press `/` to focus search; use the left and right arrow keys outside the input to step through results. Hover over a recognized line to see its position in the frame.
- For monospaced code, the indexer uses visible character positions to join split lines and restore spaces, including relative indentation. It checks strokes for small symbols such as braces and `||`. In **Library**, reindex older recordings to apply these changes.
- Samples are 1 second apart by default. Pick 0.5 seconds for quick edits or 2–5 seconds to reduce CPU work. Repeated adjacent screen text is collapsed. **Changes** compares OCR lines with the preceding indexed frame in the same video, not a source-code revision history.
- The Compose service listens on loopback and stores video copies, subtitles, OCR text and stills in a named volume. `docker compose down` preserves that volume. Keep the service private: it is a single-user app without login. For a remote host, use a private tunnel or authenticated reverse proxy. Import only trusted recordings.

## Find when a line changed

Choose **Edits** and search for `client_max_body_size` in the demo. The line appears in four indexed frames, but only **00:03** and **00:06** change it. Search for `10m` instead: **+ Added** finds when it appeared and **− Removed** finds when it disappeared. An empty query lists all transitions with changed text. **All** still combines screen text and subtitles without duplicating the edits.

- Each result compares two consecutive indexed screens in the same recording. Select **Before** or **After** to inspect the original screenshot, copy its text or play from that timestamp. **Replay edit** starts up to two seconds before the newer frame. Use the arrow keys to step through the results.
- A transition appears once even if several lines match. The first screen is the baseline. Scrolling, switching windows and OCR errors can also change the visible text. Older libraries build this index once from saved OCR text, without reading the videos again.

**变更检索**：在示例录屏中切换到「变更」，搜索 `10m`。「新增」定位到 `00:03`，「移除」定位到 `00:06`。可在「变更前 / 变更后」切换原图和文字，或点击「回放变更」从变化前两秒开始播放。清空关键词可浏览所有画面文字变化。滚动、切换窗口或识别误差也会形成变更记录。

## Save edit notes as Markdown

In **Edits**, search for `10m`, select **− Removed**, then choose **Export notes** → **Download Markdown**. The demo shows the edit at **00:03 → 00:06** and the explanation that starts at **00:06.500**.

```diff
-     client_max_body_size 10m;
+     client_max_body_size 100m;
```

- **All matching edits** includes every page for the current search, recording and direction. **Selected edit only** saves one transition, even when you are viewing **Before**. Both keep the full matching blocks with their original indentation and both sides of a replacement. Unchanged lines separate unrelated blocks.
- **Include subtitles** uses the most recently started cue still active at the new frame. If none is active, it takes the first cue starting within two seconds, before the next indexed frame. Clear the checkbox for code only. The document uses the interface language for headings and keeps the original text of the recording.

**变更笔记**：在「变更」搜索 `10m`，选「移除」后点击「导出笔记」。默认导出当前筛选下所有页面的匹配结果，也可选「仅当前变更」。笔记按录屏和时间排列，保留匹配代码块的前后内容与缩进。默认附上变更时的字幕，若当时没有字幕，会在下一张索引画面之前向后找最多两秒。取消「包含字幕」即可只保存代码和时间点。

## Search subtitles alongside code

Try the demo and search for `upload limit`. The subtitle starts at **00:06.500**. **Play here** seeks to that exact time, while **Changes** compares the code at **00:06** to the preceding indexed image at **00:03**. Use **All**, **Screen** or **Subtitles** to filter results. Multiple cues can share a still and remain separate search results.

- Choose a video and an optional UTF-8 `.srt` or `.vtt` file (one track per recording, up to 2 MiB). For a batch, select matching base names, e.g. `lesson.mp4` and `lesson.srt`.
- Use the subtitles button in **Library** to add, replace or remove the track without rerunning OCR. Reindexing the screen preserves subtitles. Imported text is stored locally; native video captions are available during playback.

**字幕检索**：试用示例后搜索「上传限制」，点「从此处播放」会从 `00:06.500` 开始。可按「全部 / 画面 / 字幕」筛选。导入时可选一个 UTF-8 编码的 SRT 或 WebVTT 文件（最大 2 MiB）；批量导入按同名文件配对。已导入的录屏可在「录屏库」点击字幕图标添加、替换或移除字幕。重新识别画面会保留字幕。

## Transcribe a recording on your machine

In **Import**, enable **Transcribe recordings without subtitles**. For an existing video, open **Library**, click the subtitles icon and choose **Transcribe audio**. Auto-detection is the default. You can also select Chinese or English there. Use **Download VTT** to save a copy of the finished track.

- The first request downloads the [multilingual Whisper small Q5_1 model](https://huggingface.co/ggerganov/whisper.cpp/blob/5359861c739e955e79d9a303bcbc70fb988958b1/ggml-small-q5_1.bin) (190 MB, MIT) and verifies its SHA-256. Subsequent transcriptions run offline on CPU via [pywhispercpp](https://github.com/absadiki/pywhispercpp). The video and audio stay on your machine.
- The first audio track is decoded in short windows. Search the finished transcript under **Subtitles**. Timestamps are estimates relative to the video, including any delay before audio begins. The built-in demo uses a supplied track and has no audio.
- OCR and transcription run in separate queues. You can cancel transcription from the subtitles dialog. Importing a file takes priority over a pending transcription. Existing subtitles are kept. To generate a new version, download the current track first, then remove it from the library.
- For offline setup, place the verified file at `data/models/ggml-small-q5_1.bin` before starting, or run `python -m screencast speech-model` while connected. Compose stores the model in the recordings volume under `/app/data/models/`.

**本地语音转写**。导入时勾选「为没有字幕的录屏转写语音」，或在「录屏库」点击字幕图标，选择「转写语音」。首次使用下载约 190 MB 的多语言模型，之后可离线使用。默认自动检测讲解语言，也可在录屏库指定中文或英文。转写完成后可搜索讲解、跳转播放或下载 VTT 字幕。手动导入的字幕优先保留。

## Run with Python or use the CLI

Use Python **3.12** in a virtual environment. No external FFmpeg executable or hosted model key is required.

```sh
python -m pip install -r requirements.txt
python run.py
```

For command-line use, stop the web process first. Only run one indexer per data directory.

```sh
python -m screencast demo
python -m screencast search client_max_body_size
python -m screencast search --source changes
python -m screencast search 10m --source changes --direction removed
python -m screencast notes client_max_body_size -o limits.md
python -m screencast notes 10m --video 1 --direction removed --language zh --no-subtitles
python -m screencast search "upload limit" --source subtitles
python -m screencast index recording.mp4 --interval-ms 1000 --subtitles recording.srt
```

To attach a track to an existing video, use the `id` printed by `index`, for example `python -m screencast subtitles 1 lesson.vtt`. Add `--replace` to replace the current track. Search accepts `--source all`, `screen`, `subtitles` or `changes`. For `changes`, `--direction added` or `--direction removed` limits output to matching lines on that side. The default shows both sides of a one-line replacement.

`notes` writes UTF-8 Markdown to stdout. `-o` creates a new file and leaves existing files untouched. No matches produces an error and no file. Omit the query for all edits, use `--video` for a single recording, or pass the `frame_id` of an edit search result to `--frame`. `--language zh` changes the headings; `--no-subtitles` leaves out the captions.

To transcribe an indexed recording without subtitles, use the same video ID:

```sh
python -m screencast transcribe 1 --download-model
python -m screencast search "upload limit" --source subtitles
```

Omit `--download-model` to require an existing local model. Use `--language zh` or `--language en` to specify the language instead of detecting it.

The demo renders and indexes a short Nginx recording. Use `python -m screencast --data /path/to/library search nginx` for a different library. `index` copies the file under `data/` and stores changed frames and recognized text in SQLite. Reimporting the same content in the CLI rebuilds its index. Supported containers: MP4, MOV, WebM and MKV.

Search uses literal substrings within OCR lines or individual subtitle cues, ignoring case, whitespace and full-width character differences. It preserves `_`, `%` and other punctuation. A screen hit is a changed sampled frame, not necessarily the first instant a string appeared. Short-lived edits between samples can be missed. Always compare copied symbols to the source before using a command.

## Tests

```sh
python -m unittest discover -s tests -v
node --test tests/selection.test.mjs
```

The selection tests use Node.js 22.12+ or 24. CI also runs `tests/browser.mjs` against a fresh Compose library in Chrome. It generates the demo, checks the downloaded Markdown for filtered and selected edits, switches screenshots and measures when playback starts for both sides, replay and subtitles.

Licensed under [Apache-2.0](LICENSE). Third-party libraries and OCR models retain their own licenses.
