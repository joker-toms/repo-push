# -*- coding: utf-8 -*-
"""仓库推送的打包与核验。

它不直接推送（本机没有 git 凭据时命令行推不上去），只做两件最容易出错的事：
  1. pack  把一个目录打成「可推送清单」——每个文件的路径、大小、git blob 哈希、内容
  2. verify 拿线上清单（路径 → 哈希）和本地清单逐个比，0 差异才算推成功

用法：
  python repopush.py pack "/path/to/包" -o 推送包.json
  python repopush.py pack "/path/to/包" --max-mb 2 --with "*.zip"
  python repopush.py verify 推送包.json --remote-file 线上清单.json
  python repopush.py verify 推送包.json --remote "README.md=a1b2c3..." --remote "SKILL.md=d4e5f6..."
  python repopush.py selftest

退出码：0 一致 / 1 有差异或缺文件 / 2 用法或文件问题。

哈希口径：git blob 哈希 = sha1("blob <字节数>\\0" + 内容)，与 `git hash-object` 完全一致，
所以线上 GitHub 返回的 blob sha 可以直接拿来比，不用下载文件。
"""
import argparse
import fnmatch
import hashlib
import io
import json
import os
import shutil
import sys
import tempfile

# 不该进仓库的东西
SKIP_DIRS = {'.git', '.hg', '.svn', 'node_modules', '__pycache__', '.pytest_cache', '.mypy_cache',
             '.ruff_cache', '.venv', 'venv', 'env', '.idea', '.vscode', '.gradle',
             '_备份', '.sync_stage', 'dist', 'build', 'target'}
SKIP_NAMES = {'.DS_Store', 'Thumbs.db', 'desktop.ini', '.env', '.env.local', '推送包.json'}
SKIP_EXT = {'.pyc', '.log', '.tmp', '.bak', '.swp', '.lock'}
# 默认额外放行（技能包 zip 这类要推，别被当成临时物）
WITH_GLOB = ['*.zip']


def blob_sha(data):
    """复刻 git blob 哈希，与 git hash-object 逐字节一致。"""
    head = ('blob %d\0' % len(data)).encode('utf-8')
    h = hashlib.sha1()
    h.update(head)
    h.update(data)
    return h.hexdigest()


def _skip(name, rel, with_globs):
    low = name.lower()
    if low in {n.lower() for n in SKIP_NAMES}:
        return True
    if os.path.splitext(low)[1] in SKIP_EXT:
        if not any(fnmatch.fnmatch(low, g.lower()) for g in with_globs):
            return True
    return False


def collect(root, with_globs, max_mb):
    """返回 (清单, 跳过项)。清单按相对路径排序，内容一并带上。"""
    root = os.path.abspath(root)
    items, skipped = [], []
    for dirpath, dirs, files in os.walk(root):
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
        for fn in sorted(files):
            ap = os.path.join(dirpath, fn)
            rel = os.path.relpath(ap, root).replace(os.sep, '/')
            if _skip(fn, rel, with_globs):
                skipped.append((rel, '临时/忽略类型'))
                continue
            try:
                size = os.path.getsize(ap)
            except OSError as e:
                skipped.append((rel, '读不到大小：%s' % e))
                continue
            if size > max_mb * 1024 * 1024:
                skipped.append((rel, '超过 %.1f MB，接口推送不合适' % max_mb))
                continue
            try:
                with io.open(ap, 'rb') as f:
                    data = f.read()
            except OSError as e:
                skipped.append((rel, '读不到内容：%s' % e))
                continue
            try:
                text = data.decode('utf-8')
            except UnicodeDecodeError:
                skipped.append((rel, '不是 UTF-8 文本，二进制走别的通道'))
                continue
            items.append({'path': rel, 'size': size, 'sha': blob_sha(data), 'content': text})
    items.sort(key=lambda x: x['path'])
    return items, skipped


