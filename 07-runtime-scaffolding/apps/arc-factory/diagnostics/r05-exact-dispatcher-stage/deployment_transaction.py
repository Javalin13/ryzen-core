"""Reversible file replacement primitive for the reviewed R05 host bundle.

Not an installer or service controller. Call only under a separately verified
exclusive maintenance window with all relevant runtime/source writers stopped.
The production wrapper and actual runtime authorization are not provided here.
A durable private journal contains original and candidate bytes; rollback can
be run after interruption, but never overwrites unknown drift.
"""
from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
import stat
import tempfile


@dataclass(frozen=True)
class Replacement:
    name: str
    target: Path
    candidate: Path
    old: str | None  # sha256:<hex>, git:<hex>, or None (must be absent)
    new: str         # sha256:<hex>


def fingerprint(raw, scheme):
    if scheme == 'sha256':
        return 'sha256:' + hashlib.sha256(raw).hexdigest()
    if scheme == 'git':
        return 'git:' + hashlib.sha1(b'blob '+str(len(raw)).encode()+b'\0'+raw).hexdigest()
    raise ValueError('unknown fingerprint scheme')


def matches(raw, expected):
    return raw is not None and expected is not None and fingerprint(raw, expected.split(':',1)[0]) == expected


def _regular(path):
    if not os.path.lexists(path):
        return None, None
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode):
        raise ValueError('nonregular target: '+path.name)
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd,'rb') as stream:
        actual = os.fstat(stream.fileno())
        if not stat.S_ISREG(actual.st_mode) or (actual.st_dev,actual.st_ino)!=(info.st_dev,info.st_ino):
            raise ValueError('target changed: '+path.name)
        return stream.read(), {'uid':actual.st_uid,'gid':actual.st_gid,'mode':stat.S_IMODE(actual.st_mode)}


def _sync_dir(path):
    fd = os.open(path,os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try: os.fsync(fd)
    finally: os.close(fd)


def _write_new(path, raw):
    with path.open('xb') as f:
        f.write(raw)
        f.flush()
        os.fsync(f.fileno())


def _private(journal):
    info=journal.lstat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid!=os.geteuid() or info.st_mode & 0o077:
        raise PermissionError('journal must be private and operator-owned')


def _target(path):
    path=Path(path)
    if not path.is_absolute() or path.parent.resolve()!=path.parent or not path.parent.is_dir():
        raise ValueError('target must have an existing canonical parent')
    return path


def prepare(entries, journal):
    """Persist all rollback bytes and exact manifest before any target change.

    journal must not already exist. Unknown originals, unapproved candidate bytes,
    symlinks or invalid syntax refuse the whole preparation.
    """
    journal=Path(journal)
    entries=tuple(entries)
    if not entries or len({e.name for e in entries})!=len(entries):
        raise ValueError('invalid replacement set')
    rows=[]
    for i,e in enumerate(entries):
        target=_target(e.target)
        before,meta=_regular(target)
        after,_=_regular(Path(e.candidate))
        if (e.old is None and before is not None) or (e.old is not None and not matches(before,e.old)):
            raise ValueError('unexpected original: '+e.name)
        if not e.new.startswith('sha256:') or not matches(after,e.new):
            raise ValueError('unexpected candidate: '+e.name)
        if before == after:
            raise ValueError('unchanged replacement: '+e.name)
        compile(after,target.name,'exec')
        newmeta=meta or {'uid':os.geteuid(),'gid':os.getegid(),'mode':0o644}
        rows.append(({'name':e.name,'target':str(target),'old':None if before is None else fingerprint(before,'sha256'),
                      'new':e.new,'old_meta':meta,'new_meta':newmeta,'index':i},before,after))
    if len({r[0]['target'] for r in rows})!=len(rows):
        raise ValueError('duplicate replacement target')
    journal.mkdir(mode=0o700)
    _private(journal)
    for row,before,after in rows:
        i=row['index']
        if before is not None:_write_new(journal/f'{i}.old',before)
        _write_new(journal/f'{i}.new',after)
    _write_new(journal/'manifest.json',json.dumps([r[0] for r in rows],sort_keys=True).encode())
    _sync_dir(journal)
    _sync_dir(journal.parent)
    return journal


def _load(journal):
    journal=Path(journal)
    _private(journal)
    manifest,_=_regular(journal/'manifest.json')
    if manifest is None:raise ValueError('incomplete journal; no apply authorized')
    rows=json.loads(manifest)
    if not isinstance(rows,list) or not rows:raise ValueError('invalid journal')
    result=[]
    targets=set()
    for i,r in enumerate(rows):
        path=_target(r['target'])
        if r['index']!=i or path in targets:raise ValueError('invalid journal targets')
        targets.add(path)
        old,_=_regular(journal/f'{i}.old')
        new,_=_regular(journal/f'{i}.new')
        if (r['old'] is None and old is not None) or (r['old'] is not None and not matches(old,r['old'])):
            raise ValueError('invalid backup bytes')
        if not matches(new,r['new']):raise ValueError('invalid candidate bytes')
        result.append((r,path,old,new))
    return result


def _classify(row,path):
    raw,meta=_regular(path)
    if row['old'] is None and raw is None:return 'old'
    if matches(raw,row['old']) and meta==row['old_meta']:return 'old'
    if matches(raw,row['new']) and meta==row['new_meta']:return 'new'
    raise ValueError('unknown target drift: '+row['name'])


def _replace(path,raw,meta):
    if raw is None:
        path.unlink()
        _sync_dir(path.parent)
        return
    fd,tmp=tempfile.mkstemp(prefix='.r05-replace-',dir=path.parent)
    try:
        with os.fdopen(fd,'wb') as f:
            os.fchown(f.fileno(),meta['uid'],meta['gid'])
            os.fchmod(f.fileno(),meta['mode'])
            f.write(raw)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp,path)
        _sync_dir(path.parent)
    finally:
        if os.path.lexists(tmp):os.unlink(tmp)


def inspect(journal):
    """Report exact old/new status; never infer that a runtime is quiescent."""
    return tuple((r['name'],_classify(r,p)) for r,p,_,_ in _load(journal))


def apply(journal, *, guard=None):
    """Apply only from all-old state. On interruption preserve journal for rollback.

    No resume/retry of partially applied installation. Caller must keep service
    stopped until all files and runtime import checks are qualified.
    """
    rows=_load(journal)
    if any(_classify(r,p)!='old' for r,p,_,_ in rows):
        raise ValueError('not all original; rollback before new application')
    for r,p,_,new in rows:
        if guard is not None and guard() is not True:raise RuntimeError('replacement guard refused')
        if _classify(r,p)!='old':raise ValueError('target moved before replacement')
        _replace(p,new,r['new_meta'])
        if _classify(r,p)!='new':raise RuntimeError('replacement readback differs')
    return inspect(journal)


def rollback(journal, *, guard=None):
    """Restore a known mixed/all-new state, preserving any unknown drift.

    Check every target first. Idempotent after success or process interruption.
    Never delete a file unless it was absent in the original manifest and its
    exact candidate bytes and metadata still match.
    """
    rows=_load(journal)
    for r,p,_,_ in rows:_classify(r,p)
    for r,p,old,_ in reversed(rows):
        state=_classify(r,p)
        if state=='new':
            if guard is not None and guard() is not True:raise RuntimeError('rollback guard refused')
            if _classify(r,p)!='new':raise ValueError('target moved before rollback')
            _replace(p,old,r['old_meta'])
            if _classify(r,p)!='old':raise RuntimeError('rollback readback differs')
    return inspect(journal)
