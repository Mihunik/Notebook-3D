"""Скрипт для Блендера: собрать видео из папки кадров (через видеоредактор Блендера).

Запуск: blender -b --factory-startup --python build_video.py -- <папка кадров> <файл.mp4> <fps> [качество]
Пишет в консоль BN_PROGRESS <кадр> <всего> и в конце BN_VIDEO_OK <путь>.
"""
import os
import shutil
import sys

import bpy

IMAGE_EXT = {".png", ".jpg", ".jpeg", ".exr", ".tif", ".tiff", ".bmp", ".tga", ".webp", ".hdr", ".dpx", ".jp2"}
QUALITY = {"high": "HIGH", "medium": "MEDIUM", "best": "PERC_LOSSLESS"}


def main():
    args = sys.argv[sys.argv.index("--") + 1:]
    folder, out, fps = args[0], args[1], int(args[2])
    quality = QUALITY.get(args[3] if len(args) > 3 else "high", "HIGH")
    files = sorted(f for f in os.listdir(folder)
                   if os.path.splitext(f)[1].lower() in IMAGE_EXT and os.path.isfile(os.path.join(folder, f)))
    if not files:
        print("BN_VIDEO_ERR нет кадров")
        sys.exit(2)

    first = bpy.data.images.load(os.path.join(folder, files[0]))
    w, h = first.size[:]
    bpy.data.images.remove(first)
    w, h = w - w % 2, h - h % 2  # H.264 хочет чётные размеры

    scene = bpy.context.scene
    ed = scene.sequence_editor_create()
    coll = ed.strips if hasattr(ed, "strips") else ed.sequences
    strip = coll.new_image(name="frames", filepath=os.path.join(folder, files[0]), channel=1, frame_start=1)
    for f in files[1:]:
        strip.elements.append(f)

    r = scene.render
    scene.frame_start, scene.frame_end = 1, len(files)
    r.resolution_x, r.resolution_y, r.resolution_percentage = w, h, 100
    r.fps, r.fps_base = fps, 1.0
    r.use_sequencer = True
    r.use_compositing = False
    if os.path.splitext(files[0])[1].lower() in {".exr", ".hdr"}:
        scene.view_settings.view_transform = "Standard"
    img = r.image_settings
    if hasattr(img, "media_type"):
        img.media_type = "VIDEO"
    img.file_format = "FFMPEG"
    r.ffmpeg.format = "MPEG4"
    r.ffmpeg.codec = "H264"
    r.ffmpeg.constant_rate_factor = quality
    r.ffmpeg.ffmpeg_preset = "GOOD"
    r.ffmpeg.audio_codec = "NONE"

    # Блендер дописывает к имени номера кадров, поэтому пишем во временную папку и потом переименовываем
    tmp = os.path.join(os.path.dirname(out), "_сборка_видео")
    shutil.rmtree(tmp, ignore_errors=True)
    os.makedirs(tmp)
    r.filepath = os.path.join(tmp, "video_")

    total = len(files)

    def progress(sc, _=None):
        print(f"BN_PROGRESS {sc.frame_current} {total}", flush=True)

    bpy.app.handlers.render_post.append(progress)
    bpy.ops.render.render(animation=True)

    made = [f for f in os.listdir(tmp) if f.lower().endswith((".mp4", ".mkv", ".mov", ".avi"))]
    if not made:
        print("BN_VIDEO_ERR Блендер не записал видео")
        sys.exit(3)
    if os.path.exists(out):
        os.remove(out)
    shutil.move(os.path.join(tmp, made[0]), out)
    shutil.rmtree(tmp, ignore_errors=True)
    print(f"BN_VIDEO_OK {out}", flush=True)


try:
    main()
except SystemExit:
    raise
except Exception as e:
    print(f"BN_VIDEO_ERR {e}", flush=True)
    sys.exit(1)
