"""Turn a short video (or a large GIF) into a small GIF that can travel inside an email."""
import io
import os

VIDEO_TYPES = (".mp4", ".mov", ".m4v", ".avi", ".mkv", ".webm", ".wmv", ".gif")
SECONDS = 8.0                                 # longer clips are cut: an email has to stay small
MAX_BYTES = 2_500_000
SIZES = ((600, 10, 128), (520, 9, 128), (480, 8, 96), (400, 7, 96), (360, 6, 64), (300, 5, 64))       # width, frames a second, colours


def length(path):
    """Seconds of video in the file (0 when the file does not say)."""
    if path.lower().endswith(".gif"):
        from PIL import Image
        with Image.open(path) as im:
            total = 0
            for i in range(getattr(im, "n_frames", 1)):
                im.seek(i)
                total += im.info.get("duration", 100) or 100
        return total / 1000.0
    import cv2
    cap = cv2.VideoCapture(path)
    fps, n = cap.get(cv2.CAP_PROP_FPS), cap.get(cv2.CAP_PROP_FRAME_COUNT)
    cap.release()
    return n / fps if fps and fps > 0 and n > 0 else 0.0


def _frames(path, start, fps, width):
    """PIL pictures, fps a second, from `start` for at most SECONDS."""
    from PIL import Image

    def small(im):
        return im.resize((width, max(1, round(im.height * width / im.width))), Image.LANCZOS) if im.width > width else im
    out, want = [], start
    if path.lower().endswith(".gif"):
        with Image.open(path) as gif:
            t = 0.0
            for i in range(getattr(gif, "n_frames", 1)):
                gif.seek(i)
                t += (gif.info.get("duration", 100) or 100) / 1000.0
                while want < t and want < start + SECONDS:
                    out.append(small(gif.convert("RGB")))
                    want += 1.0 / fps
        return out
    import cv2
    cap = cv2.VideoCapture(path)
    rate = cap.get(cv2.CAP_PROP_FPS)
    rate = rate if rate and 1 <= rate <= 240 else 25.0
    i = 0
    while want < start + SECONDS:
        if not cap.grab():
            break
        if i / rate >= want:
            ok, f = cap.retrieve()
            if ok:
                out.append(small(Image.fromarray(cv2.cvtColor(f, cv2.COLOR_BGR2RGB))))
            want += 1.0 / fps
        i += 1
    cap.release()
    return out


def make_gif(src, dst, start=0.0):
    """Write dst from src, stepping the size down until it fits. Returns the size in bytes."""
    from PIL import Image
    data = b""
    for width, fps, colours in SIZES:
        frames = _frames(src, start, fps, width)
        if not frames:
            raise RuntimeError("No pictures could be read from %s. Export it as MP4 and try again." % os.path.basename(src))
        # one palette for the whole clip, taken from frames spread through it, so colours do not flicker
        picks = frames[::max(1, len(frames) // 6)][:6]
        sheet = Image.new("RGB", (picks[0].width, sum(p.height for p in picks)))
        y = 0
        for p in picks:
            sheet.paste(p, (0, y))
            y += p.height
        pal = sheet.quantize(colors=colours)
        done = [f.quantize(palette=pal, dither=Image.Dither.NONE) for f in frames]
        buf = io.BytesIO()
        done[0].save(buf, "GIF", save_all=True, append_images=done[1:], duration=round(1000 / fps), loop=0, optimize=True)
        data = buf.getvalue()
        if len(data) <= MAX_BYTES:
            break
    with open(str(dst) + ".tmp", "wb") as f:
        f.write(data)
    os.replace(str(dst) + ".tmp", dst)
    return len(data)
