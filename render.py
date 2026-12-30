#!/usr/bin/env python3
"""
Fast parallel deterministic frame-by-frame motion-design renderer for Operix Promo Video
(9:16, 1080x1920 @ 30fps, H.264 High + AAC 192kbps).
Uses 4 parallel Playwright workers + JPEG q=96 pipes into ffmpeg for ~45s full HD render,
and builds a 6-scene contact sheet for visual QA.
"""
import concurrent.futures
import functools
import http.server
import io
import os
import socketserver
import subprocess
import threading
import time
from PIL import Image
from playwright.sync_api import sync_playwright

BASE_DIR = "/home/antigravity/operix-promo-video"
OUT_DIR = os.path.join(BASE_DIR, "output")
AUDIO_PATH = os.path.join(OUT_DIR, "soundtrack.wav")
VIDEO_PATH = os.path.join(OUT_DIR, "operix-pub-9x16.mp4")
CONTACT_PATH = os.path.join(OUT_DIR, "contact-sheet.png")

DURATION = 28.0
FPS = 30
TOTAL_FRAMES = int(DURATION * FPS)  # 840 frames
WORKERS = 4

QA_TIMES = [2.8, 6.8, 10.6, 17.6, 22.8, 26.8]
QA_FRAMES = {int(round(t * FPS)): idx for idx, t in enumerate(QA_TIMES)}


class QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, format, *args):
        pass


def start_server(directory: str):
    handler = functools.partial(QuietHandler, directory=directory)
    httpd = socketserver.TCPServer(("127.0.0.1", 0), handler)
    port = httpd.server_address[1]
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    return httpd, port


def render_chunk(worker_id: int, start_f: int, end_f: int, url: str):
    chunk_path = os.path.join(OUT_DIR, f"chunk_{worker_id}.mp4")
    ffmpeg_cmd = [
        "ffmpeg", "-y",
        "-f", "image2pipe",
        "-vcodec", "mjpeg",
        "-r", str(FPS),
        "-i", "-",
        "-c:v", "libx264",
        "-preset", "fast",
        "-crf", "17",
        "-pix_fmt", "yuv420p",
        chunk_path,
    ]
    qa_captured = {}

    with sync_playwright() as p:
        browser = p.chromium.launch(
            executable_path="/usr/bin/google-chrome",
            headless=True,
            args=["--no-sandbox", "--disable-gpu-sandbox", "--font-render-hinting=none"],
        )
        context = browser.new_context(
            viewport={"width": 540, "height": 960},
            device_scale_factor=2,
        )
        page = context.new_page()
        page.goto(url, wait_until="networkidle")
        page.evaluate("() => document.fonts.ready")
        page.wait_for_timeout(200)

        proc = subprocess.Popen(
            ffmpeg_cmd,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        try:
            for frame_idx in range(start_f, end_f):
                t = frame_idx / FPS
                page.evaluate(f"window.renderFrame({t:.5f})")
                jpg_bytes = page.screenshot(type="jpeg", quality=96)
                proc.stdin.write(jpg_bytes)

                if frame_idx in QA_FRAMES:
                    qa_captured[QA_FRAMES[frame_idx]] = jpg_bytes
        finally:
            if proc.stdin and not proc.stdin.closed:
                proc.stdin.close()
            stderr = proc.stderr.read() if proc.stderr else b""
            proc.wait()
            browser.close()

        if proc.returncode != 0:
            raise RuntimeError(f"Worker {worker_id} ffmpeg failed:\n{stderr.decode('utf-8', errors='ignore')}")

    print(f"Worker {worker_id} finished frames {start_f}-{end_f - 1}", flush=True)
    return chunk_path, qa_captured


def build_contact_sheet(qa_map: dict[int, bytes], out_path: str):
    tw, th = 360, 640
    sheet = Image.new("RGB", (tw * 3, th * 2), (12, 12, 14))
    for idx in range(6):
        if idx not in qa_map:
            continue
        img = Image.open(io.BytesIO(qa_map[idx])).convert("RGB")
        resized = img.resize((tw, th), Image.Resampling.LANCZOS)
        sheet.paste(resized, ((idx % 3) * tw, (idx // 3) * th))
    sheet.save(out_path, "PNG")
    print(f"Saved QA contact sheet: {out_path}")


def main():
    os.makedirs(OUT_DIR, exist_ok=True)
    if not os.path.exists(AUDIO_PATH):
        raise FileNotFoundError(f"Missing {AUDIO_PATH}. Run audio.py first.")

    httpd, port = start_server(BASE_DIR)
    url = f"http://127.0.0.1:{port}/scene.html"
    t_start = time.time()

    chunk_size = TOTAL_FRAMES // WORKERS
    ranges = []
    for w in range(WORKERS):
        s = w * chunk_size
        e = TOTAL_FRAMES if w == WORKERS - 1 else (w + 1) * chunk_size
        ranges.append((w, s, e))

    qa_all = {}
    chunk_paths = [None] * WORKERS

    try:
        with concurrent.futures.ThreadPoolExecutor(max_workers=WORKERS) as ex:
            futs = {ex.submit(render_chunk, w, s, e, url): w for (w, s, e) in ranges}
            for fut in concurrent.futures.as_completed(futs):
                w = futs[fut]
                cpath, qmap = fut.result()
                chunk_paths[w] = cpath
                qa_all.update(qmap)
    finally:
        httpd.shutdown()

    # Concat chunks + mux audio into final faststart MP4
    concat_txt = os.path.join(OUT_DIR, "concat.txt")
    with open(concat_txt, "w") as f:
        for cp in chunk_paths:
            f.write(f"file '{cp}'\n")

    mux_cmd = [
        "ffmpeg", "-y",
        "-f", "concat", "-safe", "0", "-i", concat_txt,
        "-i", AUDIO_PATH,
        "-c:v", "copy",
        "-c:a", "aac", "-b:a", "192k",
        "-movflags", "+faststart",
        "-shortest",
        VIDEO_PATH,
    ]
    res = subprocess.run(mux_cmd, capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"Final mux failed:\n{res.stderr}")

    # Clean up temporary chunks
    for cp in chunk_paths:
        if cp and os.path.exists(cp):
            os.remove(cp)
    if os.path.exists(concat_txt):
        os.remove(concat_txt)

    if qa_all:
        build_contact_sheet(qa_all, CONTACT_PATH)

    size_mb = os.path.getsize(VIDEO_PATH) / (1024 * 1024)
    print(f"DONE: {VIDEO_PATH} ({size_mb:.2f} MB) in {time.time() - t_start:.1f}s")


if __name__ == "__main__":
    main()
