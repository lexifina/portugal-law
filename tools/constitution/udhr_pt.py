"""Adds the Universal Declaration of Human Rights in Portuguese, as published in the Diário da República, as a
reference text: Article 16(2) of the Constitution requires the constitutional and legal provisions on fundamental
rights to be read and interpreted in harmony with it.

    python -X utf8 tools/constitution/udhr_pt.py --repo DIR --src DIR [--dry-run]

What it does:

1. Reads the Portuguese text published by the Ministério Público's Departamento de Cooperação Judiciária e
   Relações Internacionais (SOURCE_URL; saved in --src, downloaded when missing). It is the text published in the
   Diário da República, I Série, n.º 57/78, of 9 March 1978, by notice of the Ministry of Foreign Affairs.
2. Extracts its text with pdftotext (poppler), drops the page numbers and the office's address footer, and writes
   international/universal-declaration-of-human-rights/: preamble.md (one line per recital), art-001.md ...
   art-030.md ("# Artigo N.º", then one line per numbered paragraph, the number as printed: "1 - ") and README.md.
3. Checks that there are 30 articles in order and that the files, read in order, hold exactly the source's text
   from "Preâmbulo" to the end of Article 30 (letters and digits), and prints "N/N match".
4. One commit on top of origin/main (git plumbing; the working tree is never checked out), authored by the General
   Assembly (resolution 217 A (III), 10 December 1948), dated 1970-01-01 (the earliest date git keeps; the true
   date is in the In-force trailer), Kind: reference; committer Lexifina <portugal-law@lexifina.com>, now (never
   earlier than main's last committer date). main is moved locally; nothing is pushed.
"""
import argparse
import hashlib
import os
import re
import subprocess
import sys
import time
import urllib.request

SOURCE_URL = ('https://dcjri.ministeriopublico.pt/sites/default/files/documentos/pdf/'
              'declaracao_universal_dos_direitos_do_homem.pdf')
DIR = 'international/universal-declaration-of-human-rights'


def git(repo, *a, inp=None, env=None):
    r = subprocess.run(['git', '-C', repo, *a], input=inp, capture_output=True, env=env)
    if r.returncode:
        sys.exit('git %s: %s' % (a[0], r.stderr.decode('utf-8', 'replace')))
    return r.stdout.decode('utf-8').strip()


