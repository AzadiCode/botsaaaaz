"""ابزارهای مشترک رابط استودیو: صفحه، دکمه، وضعیت گفتگو، پروژه."""
import time
import db as store
from tg import esc


def B(text, data):
    return {"text": text, "callback_data": data}


class Ctx:
    def __init__(self, bot, user, chat, mid=None):
        self.bot, self.user, self.chat, self.mid = bot, user, chat, mid
        self.uid = user["_id"]

    @property
    def pro(self):
        return self.user.get("mode") == "pro"

    def view(self, text, rows=None):
        """صفحه را روی همان پیام قبلی ویرایش می‌کند."""
        data = dict(chat_id=self.chat, text=text if "<a " in text else text[:4096], parse_mode="HTML",
                    reply_markup={"inline_keyboard": rows or []}, link_preview_options={"is_disabled": True})
        if self.mid:
            r = self.bot.call("editMessageText", message_id=self.mid, **data)
            if r.get("ok") or "not modified" in str(r.get("description")):
                return r
        r = self.bot.call("sendMessage", **data)
        if r.get("ok"):
            self.mid = r["result"]["message_id"]
        return r

    def say(self, text, rows=None):
        self.mid = None
        return self.view(text, rows)

    def state(self, value):
        self.user["state"] = value
        store.db.users.update_one({"_id": self.uid}, {"$set": {"state": value}})

    def prompt(self, state, text, back):
        self.state(state)
        self.view(text, [[B("✖️ لغو", back)]])


def project(ctx, pid):
    """فقط پروژه‌ی متعلق به همین کاربر."""
    return store.db.projects.find_one({"_id": pid, "owner": ctx.uid})


def save(p):
    p["updated"] = time.time()
    store.db.projects.update_one({"_id": p["_id"], "owner": p["owner"]}, {"$set": {
        k: p[k] for k in ("name", "about", "nodes", "seq", "updated")}})


def head(p, section):
    return f"🤖 <b>{esc(p['name'])}</b> › {section}\n\n"


def pager(rows, prefix, page, total, size):
    nav = []
    if page > 0:
        nav.append(B("◀️ قبلی", f"{prefix}:{page - 1}"))
    if (page + 1) * size < total:
        nav.append(B("بعدی ▶️", f"{prefix}:{page + 1}"))
    if nav:
        rows.append(nav)
    return rows
