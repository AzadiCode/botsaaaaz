"""کلاینت Telegram Bot API و تبدیل قالب‌بندی پیام به HTML."""
import time, html, logging
import requests

log = logging.getLogger("studio")


class Bot:
    def __init__(self, token):
        self.token = token
        self.http = requests.Session()

    def call(self, method, files=None, **data):
        url = f"https://api.telegram.org/bot{self.token}/{method}"
        for attempt in range(3):
            try:
                if files:
                    r = self.http.post(url, data=data, files=files, timeout=40).json()
                else:
                    r = self.http.post(url, json=data, timeout=15).json()
            except requests.ConnectTimeout:            # درخواست نرسیده؛ تکرار امن است
                time.sleep(1 + attempt)
                continue
            except Exception as e:                     # متن خطا شامل توکن است؛ فقط نوعش ثبت شود
                log.warning("tg %s: %s", method, type(e).__name__)
                return {"ok": False, "description": "خطای شبکه"}
            wait = (r.get("parameters") or {}).get("retry_after")
            if wait and wait <= 20 and attempt < 2 and not files:
                time.sleep(wait)
                continue
            if not r.get("ok") and "not modified" not in str(r.get("description")):
                log.warning("tg %s: %s", method, r.get("description"))
            return r
        return {"ok": False, "description": "تلگرام پاسخ نداد"}

    def download(self, file_id):
        r = self.call("getFile", file_id=file_id)
        if not r.get("ok"):
            return None
        try:
            res = self.http.get(f"https://api.telegram.org/file/bot{self.token}/{r['result']['file_path']}", timeout=40)
            return (r["result"]["file_path"].split("/")[-1], res.content) if res.ok else None
        except Exception:
            return None


def esc(s):
    return html.escape(str("" if s is None else s), quote=False)


_TAG = {"bold": "b", "italic": "i", "underline": "u", "strikethrough": "s", "code": "code", "pre": "pre",
        "spoiler": "tg-spoiler", "blockquote": "blockquote"}


def to_html(text, entities):
    """متن + entities تلگرام → HTML. آفست‌ها بر پایه‌ی UTF-16 هستند."""
    raw = text.encode("utf-16-le")
    opens, closes = {}, {}
    for e in sorted(entities or [], key=lambda e: (e["offset"], -e["length"])):
        kind = e["type"]
        if kind in _TAG:
            a, b = f"<{_TAG[kind]}>", f"</{_TAG[kind]}>"
        elif kind == "text_link":
            a, b = f'<a href="{html.escape(e["url"])}">', "</a>"
        elif kind == "expandable_blockquote":
            a, b = "<blockquote expandable>", "</blockquote>"
        else:
            continue
        opens.setdefault(e["offset"], []).append(a)
        closes.setdefault(e["offset"] + e["length"], []).insert(0, b)
    out, last = [], 0
    n = len(raw) // 2
    for pos in sorted(set(opens) | set(closes) | {n}):
        out.append(esc(raw[last * 2:pos * 2].decode("utf-16-le", "ignore")))
        out += closes.get(pos, []) + opens.get(pos, [])
        last = pos
    return "".join(out)
