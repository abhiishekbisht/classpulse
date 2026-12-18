"""Generate a controlled blank fixture and probe one authorized video frame."""
import math
import os
from pathlib import Path


def write_blank_mp4(path):
    import cv2
    import numpy as np

    writer = cv2.VideoWriter(str(path), cv2.CAP_FFMPEG, cv2.VideoWriter.fourcc(*"avc1"), 8, (160, 96))
    try:
        if not writer.isOpened():
            raise RuntimeError("The fixture generator needs an OpenCV build with an H.264 encoder.")
        frame = np.zeros((96, 160, 3), dtype=np.uint8)
        for _ in range(16):
            writer.write(frame)
    finally:
        writer.release()


def fingerprint(stream):
    info = os.fstat(stream.fileno())
    return [info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns]


def container_type(header):
    if header[4:8] == b"ftyp":
        return "video/quicktime" if header[8:12] == b"qt  " else "video/mp4"
    if header[:4] == b"RIFF" and header[8:12] == b"AVI ":
        return "video/x-msvideo"
    if header.startswith(bytes.fromhex("1a45dfa3")):
        return "video/x-matroska"
    return None


def inspect_video(stream):
    import cv2

    header = os.pread(stream.fileno(), 16, 0)
    result = dict(valid=False, duration=None, width=None, height=None, frame_rate=None,
                  video_stream_available=None, first_frame_decoded=False, decoder_compatible=False,
                  media_type=container_type(header), decoder="OpenCV / FFmpeg")
    if not header:
        return dict(result, video_stream_available=False, message="The recording is empty.")
    if not result["media_type"]:
        return dict(result, message="Unrecognized or damaged video container.")
    # Keep the checked descriptor open. Reopening the catalog path here could decode a replacement.
    capture = cv2.VideoCapture()
    try:
        if not capture.open(str(Path("/dev/fd") / str(stream.fileno())), cv2.CAP_FFMPEG):
            return dict(result, message="FFmpeg could not open a video stream in this container.")
        ok, frame = capture.read()
        if not ok or frame is None or not frame.size:
            return dict(result, message="The first video frame could not be decoded.")
        height, width = frame.shape[:2]
        result.update(width=width, height=height, first_frame_decoded=True,
                      video_stream_available=True, decoder_compatible=True)
        fps = capture.get(cv2.CAP_PROP_FPS)
        frames = capture.get(cv2.CAP_PROP_FRAME_COUNT)
        if not all(math.isfinite(v) and v > 0 for v in (fps, frames)):
            return dict(result, message="Cannot determine a positive source FPS and duration.")
        return dict(result, valid=True, frame_rate=fps, duration=frames / fps,
                    message="First video frame and source timing validated.")
    except cv2.error:
        return dict(result, message="The local video decoder rejected this file.")
    finally:
        capture.release()
