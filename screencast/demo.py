"""Render a small, deterministic recording for trying the search without an upload."""

from pathlib import Path

import av
from PIL import Image, ImageDraw, ImageFont


SCENES = [('1m', '30s'), ('10m', '30s'), ('100m', '30s'), ('100m', '90s')]

DEMO_SUBTITLES = '''WEBVTT

00:00.250 --> 00:02.900
打开 Nginx 配置文件。
Open the Nginx configuration.

00:03.250 --> 00:05.750
先把请求体上限提高到 10m。
Raise the request body limit to 10m.

00:06.500 --> 00:08.950
上传限制改为 100m，允许更大的文件。
Set the upload limit to 100m for larger files.

00:09.250 --> 00:12.000
把读取超时延长到 90 秒。
Extend the read timeout to 90 seconds.
'''.encode('utf-8')


def font(size):
    for name in ('DejaVuSansMono.ttf', 'consola.ttf', 'Menlo.ttc'):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            pass
    return ImageFont.load_default(size)


def screen(limit, timeout):
    image = Image.new('RGB', (1120, 630), '#172039')
    draw = ImageDraw.Draw(image)
    title, code = font(22), font(33)
    draw.rectangle((0, 0, 1120, 72), fill='#23304b')
    for i, color in enumerate(('#ff886e', '#ffc66b', '#6cdbb4')):
        draw.ellipse((29 + i * 29, 29, 43 + i * 29, 43), fill=color)
    draw.text((460, 22), 'nginx.conf', fill='#dde6ff', font=title)
    lines = [
        ('server {', ''),
        ('    listen', '8080;'),
        ('    server_name', 'localhost;'),
        ('    client_max_body_size', limit + ';'),
        ('    proxy_read_timeout', timeout + ';'),
        ('    location / {', ''),
        ('        proxy_pass', 'http://localhost:3000;'),
        ('    }', ''),
        ('}', ''),
    ]
    for i, (key, value) in enumerate(lines):
        y = 108 + 55 * i
        draw.text((44, y + 6), str(i + 1), font=title, fill='#7287a8')
        draw.text((106, y), key, font=code, fill='#98d6ff' if value else '#ece9fd')
        if value:
            draw.text((106 + draw.textlength(key + ' ', font=code), y), value, font=code, fill='#ffd892')
    return image


def make_demo(path: Path):
    with av.open(str(path), 'w', format='mp4') as out:
        stream = out.add_stream('libx264', rate=4)
        codec = stream.codec_context
        codec.width, codec.height, codec.pix_fmt = 1120, 630, 'yuv420p'
        codec.options = {'crf': '15', 'preset': 'veryfast'}
        for scene in SCENES:
            image = screen(*scene)
            for _ in range(12):
                out.mux(stream.encode(av.VideoFrame.from_image(image)))
        out.mux(stream.encode())
