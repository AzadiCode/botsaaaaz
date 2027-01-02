"""شبیه‌ساز: همان موتور واقعی، با خروجی در چت استودیو و داده‌ی آزمایشی."""
import json
import engine
from tg import esc
from ui import B


class SimIO:
    def __init__(self, ctx, box, pid):
        self.ctx, self.box, self.pid, self.trace = ctx, box, pid, []

    def note(self, text):
        self.trace.append(text)

    def error(self, nid, msg):
        self.trace.append("خطا: " + msg)

    def send(self, node, text, kb):
        if kb and "inline_keyboard" in kb:
            for row in kb["inline_keyboard"]:
                for b in row:
                    if "callback_data" in b:
                        b["callback_data"] = "s:" + self.pid + b["callback_data"][1:]
        data = {"chat_id": self.ctx.chat, "parse_mode": "HTML"}
        if kb:
            data["reply_markup"] = kb
        media = node and node["type"] == "message" and node["cfg"].get("media")
        if media:            # فایل متعلق به خود استودیو است، پس مستقیم فرستاده می‌شود
            kind = media["kind"]
            fid = media.get("file_id") or media.get("url")
            cap = {} if kind == "sticker" else {"caption": text}
            r = self.ctx.bot.call("send" + kind.capitalize(), **cap, **{kind: fid}, **data)
        else:
            r = self.ctx.bot.call("sendMessage", text=text or "…", **data)
        where = f"بخش {node['id'][1:]}" if node else "پیام خطای ورودی"
        self.note(f"پیام فرستاده شد ({where})" if r.get("ok") else f"تلگرام نپذیرفت: {r.get('description')}")

    def invoice(self, node, title, amount, payload):
        self.note(f"فاکتور آزمایشی {amount} Stars ({title}) — پرداخت‌شده فرض شد")
        self.later = (node.get("next", {}).get("next"), [])

    def notify(self, text):
        self.note("خبر به مدیر: " + text[:100])

    def save(self, coll, data):
        self.box.setdefault(coll, []).insert(0, data)
        del self.box[coll][10:]
        self.note(f"ذخیره‌ی آزمایشی در {coll}")

    def load(self, coll, scope):
        return self.box.get(coll, [])

    def erase(self, coll):
        self.box.pop(coll, None)
        self.note(f"حذف آزمایشی {coll}")

    def member(self, target):
        return True

    def api(self, method, url, body, headers):
        raise engine.FlowError("API در تست صدا زده نمی‌شود (مسیر «ناموفق» دنبال می‌شود)")

    def delay(self, seconds, nid, stack):
        self.note(f"مکث {seconds} ثانیه (در تست رد شد)")
        self.later = (nid, stack)


def controls(pid):
    return [[B("🔁 از اول", f"sim:{pid}"), B("⏹ پایان تست", f"simx:{pid}")]]


def feed(ctx, p, sim, event):
    """sim = {"state", "g", "box"}؛ نتیجه در وضعیت کاربر استودیو ذخیره می‌شود."""
    io = SimIO(ctx, sim["box"], p["_id"])
    sim["state"]["vars"].update(first_name=ctx.user.get("name", "کاربر"), user_id=ctx.uid)
    handled = engine.handle(p["nodes"], event, sim["state"], sim["g"], io)
    for _ in range(3):                       # ادامه‌ی مسیر بعد از مکث
        later, io.later = getattr(io, "later", None), None
        if not later:
            break
        engine.run(p["nodes"], later[0], sim["state"], sim["g"], io, later[1])
    ctx.state({"s": "sim", "pid": p["_id"], "data": json.dumps(sim)})
    lines = io.trace or (["منتظر پاسخ"] if handled else ["هیچ بخشی به این ورودی پاسخ نمی‌دهد."])
    if sim["state"]["wait"]:
        lines.append("⏸ منتظر پاسخ شما")
    ctx.say("🧪 <b>گزارش تست</b>\n" + esc("\n".join(lines[-15:]))[:3500], controls(p["_id"]))


def start(ctx, p):
    ctx.say("🧪 حالت تست شروع شد. مثل کاربر ربات رفتار کنید (متن بفرستید یا دکمه بزنید).")
    feed(ctx, p, {"state": engine.fresh_state(), "g": {}, "box": {}}, {"text": "/start"})
