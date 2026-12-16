"""Build only the pinned, clean OmniFlow demo without environment files."""
import argparse
import os
from pathlib import Path
import subprocess
import tempfile

PIN = 'f39bd174c80c27d46e6905a50ed442d11470cec7'
ROOT = Path(__file__).resolve().parents[1]


def validate_checkout(path):
    path = Path(path).resolve()
    if any(p.name != '.env.example' for p in path.glob('.env*')):
        raise ValueError('Remove environment files from the disposable checkout')
    try:
        rev = subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=path, text=True, stderr=subprocess.DEVNULL).strip()
        status = subprocess.check_output(['git', 'status', '--porcelain', '--untracked-files=all'], cwd=path, text=True, stderr=subprocess.DEVNULL)
    except (OSError, subprocess.CalledProcessError):
        raise ValueError('Invalid demo checkout') from None
    if rev != PIN or status or not (path / 'node_modules/.bin/vite').is_file():
        raise ValueError('Demo checkout must be clean, pinned and have local Vite dependencies')
    return path


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('checkout', help='Path to the disposable pinned OmniFlow checkout')
    path = validate_checkout(parser.parse_args().checkout)
    output = ROOT / 'build/omniflow-synthetic-dist'
    with tempfile.TemporaryDirectory(prefix='omniflow-build-home-') as home:
        env = {'PATH':os.environ['PATH'], 'HOME':home, 'NODE_ENV':'production'}
        subprocess.run([str(path/'node_modules/.bin/vite'), 'build', '--outDir', str(output), '--emptyOutDir'], cwd=path, env=env, check=True)
    print('Prepared synthetic OmniFlow bundle from', PIN)


if __name__ == '__main__':
    main()