def cmd_pack(a):
    items, skipped = collect(a.dir, a.with_glob, a.max_mb)
    if not items:
        print('这个目录没有可推的文本文件：%s' % a.dir)
        return 1
    total = sum(i['size'] for i in items)
    out = {
        'root': os.path.abspath(a.dir),
        'count': len(items),
        'total_bytes': total,
        'files': items,
    }
    dst = a.out or os.path.join(os.path.abspath(a.dir), '推送包.json')
    with io.open(dst, 'w', encoding='utf-8', newline='\n') as f:
        json.dump(out, f, ensure_ascii=False, indent=2)
        f.write('\n')
    print('打包 %d 个文件 / %.1f KB → %s' % (len(items), total / 1024.0, dst))
    for i in items:
        print('  %-40s %8d B  %s' % (i['path'], i['size'], i['sha'][:12]))
    if skipped:
        print('跳过 %d 项：' % len(skipped))
        for rel, why in skipped:
            print('  - %s（%s）' % (rel, why))
    if total > 5 * 1024 * 1024:
        print('提醒：总量超过 5 MB，接口一次推建议拆批。')
    return 0


def load_remote(a):
    rem = {}
    if a.remote_file:
        with io.open(a.remote_file, encoding='utf-8') as f:
            data = json.load(f)
        if isinstance(data, dict):
            if 'files' in data and isinstance(data['files'], list):
                data = data['files']
            elif 'tree' in data and isinstance(data['tree'], list):
                data = data['tree']
            else:
                rem.update({str(k): str(v) for k, v in data.items()})
                data = None
        if isinstance(data, list):
            for e in data:
                if isinstance(e, dict) and e.get('path') and e.get('sha'):
                    rem[str(e['path'])] = str(e['sha'])
    for pair in a.remote or []:
        if '=' not in pair:
            print('--remote 要写成 路径=哈希：%s' % pair)
            return None
        p, s = pair.split('=', 1)
        rem[p.strip()] = s.strip()
    return rem


def cmd_verify(a):
    with io.open(a.pack, encoding='utf-8') as f:
        pack = json.load(f)
    rem = load_remote(a)
    if rem is None:
        return 2
    if not rem:
        print('没有线上清单可对：给 --remote-file 或 --remote')
        return 2
    local = {i['path']: i['sha'] for i in pack['files']}
    same, diff, missing = [], [], []
    for p, s in sorted(local.items()):
        r = rem.get(p)
        if r is None:
            missing.append(p)
        elif r == s:
            same.append(p)
        else:
            diff.append((p, s, r))
    extra = sorted(set(rem) - set(local))
    print('本地 %d 个文件，线上清单 %d 条' % (len(local), len(rem)))
    print('  一致   %d' % len(same))
    for p in same:
        print('  ✓ %-40s %s' % (p, local[p][:12]))
    if diff:
        print('  不一致 %d：' % len(diff))
        for p, ls, rs in diff:
            print('  ✗ %-40s 本地 %s / 线上 %s' % (p, ls[:12], rs[:12]))
    if missing:
        print('  线上缺 %d：' % len(missing))
        for p in missing:
            print('  ✗ %s（没推上去或路径不一致）' % p)
    if extra:
        print('  线上多 %d（本地没有，确认是不是遗留）：' % len(extra))
        for p in extra:
            print('  + %s' % p)
    ok = not diff and not missing and not extra
    print('\n结论：%s' % ('0 差异，推送完成' if ok else '有差异，不算推送完成'))
    return 0 if ok else 1


