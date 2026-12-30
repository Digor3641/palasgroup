"""Önce/sonra videosu üretici (ffmpeg). Dikey 1080x1920, Reels / Shorts / TikTok uyumlu.

Akış: [ÖNCE fotoğrafları] -> [SONRA fotoğrafları] -> [varsa çalışma videoları] -> kapanış kartı (firma + telefon).
Bu bir "yapay zekâ" değil, sabit bir kurgu şablonudur; metni (açıklamayı) dil modeli yazar.
Gereken: ffmpeg ve ffprobe (PATH'te). Ses eklenmez (sessiz ses kanalı konur).
"""
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

W, H, FPS = 1080, 1920, 30
MAX_TOTAL = 58.0        # saniye (Shorts/Reels sınırlarının altında)
OUTRO = 2.5
CLIP_MAX = 8.0
FONTS = [
    "C:/Windows/Fonts/arialbd.ttf", "C:/Windows/Fonts/arial.ttf",
    "/Library/Fonts/Arial Bold.ttf", "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
    "/usr/share/fonts/dejavu/DejaVuSans-Bold.ttf",
]
RED, GREEN, BLUE = "0xB03A2E", "0x1E8449", "0x1F3A68"


class RenderError(Exception):
    pass


def _bin(name):
    """FFMPEG_PATH / FFPROBE_PATH (tam yol) varsa onu, yoksa PATH'teki programı kullanır."""
    env = os.getenv(name.upper() + "_PATH", "").strip().strip('"')
    if env and os.path.isfile(env):
        return env
    return shutil.which(name) or name


def available():
    return bool(shutil.which(_bin("ffmpeg")) and shutil.which(_bin("ffprobe")))


def find_font():
    env = os.getenv("FONT_PATH", "").strip()
    for f in ([env] if env else []) + FONTS:
        if f and os.path.isfile(f):
            return f
    return ""


def _run(cmd, timeout=600):
    cmd = [_bin("ffmpeg") if c == "ffmpeg" else c for c in cmd]
    # Windows'ta varsayılan kod sayfası (cp1254) ffmpeg çıktısını çözemeyip çökebilir: utf-8 + hatalıyı yoksay
    p = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout)
    if p.returncode != 0:
        raise RenderError(p.stderr[-600:])
    return p.stdout


def image_ok(path):
    """Görselin gerçekten çözülebildiğini hızlıca doğrular (bozuk/yarım dosya ffmpeg'i bekletmesin)."""
    try:
        p = subprocess.run([_bin("ffmpeg"), "-v", "error", "-i", str(path), "-frames:v", "1", "-f", "null", "-"],
                           capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=30)
        return p.returncode == 0 and not p.stderr.strip()
    except (subprocess.TimeoutExpired, OSError):
        return False


def duration(path):
    out = subprocess.run([_bin("ffprobe"), "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
                         capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60).stdout.strip()
    try:
        return float(out)
    except ValueError:
        return 0.0


def _esc(p):
    return str(p).replace("\\", "/").replace(":", r"\:").replace("'", r"\'")


def _txt(tmp, name, text):
    f = Path(tmp) / name
    f.write_text(text, encoding="utf-8")
    return f


def _drawtext(font, textfile, size, color, y, box=None):
    s = (f"drawtext=fontfile='{_esc(font)}':textfile='{_esc(textfile)}':fontcolor={color}:fontsize={size}:"
         f"x=(w-text_w)/2:y={y}")
    if box:
        s += f":box=1:boxcolor={box}@0.88:boxborderw=26"
    return s


def _segment(src, dst, dur, label, color, brand, font, tmp, is_image, idx):
    fc = ("[0:v]split=2[a][b];"
          "[a]scale=270:480:force_original_aspect_ratio=increase,crop=270:480,boxblur=8:2,"
          f"scale={W}:{H}[bg];"
          f"[b]scale={W}:{H}:force_original_aspect_ratio=decrease[fg];"
          "[bg][fg]overlay=(W-w)/2:(H-h)/2,setsar=1,format=yuv420p")
    if font:
        lf = _txt(tmp, f"l{idx}.txt", label)
        bf = _txt(tmp, f"b{idx}.txt", brand)
        fc += "," + _drawtext(font, lf, 78, "white", 150, color) + "," + _drawtext(font, bf, 40, "white", "h-190", "0x14213d")
    fc += f",fade=t=in:st=0:d=0.25,fade=t=out:st={max(0.0, dur - 0.25):.2f}:d=0.25[v]"
    cmd = ["ffmpeg", "-y", "-loglevel", "error"]
    if is_image:
        cmd += ["-loop", "1", "-framerate", str(FPS)]
    cmd += ["-t", f"{dur:.2f}", "-i", str(src), "-f", "lavfi", "-i", "anullsrc=r=44100:cl=stereo",
            "-filter_complex", fc, "-map", "[v]", "-map", "1:a", "-t", f"{dur:.2f}", "-r", str(FPS),
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "22", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "96k", "-shortest", str(dst)]
    _run(cmd, timeout=120 if is_image else 300)


def _outro(dst, font, tmp, phone):
    vf = "format=yuv420p"
    if font:
        a = _txt(tmp, "o1.txt", "PALAS GROUP")
        b = _txt(tmp, "o2.txt", "Ücretsiz keşif")
        parts = [_drawtext(font, a, 100, "0xF2B705", 700), _drawtext(font, b, 64, "white", 870)]
        if phone:
            parts.append(_drawtext(font, _txt(tmp, "o3.txt", phone), 56, "white", 970))
        vf = ",".join(parts) + ",format=yuv420p"
    vf += f",fade=t=in:st=0:d=0.25,fade=t=out:st={OUTRO - 0.3:.2f}:d=0.3"
    _run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", f"color=c=0x14213d:s={W}x{H}:r={FPS}",
          "-f", "lavfi", "-i", "anullsrc=r=44100:cl=stereo", "-t", f"{OUTRO}", "-vf", vf,
          "-c:v", "libx264", "-preset", "veryfast", "-crf", "22", "-pix_fmt", "yuv420p",
          "-c:a", "aac", "-b:a", "96k", "-shortest", str(dst)])


