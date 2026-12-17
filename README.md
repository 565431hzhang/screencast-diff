# Screencast Diff

Find **what was on screen**, even when it was never spoken. Search code, configuration values and UI text alongside timed subtitles in local recordings. Recognition runs on your machine using the Chinese/English models packaged with RapidOCR.

用画面文字和讲解字幕检索本地录屏。记得命令就查代码，只记得讲解内容就查字幕，再跳回对应的操作。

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

## Search subtitles alongside code

Try the demo and search for `upload limit`. The subtitle starts at **00:06.500**. **Play here** seeks to that exact time, while **Changes** compares the code at **00:06** to the preceding indexed image at **00:03**. Use **All**, **Screen** or **Subtitles** to filter results. Multiple cues can share a still and remain separate search results.

- Choose a video and an optional UTF-8 `.srt` or `.vtt` file (one track per recording, up to 2 MiB). For a batch, select matching base names, e.g. `lesson.mp4` and `lesson.srt`.
- Use the subtitles button in **Library** to add, replace or remove the track without rerunning OCR. Reindexing the screen preserves subtitles. Imported text is stored locally; native video captions are available during playback.

**字幕检索**：试用示例后搜索「上传限制」，点「从此处播放」会从 `00:06.500` 开始。可按「全部 / 画面 / 字幕」筛选。导入时可选一个 UTF-8 编码的 SRT 或 WebVTT 文件（最大 2 MiB）；批量导入按同名文件配对。已导入的录屏可在「录屏库」点击字幕图标添加、替换或移除字幕。重新识别画面会保留字幕。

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
python -m screencast search "upload limit" --source subtitles
python -m screencast index recording.mp4 --interval-ms 1000 --subtitles recording.srt
```

To attach a track to an existing video, use the `id` printed by `index`, for example `python -m screencast subtitles 1 lesson.vtt`. Add `--replace` to replace the current track. Search accepts `--source all`, `--source screen` and `--source subtitles`.

The demo renders and indexes a short Nginx recording. Use `python -m screencast --data /path/to/library search nginx` for a different library. `index` copies the file under `data/` and stores changed frames and recognized text in SQLite. Reimporting the same content in the CLI rebuilds its index. Supported containers: MP4, MOV, WebM and MKV.

Search uses literal substrings within OCR lines or individual subtitle cues, ignoring case, whitespace and full-width character differences. It preserves `_`, `%` and other punctuation. A screen hit is a changed sampled frame, not necessarily the first instant a string appeared. Short-lived edits between samples can be missed. Always compare copied symbols to the source before using a command.

## Tests

```sh
python -m unittest discover -s tests -v
```

Licensed under [Apache-2.0](LICENSE). Third-party libraries and OCR models retain their own licenses.
