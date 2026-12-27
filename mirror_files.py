"""Puts the released files that catalog.json points at into this repository, one tag per release (files-v1.2.3), so
the panel can get them from jsDelivr, which serves repository files but not release files, when GitHub is out of reach.
The tags stand apart from main: a normal clone of main does not grow. A release that has its tag already is skipped.
jsDelivr does not serve .exe files, so the panel itself is only on GitHub.
The panel's side is ModuleManager.MirrorUrl."""
import os
import re
import subprocess
import sys
import tempfile
import urllib.request

PROJ = os.path.dirname(os.path.abspath(__file__))


def released_files(catalog_text):
    """{'v1.2.3': {file name: address}} of every release file the catalog points at, but the .exe."""
    out = {}
    for url, tag, name in re.findall(r'"(https://github\.com/[^/"]+/[^/"]+/releases/download/([^/"]+)/([^/"]+))"', catalog_text):
        if not name.lower().endswith('.exe'):
            out.setdefault(tag, {})[name] = url
    return out


def git(*args, **kw):
    return subprocess.check_output(('git', '-c', 'core.autocrlf=false', '-c', 'user.name=github-actions[bot]', '-c',
                                    'user.email=41898282+github-actions[bot]@users.noreply.github.com') + args,
                                   cwd=PROJ, **kw).decode('utf-8').strip()


def main(catalog_path):
    with open(catalog_path, encoding='utf-8') as f:
        wanted = released_files(f.read())
    have = git('ls-remote', '--tags', 'origin')
    for tag, names in sorted(wanted.items()):
        ref = 'refs/tags/files-' + tag
        if any(line.endswith('\t' + ref) for line in have.splitlines()):
            continue
        with tempfile.TemporaryDirectory() as tmp:
            files = os.path.join(tmp, 'files')
            os.makedirs(files)
            for name, url in names.items():
                urllib.request.urlretrieve(url, os.path.join(files, name))
            env = dict(os.environ, GIT_INDEX_FILE=os.path.join(tmp, 'index'))
            git('--work-tree=' + files, 'add', '-A', '-f', files, env=env)
            commit = git('commit-tree', git('write-tree', env=env), '-m', 'Files of SimKit ' + tag)
            git('push', '-q', 'origin', '{}:{}'.format(commit, ref))
        print('{}: {} files'.format(ref, len(names)))


if __name__ == '__main__':
    main(sys.argv[1])
