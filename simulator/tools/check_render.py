"""Re-render a reference commit and the working tree together. See tools/render_check/README.md."""
import argparse
import asyncio
import hashlib
import importlib.metadata
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from contextlib import ExitStack
from datetime import datetime, timezone
from pathlib import Path
from zipfile import ZipFile

from playwright.async_api import async_playwright

from _browser import launch_headless, timeout
from render_check.browser import CONFIG, HERE, VIEWS, Viewer, measure, serve
from render_check.report import compare, summarize, visual_change, write_json, write_table

SIM = HERE.parents[1]
BASELINE = SIM / 'tests' / 'render_baselines'
OUTPUT = SIM / 'output' / 'render-check'
TREES = ['simulator/viewer', 'simulator/qysim', 'simulator/campaign']


def git(*args):
    return subprocess.check_output(['git', *args], cwd=SIM.parent, text=True).strip()


def extract(ref, temp):
    archive = temp / 'reference.zip'
    git('archive', '--format=zip', '-0', '-o', str(archive), ref, '--', *TREES)
    with ZipFile(archive) as source:
        source.extractall(temp)
    return temp / 'simulator'


def replay_key(root):
    """Reuse the same inputs across viewer-only edits. Include untracked simulator sources."""
    source = hashlib.sha256((HERE / 'replay.py').read_bytes())
    source.update(json.dumps([CONFIG['seed'], CONFIG['ticks'], sys.version]).encode())
    for dependency in ('numpy', 'numba'):
        try:
            source.update(importlib.metadata.version(dependency).encode())
        except importlib.metadata.PackageNotFoundError:
            source.update(b'unavailable')
    for folder in ('qysim', 'campaign'):
        for path in sorted((root / folder).rglob('*')):
            if path.is_file() and '__pycache__' not in path.parts:
                source.update(path.relative_to(root).as_posix().encode())
                source.update(hashlib.sha256(path.read_bytes()).digest())
    return source.hexdigest()


def recordings(root, sites, refresh=False):
    cache = OUTPUT / 'cache' / replay_key(root)
    cache.mkdir(parents=True, exist_ok=True)
    missing = [k for k in sites if refresh or not (cache / f'{k}.json').exists()]
    if missing:
        print(f'Preparing {len(missing)} simulator snapshots ({root})', flush=True)
        subprocess.run([sys.executable, str(HERE / 'replay.py'), str(cache)], cwd=root, check=True,
                       input=json.dumps(dict(CONFIG, sites=missing)), text=True,
                       env=dict(os.environ, PYTHONHASHSEED='0'))
    return cache


async def run_pair(urls, output, metadata, sites, baseline):
    rows = []
    async with async_playwright() as playwright:
        browsers = await asyncio.gather(launch_headless(playwright), launch_headless(playwright))
        metadata['chromium'] = browsers[0].version
        options = dict(viewport={'width': 960, 'height': 540}, device_scale_factor=1, locale='zh-TW', timezone_id='UTC')
        contexts = await asyncio.gather(*(b.new_context(**options) for b in browsers))
        for context in contexts:
            context.set_default_timeout(timeout(90000))
        # Allow extra time for longer measurement batches on software renderers.
        extra_frames = metadata['runs'] * metadata['frames'] - 3
        deadline = timeout(180000 + extra_frames * 10000) / 1000
        viewers = []
        metadata['checkpoints'] = {}
        try:
            for index, site in enumerate(sites):
                metadata['active'] = site
                print(f'[{index + 1}/{len(sites)}] Loading {site}', flush=True)
                pages = await asyncio.gather(*(context.new_page() for context in contexts))
                viewers = list(map(Viewer, pages))
                task = measure(viewers, urls, site, output, metadata['runs'], metadata['frames'])
                pair = await asyncio.wait_for(task, deadline)
                await asyncio.gather(*(page.close() for page in pages))
                metadata['checkpoints'][site] = dict(zip(('before', 'after'), pair))
                if index == 0 and 'baseline' in metadata:
                    saved = metadata['baseline']
                    if saved['chromium'] != metadata['chromium'] or saved['device'] != pair[0]['device']:
                        print('Browser or GPU differs from the baseline. Check drift/ and report.json.',
                              file=sys.stderr)
                row = compare(site, pair, output, baseline)
                row['visual_change'] = visual_change(row, metadata['strict'])
                rows.append(row)
                if row['errors_before'] or row['errors_after']:
                    for result in pair:
                        for message in result['errors']:
                            print(message, file=sys.stderr)
                write_json(output / 'report.json', metadata)
                write_table(output / 'summary.csv', rows)
                print(f"{index + 1}/{len(sites)} {site}: {row['diff_pixels']} px vs baseline, "
                      f"{row['pair_pixels']} px A/B, {row['ms_before']} -> {row['ms_after']} ms, "
                      f"errors {row['errors_before']}/{row['errors_after']}", flush=True)
            metadata.pop('active')
        except Exception as exc:
            metadata['failure'] = repr(exc)
            metadata['errors'] = [v.errors for v in viewers]
            raise
        finally:
            write_json(output / 'report.json', metadata)
            await asyncio.gather(*(b.close() for b in browsers))
    return rows


