#!/usr/bin/env python3
"""wakust.com の自分の記事を「現在の日時で再投稿する」で毎日上げ直すスクリプト。

サイトのルール: 1カテゴリー1日4記事まで（再投稿で上げる分も含む）。
送信前にサイト自身の上限チェック (post_limit_check) を呼び、'ok' のときだけ再投稿する。

環境変数:
  WAKUST_EMAIL, WAKUST_PASSWORD  ログイン情報（必須）
  WAKUST_DEVICE_ID               任意。36桁の16進。固定すると毎回同じ端末として扱われる
使い方:
  python3 wakust_repost.py             # 公開中の全記事を再投稿
  python3 wakust_repost.py --dry-run   # 何をするかだけ表示（送信しない）
  python3 wakust_repost.py --ids 1926129,1926125
  python3 wakust_repost.py --exclude 1737688
"""
import argparse
import datetime as dt
import html
import os
import re
import secrets
import sys
import time
import urllib.parse

import requests
from bs4 import BeautifulSoup

BASE = "https://wakust.com"
LOGIN_API = BASE + "/wp-content/themes/wakust/user_edit/login_mypage.php"
AJAX = BASE + "/wp-content/themes/wakust/ajax_user_edit.php"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/130.0 Safari/537.36")
JST = dt.timezone(dt.timedelta(hours=9))
STATUS = {"0": "公開", "1": "非公開", "5": "下書き"}


def log(*a):
    print(dt.datetime.now(JST).strftime("%Y-%m-%d %H:%M:%S"), *a, flush=True)


def login(email, password, device_id):
    s = requests.Session()
    s.headers.update({
        "User-Agent": UA,
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "ja,en-US;q=0.8,en;q=0.6",
    })
    s.cookies.set("device_id_v2", device_id, domain="wakust.com", path="/")
    m = None
    for attempt in range(3):
        if attempt:
            time.sleep(20)
        r = s.get(BASE + "/login/", timeout=30)
        m = re.search(r'name="login_csrf_token" value="([^"]+)"', r.text)
        if m:
            break
        title = re.search(r"<title>(.*?)</title>", r.text, re.S)
        log(f"ログインページ取得失敗 (試行{attempt + 1}/3): HTTP {r.status_code}, "
            f"server={r.headers.get('server')}, title={title.group(1).strip()[:80] if title else None}, "
            f"本文先頭={re.sub(chr(92) + 's+', ' ', r.text[:300])!r}")
    if not m:
        raise SystemExit("ログインページを取得できません（アクセス元がブロックされている可能性）")
    r = s.post(LOGIN_API, timeout=30, headers={
        "X-Requested-With": "XMLHttpRequest", "Referer": BASE + "/login/"},
        data={"login_email": email,
              "login_password": urllib.parse.quote(password, safe=""),
              "login_ck": 1, "login_csrf_token": m.group(1), "device_id": device_id})
    res = r.text.strip()
    if res == "twofactor":
        raise SystemExit("二段階認証(メールコード)を要求されました。自動ログインできません。")
    if res != "loginok":
        raise SystemExit(f"ログイン失敗: HTTP {r.status_code} {res[:200]}")
    return s


def edit_form(s, post_id):
    """編集ページを取得し、ブラウザが送るのと同じフォーム項目を (name, value) のリストで返す。"""
    page = s.get(f"{BASE}/mypage/?post_edit={post_id}", timeout=30).text
    a = page.find('id="post_edit"')
    if a < 0:
        raise RuntimeError("編集フォームが見つからない")
    a = page.rfind("<form", 0, a)
    b = page.find("</form>", a)  # ブラウザ同様、最初の </form> でフォームが閉じる
    form = BeautifulSoup(page[a:b], "html.parser")
    action = form.find("form")["action"]
    fields = []
    for el in form.find_all(["input", "textarea", "select"]):
        name = el.get("name")
        if not name or el.has_attr("disabled"):
            continue
        if el.name == "textarea":
            # bs4 が実体参照を復元済み。ブラウザ同様に改行を CRLF に揃えて送る
            v = (el.string or "").replace("\r\n", "\n").replace("\n", "\r\n")
            fields.append((name, v))
        elif el.name == "select":
            opt = el.find("option", selected=True) or el.find("option")
            fields.append((name, opt.get("value", opt.text) if opt else ""))
        else:
            typ = (el.get("type") or "text").lower()
            if typ in ("checkbox", "radio") and not el.has_attr("checked"):
                continue
            if typ in ("button", "submit", "image", "reset"):
                continue
            if typ == "file":
                fields.append((name, ("", b"", "application/octet-stream")))
                continue
            fields.append((name, el.get("value", "on" if typ == "checkbox" else "")))
    return action, fields