def render(before, after, clips, out, brand="PALAS GROUP", phone=""):
    """before/after/clips: dosya yolu listeleri. out: çıktı .mp4. {'duration','skipped','font'} döner."""
    if not available():
        raise RenderError("ffmpeg kurulu değil. https://ffmpeg.org adresinden kurup PATH'e ekleyin.")
    font = find_font()
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    clip_durs = []
    for c in clips:
        d = duration(c)
        clip_durs.append(min(CLIP_MAX, d) if d > 0 else 0)
    # süre bütçesi: önce çalışma videoları, kalanı fotoğraflara
    clips_used = []
    total_clip = 0.0
    n_img = len(before) + len(after)
    min_img_total = 1.2 * n_img
    for c, d in zip(clips, clip_durs):
        if d >= 1 and total_clip + d + OUTRO + min_img_total <= MAX_TOTAL:
            clips_used.append((c, d))
            total_clip += d
    per_img = max(1.2, min(2.5, (MAX_TOTAL - OUTRO - total_clip) / max(1, n_img)))
    skipped = []
    last_err = ""
    with tempfile.TemporaryDirectory() as tmp:
        parts = []
        i = 0
        plan = ([(p, "ÖNCE", RED, True, per_img) for p in before] + [(p, "SONRA", GREEN, True, per_img) for p in after]
                + [(p, "UYGULAMA", BLUE, False, d) for p, d in clips_used])
        for src, label, color, is_img, dur in plan:
            dst = Path(tmp) / f"s{i}.mp4"
            if is_img and not image_ok(src):
                last_err = f"{Path(src).name}: görsel bozuk veya okunamıyor"
                skipped.append(Path(src).name)
                i += 1
                continue
            try:
                try:
                    _segment(src, dst, dur, label, color, brand, font, tmp, is_img, i)
                except RenderError as e:
                    if not font:
                        raise
                    last_err = str(e)
                    font = ""            # bu ffmpeg yazı (drawtext) desteklemiyor olabilir: yazısız devam et
                    _segment(src, dst, dur, label, color, brand, font, tmp, is_img, i)
                parts.append(dst)
            except (RenderError, subprocess.TimeoutExpired) as e:
                last_err = str(e) or "zaman aşımı"
                skipped.append(Path(src).name)
            i += 1
        if not parts:
            raise RenderError("Hiçbir görsel/video işlenemedi. ffmpeg mesajı: " + last_err[-300:])
        outro = Path(tmp) / "outro.mp4"
        try:
            _outro(outro, font, tmp, phone)
        except RenderError:
            _outro(outro, "", tmp, phone)
        parts.append(outro)
        lst = Path(tmp) / "list.txt"
        lst.write_text("".join("file '" + str(p).replace("\\", "/").replace("'", "'\\''") + "'\n" for p in parts), encoding="utf-8")
        _run(["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(lst), "-c", "copy",
              "-movflags", "+faststart", str(out)])
    if not out.is_file() or out.stat().st_size < 1000:
        raise RenderError("Video dosyası oluşmadı.")
    return {"duration": duration(out), "skipped": skipped, "font": bool(font)}