def put(repo, tree, parts, obj, kind='100644 blob '):
    entries = {}
    if tree:
        for ln in git(repo, 'ls-tree', '-z', tree).split('\0'):
            if ln:
                meta, name = ln.split('\t', 1)
                entries[name] = meta
    if len(parts) == 1:
        entries[parts[0]] = kind + obj
    else:
        sub = entries.get(parts[0])
        entries[parts[0]] = '040000 tree ' + put(repo, sub.split()[2] if sub else None, parts[1:], obj, kind)
    data = ''.join('%s\t%s\0' % (m, n) for n, m in entries.items())
    return git(repo, 'mktree', '-z', '--missing', inp=data.encode('utf-8'))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--repo', required=True)
    ap.add_argument('--src', required=True)
    ap.add_argument('--dry-run', action='store_true')
    a = ap.parse_args()
    os.makedirs(a.src, exist_ok=True)
    pdf = os.path.join(a.src, 'dcjri-udhr-pt.pdf')
    if not os.path.exists(pdf):
        with urllib.request.urlopen(urllib.request.Request(SOURCE_URL, headers={'User-Agent': 'Mozilla/5.0'}),
                                    timeout=60) as r:
            open(pdf, 'wb').write(r.read())
    sha = hashlib.sha256(open(pdf, 'rb').read()).hexdigest()
    raw = subprocess.run(['pdftotext', '-enc', 'UTF-8', pdf, '-'], capture_output=True, check=True).stdout.decode('utf-8')
    lines = [l.strip() for l in raw.split('\n')]
    lines = [l for l in lines if l and not re.fullmatch(r'\d+', l) and not l.startswith('Rua do Vale de Pereiro')
             and '\f' not in l]
    text = re.sub(r'\s+', ' ', ' '.join(lines)).strip()
    start = text.index('Preâmbulo ')
    body = text[start:]
    parts = re.split(r'(ARTIGO \d+\.º) ', body)
    pre = parts[0][len('Preâmbulo '):].strip()
    recitals = [x.strip() for x in re.split(r' (?=Considerando |A Assembleia Geral |Proclama a presente)', pre)]
    files = {'preamble.md': '# Preâmbulo\n\n' + '\n\n'.join(recitals) + '\n'}
    nums = []
    for i in range(1, len(parts), 2):
        n = int(re.search(r'\d+', parts[i]).group())
        nums.append(n)
        paras = [x.strip() for x in re.split(r' (?=\d+ - )', parts[i + 1].strip())]
        files['art-%03d.md' % n] = '# Artigo %d.º\n\n' % n + '\n\n'.join(paras) + '\n'
    if nums != list(range(1, 31)):
        sys.exit('articles found: %s' % nums)
    norm = lambda s: re.sub(r'[\W_]+', '', s)
    written = ''.join(re.sub(r'^# ', '', files[k], flags=re.M).replace('Artigo', 'ARTIGO')
                      for k in ['preamble.md'] + ['art-%03d.md' % n for n in nums])
    ok = sum(1 for k in files if norm(re.sub(r'^# .*\n', '', files[k])) in norm(body))
    whole = norm(written) == norm(body)
    print('source sha256 %s; 30 articles; %d/%d files match; whole text equal: %s' % (sha, ok, len(files), whole))
    if ok != len(files) or not whole:
        sys.exit('check failed')
    files['README.md'] = (
        '# Declaração Universal dos Direitos Humanos\n\n'
        'Reference text named by the Constitution: Article 16(2) requires the constitutional and legal provisions '
        'on fundamental rights to be read and interpreted in harmony with the Universal Declaration of Human '
        'Rights. It is not a Portuguese statute.\n\n'
        'Adopted and proclaimed by the United Nations General Assembly, resolution 217 A (III), 10 December 1948. '
        'Portuguese text as published in the Diário da República, I Série, n.º 57/78, of 9 March 1978, by notice '
        'of the Ministry of Foreign Affairs, taken from the Ministério Público (Departamento de Cooperação '
        'Judiciária e Relações Internacionais): <%s> (sha256 %s). One file per article; preamble.md holds the '
        'recitals and the proclamation. Reproduce with tools/constitution/udhr_pt.py.\n' % (SOURCE_URL, sha))
    if a.dry_run:
        print(files['art-029.md'][:300])
        return
    repo = os.path.abspath(a.repo)
    head = git(repo, 'rev-parse', 'refs/remotes/origin/main')
    floor = int(git(repo, 'log', '-1', '--format=%ct', head))
    stamp = max(int(time.time()), floor + 1)
    ent = ''.join('100644 blob %s\t%s\0' % (git(repo, 'hash-object', '-w', '--stdin', inp=s.encode('utf-8')), k)
                  for k, s in files.items())
    tree = put(repo, git(repo, 'rev-parse', head + '^{tree}'), DIR.split('/'),
               git(repo, 'mktree', '-z', inp=ent.encode('utf-8')), '040000 tree ')
    me = open(os.path.abspath(__file__), encoding='utf-8').read()
    tree = put(repo, tree, ['tools', 'constitution', 'udhr_pt.py'],
               git(repo, 'hash-object', '-w', '--stdin', inp=me.encode('utf-8')))
    env = dict(os.environ, GIT_AUTHOR_NAME='United Nations General Assembly',
               GIT_AUTHOR_EMAIL='resolution-217-a-iii@un.org.invalid', GIT_AUTHOR_DATE='1970-01-01T12:00:00+00:00',
               GIT_COMMITTER_NAME='Lexifina', GIT_COMMITTER_EMAIL='portugal-law@lexifina.com',
               GIT_COMMITTER_DATE='%d +0000' % stamp)
    msg = ('Declaração Universal dos Direitos Humanos (reference text, Article 16(2))\n\n'
           'Kind: reference\nIn-force: 1948-12-10\n'
           'In-force-basis: adopted by General Assembly resolution 217 A (III) on 1948-12-10; published in Portugal '
           'in the Diário da República, I Série, n.º 57/78, 1978-03-09; author date clamped to 1970-01-01\n'
           'Source: %s\nSource-sha256: %s\n' % (SOURCE_URL, sha))
    c = git(repo, 'commit-tree', tree, '-p', head, '-F', '-', inp=msg.encode('utf-8'), env=env)
    git(repo, 'update-ref', 'refs/heads/main', c)
    print(c)


if __name__ == '__main__':
    main()
