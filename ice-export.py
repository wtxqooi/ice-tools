#!/usr/bin/env python3
"""
ice-export.py —— iCE 聊天记录导出工具

在**有聊天记录的电脑**上运行，读取 iCE 本地数据库，解密并导出为 JSON Lines 文件。
导出的文件可以拷到另一台电脑上用 ice-import.py 导入。

用法：
    pip install cryptography
    python ice-export.py                    # 导出到 ./ice-export.jsonl
    python ice-export.py -o D:\\backup\\chat.jsonl
    python ice-export.py --db "D:\\path\\to\\iceDB"   # 指定 iceDB 目录

数据源：%APPDATA%\\iCE\\iceDB\\*.db（NeDB 加密格式）
"""
from __future__ import annotations

import argparse
import base64
import json
import os
import platform
import sqlite3
import sys
import time
from pathlib import Path

# iCE 的加密参数（逆向结论）
SCRYPT_PASSWORD = 'vue-electron-ice'
SCRYPT_SALT = 'salt'
AES_KEY = bytes.fromhex('f3f24e70151f31d1837e92cdc9899010')


def ice_db_dir() -> Path:
    base = os.environ.get('APPDATA') or str(Path.home())
    return Path(base) / 'iCE' / 'iceDB'


def try_decrypt(line: str) -> dict | None:
    """解一行 NeDB 密文块。"""
    try:
        raw = base64.b64decode(line)
        if len(raw) < 32:
            return None
        iv, ct = raw[:16], raw[16:]
        from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
        d = Cipher(algorithms.AES(AES_KEY), modes.CBC(iv)).decryptor()
        pt = d.update(ct) + d.finalize()
        pad = pt[-1]
        if 1 <= pad <= 16:
            pt = pt[:-pad]
        obj = json.loads(pt.decode('utf-8'))
        return obj if isinstance(obj, dict) else None
    except Exception:
        return None


def read_nedb(db_file: Path) -> list[dict]:
    """读取一个 NeDB 文件，返回解密后的记录列表。"""
    records = []
    with open(db_file, 'r', encoding='utf-8', errors='replace') as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            obj = try_decrypt(line)
            if obj and '$' not in obj:
                records.append(obj)
    return records


def export_messages(db_dir: Path, out, account: str):
    """导出消息记录。"""
    count = 0
    for db_file in sorted(db_dir.glob('*.db')):
        name = db_file.name
        if name.endswith('_session.db') or name.endswith('_members.db'):
            continue
        print(f'  读取 {name} ...', end=' ', flush=True)
        records = read_nedb(db_file)
        n = 0
        for obj in records:
            mid = str(obj.get('id') or '')
            if not mid:
                continue
            if 'text' not in obj and 'pictures' not in obj and 'files' not in obj:
                continue
            ts = obj.get('timestamp')
            try:
                ts = int(float(ts))
            except Exception:
                ts = 0
            sender = obj.get('sender') or {}
            fname = obj.get('fileName')
            if not fname:
                fl = obj.get('files')
                if isinstance(fl, list) and fl and isinstance(fl[0], dict):
                    fname = fl[0].get('file_name') or fl[0].get('name')
            msg = {
                '_type': 'message',
                'msg_id': mid,
                'session_id': obj.get('linkId'),
                'ts': ts,
                'sender_id': str(obj.get('senderId')) if obj.get('senderId') is not None else None,
                'sender_name': obj.get('senderName') or sender.get('name'),
                'sender_wn': sender.get('employee_number') or sender.get('work_number'),
                'type': obj.get('type'),
                'text': obj.get('text') or '',
                'filename': fname,
                'account': account,
                'source': 'icedb:' + platform.node(),
            }
            out.write(json.dumps(msg, ensure_ascii=False) + '\n')
            n += 1
        count += n
        print(f'{n} 条')
    return count


def export_sessions(db_dir: Path, out):
    """导出会话信息（从 _session.db）。"""
    count = 0
    for db_file in sorted(db_dir.glob('*_session.db')):
        print(f'  读取 {db_file.name} ...', end=' ', flush=True)
        records = read_nedb(db_file)
        n = 0
        for obj in records:
            sid = obj.get('link_id') or obj.get('id')
            if not sid:
                continue
            sess = {
                '_type': 'session',
                'session_id': str(sid),
                'title': obj.get('title') or obj.get('name') or '',
                'first_ts': obj.get('first_ts') or 0,
                'last_ts': obj.get('timestamp') or obj.get('last_ts') or 0,
                'msg_count': obj.get('msg_count') or obj.get('count') or 0,
            }
            out.write(json.dumps(sess, ensure_ascii=False) + '\n')
            n += 1
        count += n
        print(f'{n} 条')
    return count


def main():
    ap = argparse.ArgumentParser(description='iCE 聊天记录导出')
    ap.add_argument('-o', '--output', default='ice-export.jsonl',
                    help='输出文件路径（默认 ice-export.jsonl）')
    ap.add_argument('--db', default=None,
                    help='iceDB 目录（默认 %%APPDATA%%\\iCE\\iceDB）')
    args = ap.parse_args()

    db_dir = Path(args.db) if args.db else ice_db_dir()
    if not db_dir.exists():
        print(f'错误：iceDB 目录不存在: {db_dir}')
        print('请确认 iCE 已在本机登录过，或用 --db 指定正确路径')
        sys.exit(1)

    # 找工号（从文件名推断）
    accounts = [f.stem for f in db_dir.glob('*.db')
                if not f.name.endswith('_session.db') and not f.name.endswith('_members.db')]
    account = accounts[0] if accounts else 'unknown'

    print(f'iCE 聊天记录导出')
    print(f'  数据源: {db_dir}')
    print(f'  工号: {account}')
    print(f'  输出: {args.output}')
    print()

    t0 = time.time()
    with open(args.output, 'w', encoding='utf-8') as out:
        # 文件头
        header = {
            '_meta': {
                'version': 1,
                'exported_at': time.strftime('%Y-%m-%d %H:%M:%S'),
                'source_host': platform.node(),
                'account': account,
            }
        }
        out.write(json.dumps(header, ensure_ascii=False) + '\n')

        print('[1/2] 导出会话信息')
        ns = export_sessions(db_dir, out)
        print(f'  合计 {ns} 个会话\n')

        print('[2/2] 导出消息记录')
        nm = export_messages(db_dir, out, account)
        print(f'  合计 {nm} 条消息\n')

    elapsed = time.time() - t0
    size = Path(args.output).stat().st_size
    print(f'完成！{args.output}')
    print(f'  {ns} 个会话, {nm} 条消息, {size / 1024 / 1024:.1f} MB, {elapsed:.1f}s')
    print(f'\n把 {args.output} 拷到目标电脑，用 ice-import.py 导入。')


if __name__ == '__main__':
    main()
