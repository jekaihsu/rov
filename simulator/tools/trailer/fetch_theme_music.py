#!/usr/bin/env python3
"""Fetch pinned public-domain recordings and build the theme film's EBU R128 music stem.

Only the manifest and this script belong in git. Sources, cuts, measurements and WAV
output are local build artifacts. No game audio or simulation settings are modified.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
import shutil
import subprocess
import urllib.request
from pathlib import Path


DEFAULT_MANIFEST = Path(__file__).with_name("theme_music.json")
ALLOWED_LICENSES = {"CC0-1.0", "PDM-1.0"}
SAMPLE_RATE = 48000


def finite_number(value, label, minimum=0):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{label}: expected a number")
    if not math.isfinite(value) or value < minimum:
        raise ValueError(f"{label}: expected finite value >= {minimum}")
    return float(value)


def validate_manifest(data):
    """Reject conditional licences, ambiguous identifiers and invalid time ranges."""
    if data.get("version") != 1:
        raise ValueError("Unsupported music manifest version")
    duration = finite_number(data["duration"], "duration", 0.001)
    recordings = {}
    for recording in data["recordings"]:
        ident = recording["id"]
        if not re.fullmatch(r"[a-z0-9_-]+", ident) or ident in recordings:
            raise ValueError(f"Invalid or duplicate recording id: {ident}")
        if recording["license"] not in ALLOWED_LICENSES:
            raise ValueError(f"Recording licence must be CC0 or Public Domain Mark: {ident}")
        if not recording["url"].startswith("https://"):
            raise ValueError(f"Recording URL must use HTTPS: {ident}")
        if not re.fullmatch(r"[0-9a-f]{64}", recording["sha256"]):
            raise ValueError(f"Missing pinned SHA-256: {ident}")
        if not recording.get("evidence") or not recording.get("source_page"):
            raise ValueError(f"Missing recording-level licence evidence: {ident}")
        recordings[ident] = recording
    if not recordings or not data["cues"]:
        raise ValueError("Recordings and cues must not be empty")
    cue_ids = set()
    for cue in data["cues"]:
        if not re.fullmatch(r"[a-z0-9_-]+", cue["id"]) or cue["id"] in cue_ids:
            raise ValueError("Invalid or duplicate cue id")
        cue_ids.add(cue["id"])
        if cue["recording_id"] not in recordings:
            raise ValueError(f"Unknown recording: {cue['recording_id']}")
        start = finite_number(cue["start"], "cue start")
        length = finite_number(cue["duration"], "cue duration", 0.001)
        finite_number(cue["source_start"], "source start")
        fade_in = finite_number(cue["fade_in"], "fade in")
        fade_out = finite_number(cue["fade_out"], "fade out")
        finite_number(cue["gain_db"], "gain dB", -60)
        if start + length > duration + 1e-6 or fade_in + fade_out > length:
            raise ValueError(f"Cue or fades exceed available duration: {cue['id']}")
    target = data["loudness"]
    for name, low, high in (("integrated_lufs", -70, -5), ("true_peak_dbtp", -9, 0), ("lra_lu", 1, 50)):
        if finite_number(target[name], name, low) > high:
            raise ValueError(f"{name} exceeds ffmpeg loudnorm range")
    return data


def sha256(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def fetch_recording(recording, cache):
    """Never reuse or overwrite a cached source whose checksum has changed."""
    cache = Path(cache)
    cache.mkdir(parents=True, exist_ok=True)
    destination = cache / (recording["id"] + ".mp3")
    if destination.exists():
        if sha256(destination) != recording["sha256"]:
            raise ValueError(f"SHA-256 mismatch in cached file: {destination}; remove it after investigation")
        return destination
    temporary = destination.with_suffix(".mp3.part")
    request = urllib.request.Request(recording["url"], headers={"User-Agent": "ROV-Theme-Music/1.0"})
    try:
        with urllib.request.urlopen(request, timeout=120) as response, temporary.open("wb") as output:
            shutil.copyfileobj(response, output)
        actual = sha256(temporary)
        if actual != recording["sha256"]:
            raise ValueError(f"SHA-256 mismatch for {recording['id']}: expected {recording['sha256']}, got {actual}")
        temporary.replace(destination)
    finally:
        temporary.unlink(missing_ok=True)
    return destination


def run(command):
    result = subprocess.run(command, check=False, capture_output=True, text=True)
    if result.returncode:
        raise RuntimeError(f"Command failed ({result.returncode}): {command[0]}\n{result.stderr[-6000:]}")
    return result


def probe_duration(path):
    result = run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "json", str(path)])
    return float(json.loads(result.stdout)["format"]["duration"])


def cue_filters(cue):
    """Sample-accurate cuts; gain and fades happen before programme loudness measurement."""
    filters = [
        f"atrim=start={cue['source_start']}:duration={cue['duration']}",
        "asetpts=PTS-STARTPTS",
        f"aresample={SAMPLE_RATE}",
        "aformat=channel_layouts=stereo",
        f"volume={cue['gain_db']}dB",
    ]
    if cue["fade_in"]:
        filters.append(f"afade=t=in:st=0:d={cue['fade_in']}")
    if cue["fade_out"]:
        filters.append(f"afade=t=out:st={cue['duration'] - cue['fade_out']}:d={cue['fade_out']}")
    return ",".join(filters)


def loudness_filter(target, measured=None):
    parts = [
        f"I={target['integrated_lufs']}",
        f"TP={target['true_peak_dbtp']}",
        f"LRA={target['lra_lu']}",
    ]
    if measured:
        for key, source in (("measured_I", "input_i"), ("measured_TP", "input_tp"),
                            ("measured_LRA", "input_lra"), ("measured_thresh", "input_thresh"),
                            ("offset", "target_offset")):
            value = float(measured[source])
            if not math.isfinite(value):
                raise ValueError("Cannot normalize a silent or invalid music programme")
            parts.append(f"{key}={value}")
        parts.append("linear=true")
    parts.append("print_format=json")
    return "loudnorm=" + ":".join(parts)


def parse_loudness(stderr):
    blocks = re.findall(r'\{\s*"input_i".*?\}', stderr, flags=re.DOTALL)
    if not blocks:
        raise ValueError("ffmpeg did not return loudnorm measurements")
    return json.loads(blocks[-1])


def build_music(manifest, sources, output):
    output = Path(output)
    cuts = output / "cuts"
    cuts.mkdir(parents=True, exist_ok=True)
    cue_paths = []
    for cue in manifest["cues"]:
        source = sources[cue["recording_id"]]
        if cue["source_start"] + cue["duration"] > probe_duration(source) + 0.001:
            raise ValueError(f"Source too short for cue {cue['id']}")
        path = cuts / (cue["id"] + ".wav")
        run(["ffmpeg", "-hide_banner", "-nostdin", "-y", "-i", str(source), "-af", cue_filters(cue),
             "-map_metadata", "-1", "-c:a", "pcm_f32le", str(path)])
        cue_paths.append(path)
    command = ["ffmpeg", "-hide_banner", "-nostdin", "-y"]
    for path in cue_paths:
        command.extend(["-i", str(path)])
    graph = []
    for index, cue in enumerate(manifest["cues"]):
        delay = round(cue["start"] * SAMPLE_RATE)
        graph.append(f"[{index}:a]adelay={delay}S:all=1[c{index}]")
    labels = "".join(f"[c{index}]" for index in range(len(cue_paths)))
    graph.append(
        f"{labels}amix=inputs={len(cue_paths)}:normalize=0:dropout_transition=0,"
        f"apad,atrim=duration={manifest['duration']}[music]"
    )
    assembled = output / "music-before-r128.wav"
    command.extend(["-filter_complex", ";".join(graph), "-map", "[music]", "-c:a", "pcm_f32le", str(assembled)])
    run(command)
    target = manifest["loudness"]
    measured = parse_loudness(run([
        "ffmpeg", "-hide_banner", "-nostdin", "-i", str(assembled), "-af", loudness_filter(target),
        "-f", "null", "-",
    ]).stderr)
    destination = output / "music.wav"
    rendered = parse_loudness(run([
        "ffmpeg", "-hide_banner", "-nostdin", "-y", "-i", str(assembled),
        "-af", loudness_filter(target, measured), "-ar", str(SAMPLE_RATE), "-ac", "2",
        "-map_metadata", "-1", "-c:a", "pcm_s24le", str(destination),
    ]).stderr)
    report = {"pass_1": measured, "pass_2": rendered, "duration": probe_duration(destination)}
    (output / "loudness.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return destination


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    parser.add_argument("--output-dir", type=Path, default=Path("output/theme-film/music"))
    parser.add_argument("--cache-dir", type=Path, help="Reuse original MP3s; each file is always SHA-256 checked")
    parser.add_argument("--download-only", action="store_true")
    parser.add_argument("--list", action="store_true",
                        help="Validate and list the pinned recordings without network access")
    args = parser.parse_args()
    manifest = validate_manifest(json.loads(args.manifest.read_text(encoding="utf-8")))
    if args.list:
        for recording in manifest["recordings"]:
            print(f"{recording['id']}: {recording['license']} {recording['sha256']}\n{recording['url']}")
        return
    if not args.download_only and (not shutil.which("ffmpeg") or not shutil.which("ffprobe")):
        parser.error("Install ffmpeg and ffprobe first")
    cache = args.cache_dir or args.output_dir / "sources"
    sources = {}
    for recording in manifest["recordings"]:
        sources[recording["id"]] = fetch_recording(recording, cache)
        print(f"Verified {recording['id']}: {recording['sha256']}")
    if not args.download_only:
        print(f"Built {build_music(manifest, sources, args.output_dir)}")


if __name__ == "__main__":
    main()
