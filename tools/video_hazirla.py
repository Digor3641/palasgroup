#!/usr/bin/env python3
"""PALAS video hazırlayıcı: telefonla çekilen klipleri Instagram Reels / Shorts formatına getirir.

Yaptığı işler (yapay zekâ değil, sabit kurallar; ücretsiz, bilgisayarında çalışır):
  - Dikey 1080x1920 (9:16) kadraja sığdırır, kenarları kırpar
  - Birden fazla klibi arka arkaya birleştirir
  - İstersen alta firma yazısı koyar
  - Başta kısa belirme, sonda kararma ekler
  - Sesi dengeler (çok kısık/yüksek olmasın), sessiz klipleri sorunsuz işler
  - En fazla --max saniyeye kırpar, Instagram'ın sevdiği H.264/AAC formatında kaydeder

Gereken: ffmpeg kurulu olmalı (ffmpeg.org). Kullanım:
  python tools/video_hazirla.py klip1.mp4 klip2.mp4 -o reels.mp4 --metin "PALAS GROUP | Gebze" --max 30
"""
import argparse
import os
import shutil
import subprocess
import sys
import tempfile

W, H, FPS = 1080, 1920, 30
FONTS = [
    "C:/Windows/Fonts/arialbd.ttf", "C:/Windows/Fonts/arial.ttf", "/Library/Fonts/Arial Bold.ttf",
    "/System/Library/Fonts/Supplemental/Arial Bold.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
]


def run(cmd):
    p = subprocess.run(cmd, capture_output=True, text=True)
    if p.returncode != 0:
        sys.exit("ffmpeg hatası:\n" + p.stderr[-1500:])
    return p.stdout


def has_audio(path):
    out = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "a", "-show_entries", "stream=index",
                          "-of", "csv=p=0", path], capture_output=True, text=True).stdout
    return bool(out.strip())


def duration(path):
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", path],
                         capture_output=True, text=True).stdout.strip()
    return float(out or 0)


def esc_path(p):
    """ffmpeg filtre içinde dosya yolu kaçışı (Windows'ta C: iki nokta üst üste sorun çıkarır)."""
    return p.replace("\\", "/").replace(":", r"\:").replace("'", r"\'")


def normalize(src, dst):
    vf = (f"scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},setsar=1,fps={FPS},format=yuv420p")
    cmd = ["ffmpeg", "-y", "-i", src]
    if not has_audio(src):
        cmd += ["-f", "lavfi", "-i", "anullsrc=r=44100:cl=stereo", "-shortest"]
    cmd += ["-vf", vf, "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-c:a", "aac", "-ar", "44100", "-ac", "2", dst]
    run(cmd)


def main():
    ap = argparse.ArgumentParser(description="Klipleri dikey Reels formatına hazırlar.")
    ap.add_argument("girdi", nargs="+", help="video dosyaları (sırayla birleştirilir)")
    ap.add_argument("-o", "--cikti", default="reels.mp4")
    ap.add_argument("--metin", default="", help="alta yazılacak yazı (isteğe bağlı)")
    ap.add_argument("--max", type=float, default=30, help="en fazla süre (saniye)")
    ap.add_argument("--font", default="", help="yazı tipi dosyası (.ttf); boşsa otomatik bulunur")
    a = ap.parse_args()

    if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
        sys.exit("ffmpeg bulunamadı. https://ffmpeg.org adresinden kurup PATH'e ekleyin.")
    for f in a.girdi:
        if not os.path.isfile(f):
            sys.exit(f"Dosya bulunamadı: {f}")
    if a.max < 3 or a.max > 180:
        sys.exit("--max 3 ile 180 saniye arasında olmalı.")

    with tempfile.TemporaryDirectory() as tmp:
        parts = []
        for i, f in enumerate(a.girdi):
            dst = os.path.join(tmp, f"p{i}.mp4")
            normalize(f, dst)
            parts.append(dst)
        lst = os.path.join(tmp, "list.txt")
        with open(lst, "w", encoding="utf-8") as fh:
            for p in parts:
                fh.write("file '" + p.replace("\\", "/").replace("'", "'\\''") + "'\n")
        joined = os.path.join(tmp, "joined.mp4")
        run(["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", lst, "-c", "copy", joined])

        total = min(duration(joined), a.max)
        vf = ["fade=t=in:st=0:d=0.4", f"fade=t=out:st={max(0.0, total - 0.6):.2f}:d=0.6"]
        if a.metin.strip():
            font = a.font or next((x for x in FONTS if os.path.isfile(x)), "")
            if not font:
                sys.exit("Yazı tipi bulunamadı. --font ile bir .ttf dosyası verin ya da --metin kullanmayın.")
            tf = os.path.join(tmp, "metin.txt")
            with open(tf, "w", encoding="utf-8") as fh:
                fh.write(a.metin.strip())
            vf.insert(0, f"drawtext=fontfile='{esc_path(font)}':textfile='{esc_path(tf)}':fontcolor=white:fontsize=52:"
                         f"box=1:boxcolor=0x14213dCC:boxborderw=22:x=(w-text_w)/2:y=h-text_h-170")
        af = f"loudnorm=I=-16:TP=-1.5:LRA=11,afade=t=in:st=0:d=0.2,afade=t=out:st={max(0.0, total - 0.6):.2f}:d=0.6"
        run(["ffmpeg", "-y", "-i", joined, "-t", f"{total:.2f}", "-vf", ",".join(vf), "-af", af,
             "-c:v", "libx264", "-preset", "medium", "-crf", "21", "-pix_fmt", "yuv420p", "-profile:v", "high",
             "-c:a", "aac", "-b:a", "128k", "-movflags", "+faststart", a.cikti])
    print(f"Hazır: {a.cikti} ({total:.1f} sn, {W}x{H})")


if __name__ == "__main__":
    main()
