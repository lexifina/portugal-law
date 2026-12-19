"""Prints an act, or one provision of it, as it stood on a given day, from this repository's history.

    python tools/em_vigor.py 2000-01-01 constituicao 7              # artigo 7.º of the Constitution on 1 January 2000
    python tools/em_vigor.py 2020-01-01 constituicao                # the whole Constitution on 1 January 2020
    python tools/em_vigor.py 2015-01-01 codigo-do-trabalho 3        # artigo 3.º of the Código do Trabalho
    python tools/em_vigor.py 2015-01-01 codigo-do-trabalho 208-A    # artigo 208.º-A
    python tools/em_vigor.py 2015-01-01 codigo-do-trabalho lei-7-2009/7   # artigo 7.º of Lei n.º 7/2009 itself

Each commit carries the day its change took effect in an `In-force:` trailer (git cannot store dates before 1970, so
the trailer, not the commit date, is the source of truth). The text in force on a day is the last commit on or before
it. Changes published but not yet in force would be on the branch "futuro"; a date after today reads from there.
A commit whose In-force a later correction commit touching the same act fixes (Kind: correction, Supersedes: <that
commit>) is read on the correction's In-force day. An act moved to another folder after its commits (data/paths.json
"moved") is read under its old folder in the commits before the move. Standard library only.
"""
import datetime as dt
import re
import subprocess
import sys


def git(*args: str) -> str:
    return subprocess.run(['git', *args], capture_output=True, text=True, encoding='utf-8', check=True).stdout


def order(path: str) -> tuple:
    """The order of the act's files: the parts in their own folders (the act's own articles, for a code) first, then
    the preamble, the articles by number and the signatures."""
    parts = path.split('/')
    sub = '/'.join(parts[1:-1])
    name = parts[-1][:-3]
    if name == 'preambulo':
        k = (0, 0, '')
    elif name == 'assinatura':
        k = (3, 0, '')
    else:
        m = re.fullmatch(r'artigo-(\d+)(-[a-z]+)?', name)
        k = (1, int(m.group(1)), f'{len(m.group(2) or ""):02d}{m.group(2) or ""}') if m else (2, 0, name)
    return (0 if sub else 1, sub) + k


def file_for(act: str, key: str) -> str:
    """'7' -> artigo-007.md, '208-A' -> artigo-208-a.md, 'lei-7-2009/7' -> lei-7-2009/artigo-007.md; anything else is
    a file name ('preambulo', 'assinatura')."""
    sub, _, key = key.rpartition('/')
    m = re.fullmatch(r'(\d+)(?:\.?º)?(?:-?([A-Za-z]+))?', key)
    name = (f'artigo-{int(m.group(1)):03d}' + (f'-{m.group(2).lower()}' if m.group(2) else '')) if m else key
    name = name if name.endswith('.md') else f'{name}.md'
    return f'{sub}/{name}' if sub else name


def old_names(act: str) -> list[str]:
    """The folders `act` had before a later move listed in data/paths.json "moved" (folder then: folder now), e.g. a
    decision filed under a year its source mistyped. Its commits before the move hold it there."""
    try:
        import json
        moved = json.loads(git('show', 'main:data/paths.json')).get('moved', {})
    except (subprocess.CalledProcessError, ValueError):
        return []
    return [k for k, v in moved.items() if v == act]


def path_in(commit: str, names: list[str]) -> str:
    """The name of the act's folder in `commit`: the first of `names` that it holds."""
    for n in names:
        if git('ls-tree', '--name-only', commit, '--', n).strip():
            return n
    return names[0]


SPAN = re.compile(r'(?:(.*\S)\s+)?(\d{4}-\d{2}-\d{2})\.\.(\d{4}-\d{2}-\d{2})')
_OVERLAYS: list = []