def selftest():
    tmp = tempfile.mkdtemp(prefix='repopush-')
    bad = 0
    cases = []
    try:
        os.makedirs(os.path.join(tmp, 'scripts'))
        os.makedirs(os.path.join(tmp, 'node_modules', 'x'))
        with io.open(os.path.join(tmp, 'README.md'), 'w', encoding='utf-8', newline='\n') as f:
            f.write('# 示例\n')
        with io.open(os.path.join(tmp, 'scripts', 'a.py'), 'w', encoding='utf-8', newline='\n') as f:
            f.write('print(1)\n')
        with io.open(os.path.join(tmp, 'node_modules', 'x', 'junk.js'), 'w', encoding='utf-8', newline='\n') as f:
            f.write('x\n')
        with io.open(os.path.join(tmp, 'debug.log'), 'w', encoding='utf-8', newline='\n') as f:
            f.write('log\n')
        with io.open(os.path.join(tmp, '包.zip'), 'wb') as f:
            f.write(b'PK\x03\x04')
        with io.open(os.path.join(tmp, 'blob.bin'), 'wb') as f:
            f.write(b'\xff\xfe\x00')

        items, skipped = collect(tmp, WITH_GLOB, 2)
        paths = [i['path'] for i in items]
        cases.append(('收文本文件', paths, ['README.md', 'scripts/a.py', '包.zip']))
        cases.append(('node_modules 不收', any('junk' in p for p in paths), False))
        cases.append(('日志不收', any(p.endswith('.log') for p in paths), False))
        cases.append(('zip 放行', any(p.endswith('.zip') for p in paths), True))
        cases.append(('二进制跳过', any(p.endswith('.bin') for p in paths), False))

        # 与 git hash-object 口径对齐（用标准已知值校验）
        cases.append(('blob 哈希口径', blob_sha(b'test content\n'), 'd670460b4b4aece5915caf5c68d12f560a9fe3e4'))

        # verify：一致 / 不一致 / 缺文件 / 多文件 四种
        pack = {'files': items}
        with io.open(os.path.join(tmp, 'pack.json'), 'w', encoding='utf-8') as f:
            json.dump(pack, f, ensure_ascii=False)
        rem_ok = {i['path']: i['sha'] for i in items}
        rem_bad = dict(rem_ok)
        rem_bad['README.md'] = 'deadbeef' * 5
        rem_missing = {k: v for k, v in rem_ok.items() if k != 'scripts/a.py'}
        rem_extra = dict(rem_ok)
        rem_extra['old.txt'] = 'ff' * 20
        for name, rem, want in (('一致', rem_ok, 0), ('哈希不符', rem_bad, 1),
                                ('缺文件', rem_missing, 1), ('线上多文件', rem_extra, 1)):
            rf = os.path.join(tmp, 'rem.json')
            with io.open(rf, 'w', encoding='utf-8') as f:
                json.dump(rem, f, ensure_ascii=False)
            ns = argparse.Namespace(pack=os.path.join(tmp, 'pack.json'), remote_file=rf, remote=[])
            got = cmd_verify(ns)
            cases.append(('verify %s' % name, got, want))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    for name, got, want in cases:
        okv = got == want
        if not okv:
            bad += 1
        print('  ' + ('✓' if okv else '✗') + ' ' + name + ('' if okv else '（得到 %r，期望 %r）' % (got, want)))
    print('\n仓库推送自测：%d 条 / %d 条未通过' % (len(cases), bad))
    return bad


def main():
    ap = argparse.ArgumentParser(description='推送打包与核验：打包 → 推 → 比哈希')
    sub = ap.add_subparsers(dest='cmd')

    p1 = sub.add_parser('pack', help='把目录打成可推送清单')
    p1.add_argument('dir')
    p1.add_argument('-o', '--out', default='')
    p1.add_argument('--max-mb', type=float, default=2.0, help='单文件上限，默认 2 MB')
    p1.add_argument('--with', dest='with_glob', action='append', default=list(WITH_GLOB),
                    help='额外放行的通配，例如 --with "*.zip"')

    p2 = sub.add_parser('verify', help='线上清单与本地清单逐个比哈希')
    p2.add_argument('pack')
    p2.add_argument('--remote-file', default='', help='线上清单 json（路径→哈希，或 [{path,sha}]）')
    p2.add_argument('--remote', action='append', default=[], help='路径=哈希，可重复')

    sub.add_parser('selftest', help='自测')

    a = ap.parse_args()
    if a.cmd == 'pack':
        return cmd_pack(a)
    if a.cmd == 'verify':
        return cmd_verify(a)
    if a.cmd == 'selftest':
        return 1 if selftest() else 0
    ap.print_help()
    return 2


if __name__ == '__main__':
    sys.exit(main())
