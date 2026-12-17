# Screencast Diff

Find **what was on screen**, even when it was never spoken. Search code, configuration values and UI text in local recordings with timestamps. Recognition runs on your machine using the Chinese/English models packaged with RapidOCR.

用画面文字检索本地录屏。即使讲师没有念出某条指令，也能用配置名、界面文字和参数值找到对应的画面。

## Command line

Use Python **3.12** in a virtual environment. No external FFmpeg executable or hosted model key is required.

```sh
python -m pip install -r requirements.txt
python -m screencast demo
python -m screencast search client_max_body_size
python -m screencast index recording.mp4 --interval-ms 1000
```

The demo renders and indexes a short Nginx recording. Use `python -m screencast --data /path/to/library search nginx` for a different library. `index` copies the file under `data/` and stores changed frames and recognized text in SQLite. Reimporting the same content in the CLI rebuilds its index. Supported containers: MP4, MOV, WebM and MKV.

Search uses literal substrings within OCR lines, ignoring case, whitespace and full-width character differences. It preserves `_`, `%` and other punctuation. An occurrence is a changed sampled frame, not necessarily the first instant a string appeared. Short-lived edits between samples can be missed. Always compare copied symbols to the source before using a command.

## Tests

```sh
python -m unittest discover -s tests -v
```

Licensed under [Apache-2.0](LICENSE). Third-party libraries and OCR models retain their own licenses.
