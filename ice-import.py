#!/usr/bin/env python3
"""
ice-import.py —— iCE 聊天记录导入工具

在**目标电脑**上运行，读取 ice-export.py 导出的 JSON Lines 文件，
写入到搜索插件的归档库（ice_archive.db），搜索插件会自动索引。

用法：
    python ice-import.py ice-export.jsonl
    python ice-import.py ice-export.jsonl --db "D:\\path\\to\\ice_archive.db"

导入后搜索插件（iCE 插件框架）会在下一次增量刷新时自动索引新消息。
"""
from __future__ import annotations

import argparse
import json
import os
import sqlite3
import sys
import time
from pathlib import Path

BATCH = 500

SCHEMA = """
CREATE TABLE IF NOT EXISTS messages (
    msg_id      TEXT PRIMARY KEY,
    session_id  TEXT,
    session_title TEXT,
    ts          INTEGER,
    sender_id   TEXT,
    sender_name TEXT,
    sender_wn   TEXT,
    type        INTEGER,
    text        TEXT,
    filename    TEXT,
    source      TEXT,
    account     TEXT,
    updated_at  REAL
);
CREATE INDEX IF NOT EXISTS idx_msg_session ON messages(session_id);
CREATE INDEX IF NOT EXISTS idx_msg_ts      ON messages(ts);
CREATE TABLE IF NOT EXISTS sessions (
    session_id TEXT PRIMARY KEY,
    title      TEXT,
    first_ts   INTEGER,
    last_ts    INTEGER,
    msg_count  INTEGER
);
"""


def find_archive_db() -> Path:
    """找归档库路径。"""
    candidates = [
        Path(r'D:\大逆向时代\archive\ice_archive.db'),
        Path(os.environ.get('APPDATA', '')) / 'iCE' / 'plugin' / 'plugins' / 'search' / 'ice_archive.db',
        Path('ice_archive.db'),
    ]
    for c in candidates:
        if c.exists():
            return c
    # 默认创建在第一个候选位置
    candidates[0].parent.mkdir(parents=True, exist_ok=True)
    return candidates[0]


def main():
    ap = argparse.ArgumentParser(description='iCE 聊天记录导入')
    ap.add_argument('input', help='ice-export.py 导出的 JSON Lines 文件')
    ap.add_argument('--db', default=None, help='归档库路径（默认自动查找）')
    args = ap.parse_args()

    input_file = Path(args.input)
    if not input_file.exists():
        print(f'错误：文件不存在: {input_file}')
        sys.exit(1)

    db_path = Path(args.db) if args.db else find_archive_db()
    db_path.parent.mkdir(parents=True, exist_ok=True)

    print(f'iCE 聊天记录导入')
    print(f'  输入: {input_file}')
    print(f'  归档库: {db_path}')
    print()

    # 打开归档库
    conn = sqlite3.connect(str(db_path))
    conn.executescript(SCHEMA)

    # 读取现有 msg_id（去重）
    existing = {r[0] for r in conn.execute('SELECT msg_id FROM messages')}
    print(f'  已有 {len(existing)} 条消息')

    t0 = time.time()
    n_msg = 0
    n_sess = 0
    n_skip = 0
    msg_batch = []
    sess_batch = []
    meta = None

    with open(input_file, 'r', encoding='utf-8') as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                obj = json.loads(line)
            except json.JSONDecodeError:
                continue

            if '_meta' in obj:
                meta = obj['_meta']
                continue

            if obj.get('_type') == 'session':
                sess_batch.append((
                    obj['session_id'], obj.get('title', ''),
                    obj.get('first_ts', 0), obj.get('last_ts', 0),
                    obj.get('msg_count', 0),
                ))
                n_sess += 1
                if len(sess_batch) >= BATCH:
                    _upsert_sessions(conn, sess_batch)
                    sess_batch = []

            elif obj.get('_type') == 'message':
                mid = obj.get('msg_id', '')
                if not mid or mid in existing:
                    n_skip += 1
                    continue
                msg_batch.append((
                    mid, obj.get('session_id'), None,
                    obj.get('ts', 0), obj.get('sender_id'),
                    obj.get('sender_name'), obj.get('sender_wn'),
                    obj.get('type'), obj.get('text', ''),
                    obj.get('account'), obj.get('source', 'import'),
                ))
                existing.add(mid)
                n_msg += 1
                if len(msg_batch) >= BATCH:
                    _upsert_messages(conn, msg_batch)
                    msg_batch = []

    # 最后一批
    if msg_batch:
        _upsert_messages(conn, msg_batch)
    if sess_batch:
        _upsert_sessions(conn, sess_batch)

    conn.commit()

    # 统计
    total = conn.execute('SELECT COUNT(*) FROM messages').fetchone()[0]
    total_sess = conn.execute('SELECT COUNT(*) FROM sessions').fetchone()[0]
    conn.close()

    elapsed = time.time() - t0
    print(f'\n完成！')
    if meta:
        print(f'  来源: {meta.get("source_host", "?")} / {meta.get("account", "?")} / {meta.get("exported_at", "?")}')
    print(f'  新增消息: {n_msg} 条（跳过重复 {n_skip} 条）')
    print(f'  新增会话: {n_sess} 个')
    print(f'  归档库总计: {total} 条消息, {total_sess} 个会话')
    print(f'  耗时: {elapsed:.1f}s')
    print(f'\n搜索插件会在下一次增量刷新时自动索引新消息（约 30 秒）。')


def _upsert_messages(conn, rows):
    conn.executemany(
        '''INSERT INTO messages(msg_id,session_id,session_title,ts,sender_id,sender_name,
                                sender_wn,type,text,account,source)
           VALUES (?,?,?,?,?,?,?,?,?,?,?)
           ON CONFLICT(msg_id) DO NOTHING''', rows)
    conn.commit()


def _upsert_sessions(conn, rows):
    conn.executemany(
        '''INSERT INTO sessions(session_id,title,first_ts,last_ts,msg_count)
           VALUES (?,?,?,?,?)
           ON CONFLICT(session_id) DO UPDATE SET
             title=CASE WHEN excluded.title<>'' THEN excluded.title ELSE sessions.title END,
             last_ts=MAX(sessions.last_ts, excluded.last_ts),
             msg_count=MAX(sessions.msg_count, excluded.msg_count)''', rows)
    conn.commit()


if __name__ == '__main__':
    main()
