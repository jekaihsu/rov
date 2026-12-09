"""Assemble the theme film, timed narration, ducked music and a reframed social cut with ffmpeg."""

from __future__ import annotations

import argparse
import json
import math
import re
import shutil
import subprocess
import sys
import tempfile
import textwrap
import unicodedata
from pathlib import Path
from fractions import Fraction

if __package__ in (None, ''):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from tools.trailer.storyboard import load_storyboard

ROOT = Path(__file__).resolve().parent
LANGUAGES = ('zh-Hant', 'en', 'zh-Hans', 'ja')
DUCKING = {'threshold': 0.025, 'ratio': 8, 'attack': 20, 'release': 700, 'knee': 2.82843}
IDENTIFIER = re.compile(r'^[A-Za-z0-9][A-Za-z0-9_-]*$')

MAP_LABELS = {
    'zh-Hant': ('霧汀邦', '序岬國', '原創示意圖・非航海圖'),
    'en': ('Wuting', 'Sekava', 'Fictional schematic'),
    'zh-Hans': ('雾汀邦', '序岬国', '原创示意图・非航海图'),
    'ja': ('ウーティン邦', 'セカヴァ国', '架空の概略図'),
}


def number(value, label, minimum=0):
    """Reject NaN, infinity, booleans and out-of-range times before invoking ffmpeg."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f'{label}: expected a number')
    if not math.isfinite(value) or value < minimum:
        raise ValueError(f'{label}: expected a finite number >= {minimum}')
    return float(value)


def identifier(value):
    if not isinstance(value, str) or not IDENTIFIER.fullmatch(value):
        raise ValueError(f'Unsafe id: {value!r}')
    return value


def validate_timeline(data):
    if data.get('format') != 'rov-theme-1':
        raise ValueError('Expected rov-theme-1 timeline')
    duration = number(data.get('duration'), 'duration', 90)
    if duration > 120 or not data.get('shots'):
        raise ValueError('Film must be 90–120 seconds and contain shots')
    cursor = 0.0
    social_duration = 0.0
    ids = set()
    for shot in data['shots']:
        shot_id = identifier(shot.get('id'))
        if shot_id in ids:
            raise ValueError(f'Duplicate shot: {shot_id}')
        ids.add(shot_id)
        start = number(shot.get('start'), 'shot.start')
        length = number(shot.get('duration'), 'shot.duration', 0.001)
        if abs(start - cursor) > 0.0001:
            raise ValueError(f'{shot_id}: shots must be contiguous, expected start {cursor}')
        cursor += length
        for card in shot.get('cards', []):
            begin = number(card.get('start'), 'card.start')
            end = number(card.get('end'), 'card.end')
            if end <= begin or end > length:
                raise ValueError(f'{shot_id}: card outside shot')
            if set(card.get('text', {})) != set(LANGUAGES):
                raise ValueError(f'{shot_id}: cards need all four languages')
            if any(not isinstance(text, str) or not text.strip() for text in card['text'].values()):
                raise ValueError(f'{shot_id}: empty card')
        social = shot.get('social')
        if social:
            begin = number(social.get('start'), 'social.start')
            length_social = number(social.get('duration'), 'social.duration', 0.001)
            crop_x = number(social.get('crop_x'), 'social.crop_x')
            if begin + length_social > length or crop_x > 1:
                raise ValueError(f'{shot_id}: social interval or crop outside shot')
            social_duration += length_social
    if abs(cursor - duration) > 0.0001:
        raise ValueError('Timeline duration does not match its shots')
    if abs(social_duration - 30) > 0.0001:
        raise ValueError('Social selections must total exactly 30 seconds')
    return data


def load_timeline(path):
    path = Path(path)
    data = validate_timeline(json.loads(path.read_text(encoding='utf-8')))
    for shot in data['shots']:
        board_path = (path.parent / shot['storyboard']).resolve()
        if not board_path.is_relative_to(path.parent.resolve()):
            raise ValueError('Storyboard must be inside the timeline directory')
        board = load_storyboard(board_path)
        if len(board['shots']) != 1:
            raise ValueError(f'{board_path}: expected exactly one shot')
        recorded = board['shots'][0]
        if recorded['id'] != shot['id'] or recorded['duration'] != shot['duration']:
            raise ValueError(f'{board_path}: shot id/duration differ from timeline')
    return data


def validate_narration(data, duration):
    if data.get('format') != 'rov-theme-narration-1' or data.get('duration') != duration:
        raise ValueError('Narration format/duration does not match timeline')
    entries = data.get('entries', [])
    by_language = {language: [] for language in LANGUAGES}
    ids = set()
    for entry in entries:
        key = (identifier(entry.get('id')), entry.get('language'))
        if key in ids or key[1] not in LANGUAGES:
            raise ValueError(f'Duplicate id or unsupported language: {key}')
        ids.add(key)
        start = number(entry.get('start'), 'narration.start')
        end = number(entry.get('end'), 'narration.end')
        if end <= start or end > duration:
            raise ValueError(f'{key}: narration outside film')
        if not isinstance(entry.get('text'), str) or not entry['text'].strip() or not entry.get('tone'):
            raise ValueError(f'{key}: text and tone are required')
        by_language[key[1]].append(entry)
    reference = None
    for language, lines in by_language.items():
        lines.sort(key=lambda line: line['start'])
        if not lines:
            raise ValueError(f'Missing language: {language}')
        previous_end = 0.0
        for line in lines:
            if line['start'] < previous_end:
                raise ValueError(f'{language}: overlapping narration')
            previous_end = line['end']
        signature = [(line['id'], line['start'], line['end']) for line in lines]
        if reference is not None and signature != reference:
            raise ValueError('All languages must have matching ids and timing slots')
        reference = signature
    return by_language


def selections(timeline, social=False):
    result = []
    cursor = 0.0
    for shot in timeline['shots']:
        selection = shot.get('social') if social else {'start': 0, 'duration': shot['duration']}
        if not selection:
            continue
        result.append({'shot': shot, 'source_start': selection['start'], 'duration': selection['duration'],
                       'start': cursor, 'crop_x': selection.get('crop_x', 0.5)})
        cursor += selection['duration']
    return result


def selected_lines(lines, cuts):
    """Keep only complete spoken sentences in the social cut, never a severed phrase."""
    result = []
    for cut in cuts:
        begin = cut['shot']['start'] + cut['source_start']
        end = begin + cut['duration']
        for line in lines:
            if line['start'] >= begin and line['end'] <= end:
                result.append({**line, 'start': line['start'] - begin + cut['start'],
                               'end': line['end'] - begin + cut['start']})
    return result


def srt_time(seconds):
    milliseconds = round(seconds * 1000)
    hours, milliseconds = divmod(milliseconds, 3600000)
    minutes, milliseconds = divmod(milliseconds, 60000)
    seconds, milliseconds = divmod(milliseconds, 1000)
    return f'{hours:02d}:{minutes:02d}:{seconds:02d},{milliseconds:03d}'


def srt_text(lines):
    blocks = []
    for index, line in enumerate(lines, 1):
        blocks.append(f'{index}\n{srt_time(line["start"])} --> {srt_time(line["end"])}\n{line["text"]}\n')
    return '\n'.join(blocks)


def ducking_filter(parameters=None):
    values = {**DUCKING, **(parameters or {})}
    ranges = {'threshold': (0.00097563, 1), 'ratio': (1, 20), 'attack': (0.01, 2000),
              'release': (0.01, 9000), 'knee': (1, 8)}
    if set(values) != set(ranges):
        raise ValueError('Unknown sidechain parameter')
    for key, (minimum, maximum) in ranges.items():
        value = number(values[key], key, minimum)
        if value > maximum:
            raise ValueError(f'{key}: above ffmpeg limit {maximum}')
    options = ':'.join(f'{key}={value}' for key, value in values.items())
    return f'sidechaincompress={options}:makeup=1:link=average:detection=rms'


def crop_filter(width, height, crop_x):
    crop_x = number(crop_x, 'crop_x')
    if crop_x > 1:
        raise ValueError('crop_x must be a fraction of available horizontal travel')
    return (f'crop=w=ih*9/16:h=ih:x=(iw-ow)*{crop_x}:y=0,'
            f'scale={width}:{height}:flags=lanczos,setsar=1')


def wrap_card(text, columns):
    """Wrap CJK by display width; keep existing authored line breaks."""
    result = []
    for paragraph in text.splitlines():
        if all(unicodedata.east_asian_width(character) not in ('W', 'F') for character in paragraph):
            result.append(textwrap.fill(paragraph, width=columns, break_long_words=False, break_on_hyphens=False))
            continue
        line = ''
        used = 0
        for character in paragraph:
            width = 2 if unicodedata.east_asian_width(character) in ('W', 'F') else 1
            if used + width > columns and line:
                result.append(line.rstrip())
                line = ''
                used = 0
            line += character
            used += width
        result.append(line.rstrip())
    return '\n'.join(result)


def execute(command, cwd=None):
    result = subprocess.run(command, cwd=cwd, text=True, capture_output=True)
    if result.returncode:
        raise RuntimeError(f'{command[0]} failed:\n{result.stderr[-8000:]}')
    return result.stdout


def probe(path):
    return json.loads(execute(['ffprobe', '-v', 'error', '-show_streams', '-show_format', '-of', 'json', str(path)]))


def media_duration(path):
    return float(probe(path)['format']['duration'])


def validate_source_video(video, preview=False):
    """Do not silently upscale draft recordings into something labelled a production master."""
    if preview:
        return
    rate = Fraction(video.get('avg_frame_rate', video.get('r_frame_rate', '0/1')))
    if video['width'] < 1920 or video['height'] < 1080 or float(rate) < 59.999:
        raise ValueError('Production requires at least 1920x1080 at 60 fps. Rerecord or use --preview.')


def check_media(cuts, clips, lines, voice_dir, music, duration, preview=False):
    seen = set()
    for cut in cuts:
        shot_id = cut['shot']['id']
        if shot_id in seen:
            continue
        seen.add(shot_id)
        clip = clips / shot_id / f'{shot_id}.mp4'
        data = probe(clip)
        videos = [stream for stream in data['streams'] if stream['codec_type'] == 'video']
        if not videos or float(data['format']['duration']) + 0.03 < cut['shot']['duration']:
            raise ValueError(f'{clip}: missing video or shorter than storyboard')
        video = videos[0]
        validate_source_video(video, preview)
        ratio = video['width'] / video['height']
        if abs(ratio - 16 / 9) > 0.01:
            raise ValueError(f'{clip}: source must have 16:9 aspect ratio')
    check_voice(lines, voice_dir)
    if media_duration(music) + 0.03 < duration:
        raise ValueError('Music is shorter than the full film')


def check_voice(lines, voice_dir):
    for line in lines:
        voice = voice_dir / line['language'] / f'{line["id"]}.wav'
        length = media_duration(voice)
        if length > line['end'] - line['start'] + 0.01:
            raise ValueError(f'{voice}: {length:.3f}s exceeds slot; rerecord, do not cut off speech')


def fictional_map_filters(width, height, language, social, work):
    """Original three-island schematic; deliberately not based on any real coastline."""
    x = round(width * (0.06 if social else 0.60))
    y = round(height * (0.52 if social else 0.48))
    map_width = round(width * (0.88 if social else 0.36))
    map_height = round(height * (0.28 if social else 0.40))
    filters = [f'drawbox=x={x}:y={y}:w={map_width}:h={map_height}:color=0x062c3b@0.94:t=fill']
    for side in range(2):
        for island in range(3):
            left = x + round(map_width * (0.08 + side * 0.48 + island * 0.025))
            top = y + round(map_height * (0.29 + island * 0.15))
            island_width = round(map_width * (0.27 - island * 0.025))
            island_height = max(2, round(map_height * 0.055))
            filters.append(f'drawbox=x={left}:y={top}:w={island_width}:h={island_height}:'
                           'color=0x99b7af:t=fill')
    size = max(10, round(map_width * 0.046))
    for index, text in enumerate(MAP_LABELS[language]):
        name = f'map-label-{index}.txt'
        (work / name).write_text(text, encoding='utf-8')
        left = x + round(map_width * (0.08 if index != 1 else 0.56))
        top = y + round(map_height * (0.09 if index < 2 else 0.83))
        filters.append(f'drawtext=fontfile=font.ttf:textfile={name}:expansion=none:'
                       f'fontsize={size}:fontcolor=white:x={left}:y={top}')
    return filters


def render_video(cuts, clips, font, language, width, height, fps, social, work):
    shutil.copyfile(font, work / 'font.ttf')
    parts = []
    for index, cut in enumerate(cuts):
        shot = cut['shot']
        source = clips / shot['id'] / f'{shot["id"]}.mp4'
        filters = [f'trim=start={cut["source_start"]}:duration={cut["duration"]}', 'setpts=PTS-STARTPTS']
        if social:
            filters.append(crop_filter(width, height, cut['crop_x']))
        else:
            filters.append(f'scale={width}:{height}:flags=lanczos,setsar=1')
        filters.append(f'fps={fps}')
        if shot.get('overlay') == 'fictional-map':
            filters.extend(fictional_map_filters(width, height, language, social, work))
        # Cards are drawn AFTER cropping: portrait text remains inside its own safe area.
        for card_index, card in enumerate(shot.get('cards', [])):
            begin = max(0, card['start'] - cut['source_start'])
            end = min(cut['duration'], card['end'] - cut['source_start'])
            if end <= begin:
                continue
            name = f'card-{index}-{card_index}.txt'
            text = wrap_card(card['text'][language], 28 if social else 64)
            (work / name).write_text(text, encoding='utf-8')
            title = card.get('style') == 'title'
            scale = (0.072 if social else 0.065) if title else (0.049 if social else 0.027)
            size = round(width * scale)
            y_position = '(h-th)/2' if title else 'h*0.16'
            filters.append(f"drawtext=fontfile=font.ttf:textfile={name}:expansion=none:fontsize={size}:"
                           f"fontcolor=white:line_spacing={max(3, size // 4)}:box=1:boxcolor=black@0.70:"
                           f"boxborderw={max(4, size // 3)}:x=(w-tw)/2:y={y_position}:"
                           f"enable='gte(t,{begin})*lt(t,{end})'")
        if index == 0:
            filters.append('fade=t=in:st=0:d=0.5')
        if index == len(cuts) - 1:
            filters.append(f'fade=t=out:st={cut["duration"] - 0.5}:d=0.5')
        output = f'video-{index:02d}.mp4'
        execute(['ffmpeg', '-v', 'error', '-y', '-threads', '2', '-i', str(source), '-an', '-vf',
                 ','.join(filters), '-c:v', 'libx264', '-preset', 'medium', '-crf', '18', '-pix_fmt', 'yuv420p',
                 '-threads', '2', '-t', str(cut['duration']), output], cwd=work)
        parts.append(f"file '{output}'")
    (work / 'concat.txt').write_text('\n'.join(parts) + '\n', encoding='utf-8')
    execute(['ffmpeg', '-v', 'error', '-y', '-f', 'concat', '-safe', '1', '-i', 'concat.txt', '-c', 'copy',
             'video.mp4'], cwd=work)


def render_audio(cuts, lines, voice_dir, music, duration, work):
    """Construct voice and music independently, then feed voice into a real sidechain compressor."""
    command = ['ffmpeg', '-v', 'error', '-y', '-filter_complex_threads', '1', '-i', str(music)]
    graph = []
    music_labels = []
    if len(cuts) > 1:
        graph.append('[0:a]asplit=' + str(len(cuts)) + ''.join(f'[music{i}]' for i in range(len(cuts))))
    for index, cut in enumerate(cuts):
        source_label = f'music{index}' if len(cuts) > 1 else '0:a'
        begin = cut['shot']['start'] + cut['source_start']
        graph.append(f'[{source_label}]atrim=start={begin}:duration={cut["duration"]},asetpts=PTS-STARTPTS,'
                     f'aresample=48000,aformat=channel_layouts=stereo,'
                     f'afade=t=in:d=0.015,afade=t=out:st={cut["duration"] - 0.015}:d=0.015[m{index}]')
        music_labels.append(f'[m{index}]')
    graph.append(''.join(music_labels) + f'concat=n={len(cuts)}:v=0:a=1[musicbed]')
    labels = []
    for index, line in enumerate(lines, 1):
        command += ['-i', str(voice_dir / line['language'] / f'{line["id"]}.wav')]
        delay = round(line['start'] * 48000)
        graph.append(f'[{index}:a]aresample=48000,aformat=channel_layouts=stereo,asetpts=PTS-STARTPTS,'
                     f'adelay={delay}S:all=1[v{index}]')
        labels.append(f'[v{index}]')
    if labels:
        graph.append(''.join(labels) + f'amix=inputs={len(labels)}:normalize=0:dropout_transition=0,'
                     f'apad,atrim=duration={duration}[voice]')
    else:
        graph.append(f'anullsrc=r=48000:cl=stereo,atrim=duration={duration}[voice]')
    graph.append('[voice]asplit=2[sidechain][spoken]')
    graph.append(f'[musicbed][sidechain]{ducking_filter()}[ducked]')
    graph.append('[ducked][spoken]amix=inputs=2:normalize=0:dropout_transition=0,'
                 f'alimiter=limit=0.891251:level=0:latency=1,afade=t=in:d=0.3,'
                 f'afade=t=out:st={duration - 0.7}:d=0.7[audio]')
    (work / 'audio.ffgraph').write_text(';\n'.join(graph), encoding='utf-8')
    command += ['-filter_complex_script', 'audio.ffgraph', '-map', '[audio]', '-t', str(duration),
                '-ar', '48000', '-c:a', 'pcm_s24le', 'audio.wav']
    execute(command, cwd=work)


def render(timeline, by_language, args, social=False, social_narration=None):
    cuts = selections(timeline, social)
    lines = by_language[args.language]
    if social:
        lines = social_narration[args.language] if social_narration else selected_lines(lines, cuts)
    duration = sum(cut['duration'] for cut in cuts)
    if args.preview:
        width, height, fps = (360, 640, 10) if social else (640, 360, 10)
    else:
        width, height, fps = (1080, 1920, 60) if social else (1920, 1080, 60)
    suffix = '-social' if social else ''
    if args.preview:
        suffix += '-preview'
    target = args.output_dir / f'theme{suffix}-{args.language}.mp4'
    with tempfile.TemporaryDirectory(prefix='theme-', dir=args.output_dir) as temporary:
        work = Path(temporary)
        render_video(cuts, args.clips, args.font, args.language, width, height, fps, social, work)
        render_audio(cuts, lines, args.voice_dir, args.music, duration, work)
        execute(['ffmpeg', '-v', 'error', '-y', '-i', 'video.mp4', '-i', 'audio.wav', '-map', '0:v:0',
                 '-map', '1:a:0', '-c:v', 'copy', '-c:a', 'aac', '-b:a', '192k', '-t', str(duration),
                 '-movflags', '+faststart', str(target)], cwd=work)
    metadata = probe(target)
    video = next(stream for stream in metadata['streams'] if stream['codec_type'] == 'video')
    if (video['width'], video['height'], video['r_frame_rate']) != (width, height, f'{fps}/1'):
        raise RuntimeError('Unexpected output video format')
    if abs(float(metadata['format']['duration']) - duration) > 0.05:
        raise RuntimeError('Unexpected output duration')
    print(f'Wrote {target} ({width}x{height}, {fps} fps, {duration:g}s)')


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--timeline', type=Path, default=ROOT / 'theme_timeline.json')
    parser.add_argument('--narration', type=Path, default=ROOT / 'theme_narration.json')
    parser.add_argument('--clips', type=Path, default=Path('output/theme'))
    parser.add_argument('--voice-dir', type=Path, default=Path('output/theme-voice'))
    parser.add_argument('--music', type=Path, default=Path('output/theme-music/music.wav'))
    parser.add_argument('--font', type=Path, help='Local OFL CJK font file; see theme-film/music.md and CREDITS.md')
    parser.add_argument('--language', choices=LANGUAGES, default='zh-Hant')
    parser.add_argument('--output-dir', type=Path, default=Path('output/theme-edit'))
    parser.add_argument('--dry-run', action='store_true',
                        help='Validate manifests, write SRT and print plan; no media needed')
    parser.add_argument('--preview', action='store_true', help='Encode low-resolution 10 fps test outputs')
    args = parser.parse_args(argv)
    timeline = load_timeline(args.timeline)
    data = json.loads(args.narration.read_text(encoding='utf-8'))
    by_language = validate_narration(data, timeline['duration'])
    social_narration = None
    if data.get('social_entries'):
        social_narration = validate_narration(
            {'format': data['format'], 'duration': 30, 'entries': data['social_entries']}, 30)
    args.output_dir = args.output_dir.resolve()
    args.output_dir.mkdir(parents=True, exist_ok=True)
    for language in LANGUAGES:
        for social in (False, True):
            suffix = '-social' if social else ''
            lines = by_language[language]
            if social:
                lines = social_narration[language] if social_narration else selected_lines(
                    lines, selections(timeline, social))
            (args.output_dir / f'theme{suffix}-{language}.srt').write_text(srt_text(lines), encoding='utf-8')
    if args.dry_run:
        print(json.dumps({'duration': timeline['duration'], 'social_duration': 30, 'language': args.language,
                          'shots': [shot['id'] for shot in timeline['shots']], 'ducking': DUCKING,
                          'subtitles': str(args.output_dir)}, ensure_ascii=False, indent=2))
        return 0
    if not args.font or not args.font.is_file():
        parser.error('--font must name a local OFL CJK font; see CREDITS.md')
    for name in ('clips', 'voice_dir', 'music', 'font'):
        setattr(args, name, getattr(args, name).resolve())
    check_media(selections(timeline), args.clips, by_language[args.language], args.voice_dir,
                args.music, timeline['duration'], preview=args.preview)
    if social_narration:
        check_voice(social_narration[args.language], args.voice_dir)
    render(timeline, by_language, args)
    render(timeline, by_language, args, social=True, social_narration=social_narration)
    return 0


if __name__ == '__main__':
    try:
        raise SystemExit(main())
    except (ValueError, RuntimeError, OSError, KeyError) as error:
        print(f'Theme edit failed: {error}', file=sys.stderr)
        raise SystemExit(1)
