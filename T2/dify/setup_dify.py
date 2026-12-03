#!/usr/bin/env python3
"""T2: この Mac の Dify に、流れ図（gopen_flow.yml）を取り込み、公開し、作業役が使う API の鍵を作る。

  python3 T2/dify/setup_dify.py

- Dify の管理者のアカウントは ~/dev/dify/admin_account.txt（email: / password: の 2行）から読む。画面にもリポジトリにも出さない
- 2回めからは、同じアプリに上書きで取り込む（アプリの番号は ~/.config/gopenkhmerdictionary/dify_app_id）
- 作業役が使う鍵は ~/.config/gopenkhmerdictionary/dify_app_key に置く（無ければ作る。リポジトリに入れない）
Python の標準ライブラリだけで動く。Dify は http://127.0.0.1:8880（EXPOSE_NGINX_PORT）。
"""
from __future__ import annotations

import base64
import http.cookiejar
import json
import os
import re
import sys
import urllib.error
import urllib.request
from pathlib import Path

BASE = os.environ.get('DIFY_URL', 'http://127.0.0.1:8880')
ACCOUNT = Path.home() / 'dev' / 'dify' / 'admin_account.txt'
CONF = Path.home() / '.config' / 'gopenkhmerdictionary'
YML = Path(__file__).resolve().parent / 'gopen_flow.yml'

jar = http.cookiejar.CookieJar()
opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))


def csrf() -> str:
    return next((c.value for c in jar if c.name.endswith('csrf_token')), '')


def call(method: str, path: str, body: dict | None = None) -> dict:
    req = urllib.request.Request(BASE + '/console/api' + path, json.dumps(body).encode('utf-8') if body is not None else None,
                                 {'Content-Type': 'application/json', 'X-CSRF-Token': csrf()}, method=method)
    try:
        with opener.open(req, timeout=60) as r:
            raw = r.read()
            return json.loads(raw) if raw else {}
    except urllib.error.HTTPError as e:
        sys.exit(f'{method} {path}: {e.code} {e.read()[:300].decode("utf-8", "replace")}')


def main() -> None:
    acct = ACCOUNT.read_text(encoding='utf-8')
    email = re.search(r'email:\s*(\S+)', acct).group(1)
    pw = re.search(r'password:\s*(.+)', acct).group(1).strip()
    call('POST', '/login', {'email': email, 'password': base64.b64encode(pw.encode()).decode(), 'remember_me': True})
    CONF.mkdir(parents=True, exist_ok=True)
    idf = CONF / 'dify_app_id'
    app_id = idf.read_text().strip() if idf.exists() else ''
    imp = call('POST', '/apps/imports', {'mode': 'yaml-content', 'yaml_content': YML.read_text(encoding='utf-8'), **({'app_id': app_id} if app_id else {})})
    if imp.get('status') == 'pending':
        imp = call('POST', f"/apps/imports/{imp['id']}/confirm", {})
    if imp.get('status') not in ('completed', 'completed-with-warnings'):
        sys.exit(f'取り込めませんでした: {imp}')
    app_id = imp['app_id']
    idf.write_text(app_id + '\n')
    call('POST', f'/apps/{app_id}/workflows/publish', {'marked_name': 'T2', 'marked_comment': 'gopen_flow.yml を取り込んだ版'})
    kf = CONF / 'dify_app_key'
    if not kf.exists():
        key = call('POST', f'/apps/{app_id}/api-keys', {})['token']
        kf.write_text(key + '\n')
        kf.chmod(0o600)
        print(f'作業役の鍵を作りました: {kf}')
    print(f'取り込んで公開しました: {BASE}/app/{app_id}/workflow（{imp.get("status")}）')


if __name__ == '__main__':
    main()
