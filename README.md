# iCE 聊天记录导出/导入工具

从 iCE（企业 IM）本地数据库导出聊天记录，导入到另一台电脑。

## 原理

iCE 的聊天记录存在 `%APPDATA%\iCE\iceDB\<工号>.db`，
是 NeDB 格式（JSON Lines），每行用 AES-128-CBC 加密。
密钥硬编码在客户端里（`scrypt("vue-electron-ice","salt",16)`），
所以可以在本地解密读取，**不需要联网、不需要登录**。

## 使用方法

### 1. 导出（在有聊天记录的电脑上）

```bash
pip install cryptography
python ice-export.py -o chat-backup.jsonl
```

输出一个 `chat-backup.jsonl` 文件（JSON Lines 格式，每行一条消息）。

### 2. 导入（在目标电脑上）

```bash
python ice-import.py chat-backup.jsonl
```

消息写入归档库 `ice_archive.db`，iCE 插件框架的搜索插件会自动索引。

### 3. 指定 iceDB 目录（可选）

如果 iCE 数据不在默认位置：

```bash
python ice-export.py --db "D:\path\to\iceDB" -o chat-backup.jsonl
```

## 文件说明

| 文件 | 说明 |
|---|---|
| `ice-export.py` | 导出脚本：读取 iceDB → 解密 → 输出 JSON Lines |
| `ice-import.py` | 导入脚本：读取 JSON Lines → 写入归档库（自动去重） |

## 依赖

- Python 3.10+
- `cryptography`（仅导出脚本需要：`pip install cryptography`）
- 导入脚本零依赖（只用标准库）

## 导出格式

JSON Lines，每行一个 JSON 对象：

```jsonl
{"_meta": {"version": 1, "exported_at": "...", "source_host": "...", "account": "..."}}
{"_type": "session", "session_id": "...", "title": "...", ...}
{"_type": "message", "msg_id": "...", "session_id": "...", "ts": ..., "sender_name": "...", "text": "...", ...}
```

## 注意

- 导出脚本只读取 iceDB，**不会修改任何 iCE 数据**
- 导入脚本按 `msg_id` 去重，重复导入不会产生重复消息
- 会话标题可能在导出时缺失（`_session.db` 格式待完善），但不影响消息内容