def commit_on(day: str, act: str, names: list[str] | None = None) -> str:
    """The act's version on the day. A correction commit whose Corrects line closes its range (<from>..<to>) is no
    version of its own: it is kept in _OVERLAYS and its files are laid over the version on those days only
    (files_on), as tools/on.py and global-law's tools/law.py read it."""
    branch = 'futuro' if day > dt.date.today().isoformat() and git('branch', '--list', 'futuro').strip() else 'main'
    out = git('log', '--no-merges', '--format=%H%x09%(trailers:key=In-force,valueonly,separator=)%x09'
              '%(trailers:key=Kind,valueonly,separator=)%x09%(trailers:key=Supersedes,valueonly,separator=%x1f)%x09'
              '%(trailers:key=Corrects,valueonly,separator=%x1f)%x09%(trailers:key=Files,valueonly,separator=%x1f)',
              branch, '--', *(names or [act]))
    rows = [(line.split('\t') + ['', '', '', '', ''])[:6] for line in out.splitlines()]
    _OVERLAYS.clear()
    for h, d, kind, sup, cor, named in reversed(rows):  # oldest first
        if 'correction' in kind:
            for line in cor.split('\x1f'):
                m = SPAN.fullmatch(line.strip())
                if m:
                    # Files: one path per line, or (older corrections) "record.json, texto.md" under the act's folder
                    base = m.group(1) if m.group(1) and '/' in m.group(1) else act
                    files = [p.strip() for line_ in named.split('\x1f') for p in line_.split(',') if p.strip()]
                    files = [p if '/' in p else f'{base}/{p}' for p in files]
                    _OVERLAYS.append((h, m.group(2), m.group(3), files))
    closed = {o[0] for o in _OVERLAYS}
    rows = [r[:4] for r in rows if r[0] not in closed]
    # A correction commit (Kind: correction) that names a commit in Supersedes gives that commit's in-force day: its
    # own In-force was wrong. The newest such correction wins.
    fix: dict[str, str] = {}
    for h, d, kind, sup in rows:
        if 'correction' in kind and d.strip():
            for s in sup.split('\x1f'):
                if s.strip():
                    fix.setdefault(s.strip(), d.strip())
    for h, d, _, _ in rows:
        d = fix.get(h, d.strip())
        if d and d <= day:
            return h
    return ''


def files_on(day: str, act: str, commit: str | None) -> dict[str, str]:
    """{path: blob id} of the act's files on the day: the commit's, then each closed-range correction holding the day
    (oldest first): the files it names (Files:, else the .md files it changes under the act), or none where its tree
    lacks them."""
    def ls(c: str, *paths: str) -> dict[str, str]:
        out = {}
        for entry in git('-c', 'core.quotePath=false', 'ls-tree', '-r', c, '--', *paths).splitlines():
            meta, _, path = entry.partition('\t')
            out[path] = meta.split()[2]
        return out
    files = ls(commit, f'{act}/') if commit else {}
    for h, a, b, named in _OVERLAYS:
        if not a <= day <= b:
            continue
        if not named:
            raw = git('-c', 'core.quotePath=false', 'diff-tree', '-r', '--no-renames', '--no-commit-id', '--name-only',
                      f'{h}^', h, '--', f'{act}/').split()
            named = [p for p in raw if p.endswith('.md')]
        have = ls(h, *named) if named else {}
        for p in named:
            if p in have:
                files[p] = have[p]
            else:
                files.pop(p, None)
    return files


def main():
    sys.stdout.reconfigure(encoding='utf-8')
    if len(sys.argv) < 3:
        sys.exit(__doc__)
    day, act = sys.argv[1], sys.argv[2].strip('/')
    dt.date.fromisoformat(day)
    names = [act, *old_names(act)]
    commit = commit_on(day, act, names)
    if not commit and not any(a <= day <= b for _, a, b, _ in _OVERLAYS):
        sys.exit(f'{act} is not in the record on {day}.')
    act = path_in(commit, names) if commit else act  # where the act's folder was in that commit
    blobs = files_on(day, act, commit)
    if len(sys.argv) > 3:
        name = file_for(act, sys.argv[3])
        if f'{act}/{name}' not in blobs:
            sys.exit(f'{act}/{name} was not in the text on {day}.')
        sys.stdout.write(git('cat-file', 'blob', blobs[f'{act}/{name}']))
        return
    files = [f for f in blobs if f.endswith('.md') and not f.endswith('/README.md')]
    if not files:
        sys.exit(f'{act} is not in the record on {day}.')
    files = sorted(files, key=order)
    # One git cat-file --batch for the whole act, not one git show per file.
    data = subprocess.run(['git', 'cat-file', '--batch'], input=''.join(f'{blobs[f]}\n' for f in files).encode('utf-8'),
                          capture_output=True, check=True).stdout
    pos = 0
    for _ in files:
        nl = data.index(b'\n', pos)
        size = int(data[pos:nl].split()[2])
        sys.stdout.write(data[nl + 1:nl + 1 + size].decode('utf-8') + '\n')
        pos = nl + 1 + size + 1


if __name__ == '__main__':
    main()