def record(output, metadata):
    # Install only a complete set after both sides have rendered successfully.
    manifest = {key: metadata[key] for key in ('before', 'chromium', 'config', 'views')}
    manifest['device'] = metadata['checkpoints'][next(iter(VIEWS))]['before']['device']
    manifest['metrics'] = {site: summarize(pair['before']['runs'])
                           for site, pair in metadata['checkpoints'].items()}
    BASELINE.mkdir(parents=True, exist_ok=True)
    for site in VIEWS:
        shutil.copyfile(output / 'before' / f'{site}.png', BASELINE / f'{site}.png')
    write_json(BASELINE / 'manifest.json', manifest)


def parse_args():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--before', help='Git revision to run alongside the working tree (default: saved revision)')
    parser.add_argument('--only', nargs='+', choices=list(VIEWS), metavar='SITE', help='subset of checkpoints')
    parser.add_argument('--runs', type=int, default=3, help='paired measurement rounds (minimum 3)')
    parser.add_argument('--frames', type=int, default=1, help='timed renders per round')
    parser.add_argument('--strict', action='store_true', help='fail on any changed pixel')
    parser.add_argument('--watch', action='store_true', help='repeat after viewer, qysim or campaign edits')
    parser.add_argument('--record', action='store_true', help='replace all baselines from a clean HEAD')
    args = parser.parse_args()
    if args.runs < 3 or args.frames < 1:
        parser.error('Require --runs >= 3 and --frames >= 1')
    if args.record and (args.before or args.only or args.watch):
        parser.error('--record always uses the complete set at HEAD and cannot be watched')
    return args


def run(args):
    dirty = git('status', '--porcelain', '--untracked-files=all', '--', *TREES)
    head = git('rev-parse', 'HEAD')
    if args.record:
        if dirty:
            sys.exit('Commit viewer, qysim and campaign changes before recording a baseline.')
        ref = head
    else:
        if not (BASELINE / 'manifest.json').is_file():
            sys.exit(f'Missing baseline in {BASELINE}. Restore it or run with --record.')
        manifest = json.loads((BASELINE / 'manifest.json').read_text(encoding='utf-8'))
        if CONFIG != manifest['config'] or VIEWS != manifest['views']:
            sys.exit('Checkpoint definitions differ from the baseline. Review before using --record.')
        revision = args.before or manifest['before']
        try:
            ref = git('rev-parse', '--verify', '--end-of-options', revision + '^{commit}')
        except subprocess.CalledProcessError:
            sys.exit(f'Missing reference commit {revision}. Fetch its history or pass --before REF.')
    sites = [site for site in VIEWS if not args.only or site in args.only]
    metadata = dict(before=ref, after=head, working_tree_changes=dirty.splitlines(), config=CONFIG,
                    views=VIEWS, runs=args.runs, frames=args.frames, strict=args.strict)
    if not args.record:
        metadata['baseline'] = {key: manifest[key] for key in ('before', 'chromium', 'device')}
    output = OUTPUT / datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S.%fZ')
    print(f'{ref[:12]} vs working tree at {head[:12]}\n{output}', flush=True)
    for folder in ('before', 'after', 'diff', 'pair', 'drift'):
        (output / folder).mkdir(parents=True)
    baseline = output / 'before' if args.record else BASELINE
    with tempfile.TemporaryDirectory(dir=OUTPUT) as tmp, ExitStack() as stack:
        temp = Path(tmp)
        before = extract(ref, temp)
        new = recordings(SIM, sites, refresh=args.record)
        old = recordings(before, sites)
        urls = [stack.enter_context(serve(before / 'viewer', old)), stack.enter_context(serve(SIM / 'viewer', new))]
        rows = asyncio.run(run_pair(urls, output, metadata, sites, baseline))
    print(f"Results: {output / 'summary.csv'}")
    if any(row['errors_before'] or row['errors_after'] for row in rows):
        return 2
    if any(row['visual_change'] for row in rows):
        return 1
    if args.record:
        record(output, metadata)
    return 0


def source_stamp():
    """Notice additions and deletions too. Ignore generated files such as Numba caches."""
    names = git('ls-files', '--cached', '--others', '--exclude-standard', '-z', '--', *TREES)
    stamp = {}
    for name in names.split('\0'):
        if not name:
            continue
        try:
            stat = (SIM.parent / name).stat()
        except FileNotFoundError:
            continue
        stamp[name] = stat.st_mtime_ns, stat.st_size
    return stamp


def main():
    args = parse_args()
    if not args.watch:
        return run(args)
    # Compare to the state at launch so saves during a long run trigger another pass.
    try:
        while True:
            start = source_stamp()
            try:
                status = run(args)
                print(f'Check exited with code {status}.', flush=True)
            except Exception as exc:
                print(f'Check failed: {exc}', file=sys.stderr)
            print('Watching viewer, qysim and campaign (Ctrl+C to stop).', flush=True)
            while source_stamp() == start:
                time.sleep(2)
    except KeyboardInterrupt:
        return 130


if __name__ == '__main__':
    sys.exit(main())