def get(fields, name):
    return next((v for k, v in fields if k == name), None)


def list_post_ids(s):
    t = s.get(BASE + "/mypage/?post_list", timeout=30).text
    if "post_edit=" not in t and "ログイン" in t and "mypage/?post_new" not in t:
        raise SystemExit("記事一覧を取得できません（ログイン切れ？）")
    ids = []
    for i in re.findall(r"post_edit=(\d+)", t):
        if i not in ids:
            ids.append(i)
    return ids


def repost(s, post_id, today, dry_run):
    action, fields = edit_form(s, post_id)
    title = get(fields, "edit_title") or ""
    st = get(fields, "post_st")
    date = (get(fields, "original_post_date") or "")[:10]
    cat = get(fields, "categorys")
    label = f"[{post_id}] {title[:30]}"
    if st != "0":
        log(label, f"スキップ: {STATUS.get(st, st)}")
        return "skip"
    if date >= today:
        log(label, f"スキップ: 投稿日が今日 ({date})")
        return "skip"
    r = s.post(AJAX, timeout=30, headers={
        "X-Requested-With": "XMLHttpRequest", "Origin": BASE,
        "Referer": f"{BASE}/mypage/?post_edit={post_id}"},
        data={"post_limit_check": today, "cat": cat,
                                       "post_id": post_id, "b_type": get(fields, "item_post_g_type") or "user"})
    chk = r.text.strip()
    if chk == "4":
        log(label, f"スキップ: このカテゴリー({cat})は本日の上限4件に達しています")
        return "limit"
    if chk != "ok":
        log(label, f"スキップ: 上限チェック応答が想定外 '{chk[:80]}'")
        return "error"
    if dry_run:
        log(label, f"DRY-RUN: 再投稿可能 (投稿日 {date}, カテゴリー {cat}, 項目数 {len(fields)})")
        return "dry"
    data = [f for f in fields if not isinstance(f[1], tuple)] + [("repost", "on")]
    files = [f for f in fields if isinstance(f[1], tuple)]
    r = s.post(action, data=data, files=files or None, timeout=60,
               headers={"Referer": f"{BASE}/mypage/?post_edit={post_id}", "Origin": BASE})
    # 確認: 投稿日が今日になったか
    _, after = edit_form(s, post_id)
    new_date = (get(after, "original_post_date") or "")[:10]
    if new_date == today and get(after, "post_st") == "0":
        log(label, f"再投稿しました ({date} -> {new_date})")
        return "ok"
    log(label, f"失敗: 送信後の投稿日 {new_date} (HTTP {r.status_code}, {r.url})")
    return "error"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--ids", default="", help="対象記事IDをカンマ区切りで（省略時は全記事）")
    ap.add_argument("--exclude", default="", help="除外する記事ID（カンマ区切り）")
    ap.add_argument("--interval", type=float, default=5.0, help="記事ごとの待ち秒数")
    args = ap.parse_args()

    email, pw = os.environ.get("WAKUST_EMAIL"), os.environ.get("WAKUST_PASSWORD")
    if not email or not pw:
        raise SystemExit("環境変数 WAKUST_EMAIL / WAKUST_PASSWORD を設定してください")
    device_id = os.environ.get("WAKUST_DEVICE_ID") or secrets.token_hex(18)

    s = login(email, pw, device_id)
    log("ログインOK")
    today = dt.datetime.now(JST).strftime("%Y-%m-%d")
    ids = [i for i in args.ids.split(",") if i] or list_post_ids(s)
    excl = {i for i in args.exclude.split(",") if i}
    ids = [i for i in ids if i not in excl]
    log(f"対象 {len(ids)} 件 / 本日 {today}")

    results = {}
    for n, pid in enumerate(ids):
        if n:
            time.sleep(args.interval)
        try:
            res = repost(s, pid, today, args.dry_run)
        except Exception as e:  # 1件の失敗で全体を止めない
            log(f"[{pid}] エラー: {e}")
            res = "error"
        results[res] = results.get(res, 0) + 1
    log("結果:", results)
    sys.exit(1 if results.get("error") else 0)


if __name__ == "__main__":
    main()
