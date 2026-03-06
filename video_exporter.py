"""
Export a presentation (slide PNGs + WAV narration) as a single MP4 video.

Uses ffmpeg to:
  1. Create one video segment per slide (image held for the audio duration)
  2. Concatenate all segments into one final MP4 with AAC audio
"""

import logging
import os
import subprocess
import tempfile
import wave
from pathlib import Path

logger = logging.getLogger("video_exporter")

SILENCE_DURATION = 3.0
EXTRA_PADDING = 1.0  # seconds of extra hold after audio ends


def _wav_duration(wav_path: str) -> float:
    with wave.open(wav_path, "rb") as wf:
        frames = wf.getnframes()
        rate = wf.getframerate()
        return frames / rate if rate else 0.0


def _write_silence_wav(path: str, duration: float, sample_rate: int = 24000):
    """Write a silent WAV file of the given duration."""
    import struct
    n_frames = int(sample_rate * duration)
    with wave.open(path, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(b"\x00\x00" * n_frames)


def export_presentation_video(
    slide_pngs: list[str],
    slide_wavs: list[str],
    output_path: str,
    on_progress=None,
) -> str:
    """
    Build an MP4 from slide images + audio files.

    Args:
        slide_pngs: ordered list of PNG file paths (one per slide)
        slide_wavs: ordered list of WAV file paths (one per slide, same length)
        output_path: where to write the final .mp4
        on_progress: optional callback(slide_index, total_slides)

    Returns:
        output_path on success
    """
    # Pad WAVs with empty entries if fewer than PNGs
    while len(slide_wavs) < len(slide_pngs):
        slide_wavs.append("")

    n_slides = len(slide_pngs)
    if n_slides == 0:
        raise ValueError("No slides to export")

    tmp_dir = tempfile.mkdtemp(prefix="deckvideo_")
    segments = []

    for i, (png_path, wav_path) in enumerate(zip(slide_pngs, slide_wavs)):
        if on_progress:
            on_progress(i, n_slides)

        # Determine duration from audio
        if os.path.exists(wav_path):
            dur = _wav_duration(wav_path) + EXTRA_PADDING
            audio_path = wav_path
        else:
            dur = SILENCE_DURATION
            audio_path = os.path.join(tmp_dir, f"silence_{i}.wav")
            _write_silence_wav(audio_path, dur)

        dur = max(dur, 1.0)  # minimum 1 second per slide
        seg_path = os.path.join(tmp_dir, f"seg_{i:03d}.mp4")

        cmd = [
            "ffmpeg", "-y",
            "-loop", "1", "-framerate", "1", "-i", png_path,
            "-i", audio_path,
            "-c:v", "libx264", "-tune", "stillimage",
            "-c:a", "aac", "-b:a", "192k", "-ar", "44100", "-ac", "2",
            "-vf", "scale=1920:1080:force_original_aspect_ratio=decrease,pad=1920:1080:(ow-iw)/2:(oh-ih)/2:color=black,format=yuv420p",
            "-t", f"{dur:.2f}",
            "-shortest",
            seg_path,
        ]
        result = subprocess.run(cmd, capture_output=True, text=True)
        if result.returncode != 0:
            logger.error("ffmpeg segment %d failed: %s", i, result.stderr[-500:])
            raise RuntimeError(f"ffmpeg failed for slide {i}: {result.stderr[-200:]}")

        segments.append(seg_path)
        logger.info("Segment %d/%d: %.1fs", i + 1, n_slides, dur)

    # Write concat list
    concat_list = os.path.join(tmp_dir, "concat.txt")
    with open(concat_list, "w") as f:
        for seg in segments:
            f.write(f"file '{seg}'\n")

    # Concatenate all segments
    if on_progress:
        on_progress(n_slides, n_slides)

    os.makedirs(os.path.dirname(os.path.abspath(output_path)), exist_ok=True)

    cmd = [
        "ffmpeg", "-y",
        "-f", "concat", "-safe", "0", "-i", concat_list,
        "-c:v", "libx264", "-preset", "fast", "-crf", "23",
        "-c:a", "aac", "-b:a", "192k",
        "-movflags", "+faststart",
        output_path,
    ]
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        logger.error("ffmpeg concat failed: %s", result.stderr[-500:])
        raise RuntimeError(f"ffmpeg concat failed: {result.stderr[-200:]}")

    # Cleanup temp files
    for seg in segments:
        try:
            os.remove(seg)
        except OSError:
            pass
    try:
        os.remove(concat_list)
        os.rmdir(tmp_dir)
    except OSError:
        pass

    total_dur = sum(
        _wav_duration(w) + EXTRA_PADDING if os.path.exists(w) else SILENCE_DURATION
        for w in slide_wavs
    )
    logger.info("Exported %d-slide video (%.1fs) → %s", n_slides, total_dur, output_path)
    return output_path
