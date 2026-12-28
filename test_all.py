"""سناریوی کامل با تلگرام و دیتابیس شبیه‌سازی‌شده.   اجرا: python3 test_all.py"""
import os, json
os.environ.update(BOT_TOKEN="111111:" + "a" * 35, SECRET_KEY="test-secret-key-of-enough-length",
                  BASE_URL="https://example.test")
import os; os.environ["MANUAL_EDITOR"] = "1"
import app as application, runtime, studio, config, validate, templates, engine, memory_db
import db as store

sent = []


class FakeBot:
    def __init__(self, token):
        self.token, self.n = token, 100

    def call(self, method, files=None, **data):
        self.n += 1
        sent.append((self.token[:6], method, data))
        if method == "getMe":
            return {"ok": True, "result": {"id": int(self.token.split(":")[0]), "username": "demo_bot"}}
        return {"ok": True, "result": {"message_id": self.n}}


runtime.make_bot = FakeBot
runtime.studio_bot = FakeBot(config.BOT_TOKEN)
web = application.create_app(memory_db.Database(), start=False).test_client()
uid_counter = [0]


def post(url, secret, body):
    uid_counter[0] += 1
    body["update_id"] = uid_counter[0]
    r = web.post(url, json=body, headers={"X-Telegram-Bot-Api-Secret-Token": secret})
    while runtime.work_one(application.studio_handler):
        pass
    return r


def msg(uid, text=None, **extra):
    return {"message": {"message_id": 1, "chat": {"id": uid, "type": "private"},
                        "from": {"id": uid, "first_name": "Ali"}, "text": text, **extra}}


def tap(uid, data):
    return {"callback_query": {"id": "q", "data": data, "from": {"id": uid, "first_name": "Ali"},
                               "message": {"message_id": 5, "chat": {"id": uid, "type": "private"}}}}


def S(body):
    sent.clear()
    r = post("/studio", config.studio_secret(), body)
    assert r.status_code == 200
    failed = store.db.queue.find({"status": "failed"})
    assert not failed, store.db.logs.find({})
    for _, _, d in sent:
        for row in (d.get("reply_markup") or {}).get("inline_keyboard", []):
            for b in row:
                assert len(b.get("callback_data", "").encode()) <= 64, b
    return sent


def texts():
    return "\n".join(d.get("text") or d.get("caption") or "" for _, _, d in sent)


A, B_, END = 10, 20, 30
S(msg(A, "/start"))
S(tap(A, "new"))
S(tap(A, "tpl:blank"))
S(msg(A, "ربات من"))
p = store.db.projects.find_one({"owner": A})
pid = p["_id"]
# ساخت دکمه و گره تازه
S(tap(A, f"ba:{pid}:n2"))
S(msg(A, "ثبت نام"))
# دکمه‌ی لینک با رنگ سبز (style)
S(tap(A, f"ba:{pid}:n2"))
S(msg(A, "Get 3 days FREE"))
S(tap(A, f"bu:{pid}:n2:1:0"))
S(msg(A, "https://example.com"))
S(tap(A, f"bc:{pid}:n2:1:0"))
S(tap(A, f"bcol:{pid}:n2:1:0:success"))
link_btn = store.db.projects.find_one({"_id": pid})["nodes"]["n2"]["buttons"][1][0]
assert link_btn == {"label": "Get 3 days FREE", "url": "https://example.com", "style": "success"}, link_btn
kb = engine.keyboard({"id": "n2", "type": "message", "cfg": {}, "buttons": [[link_btn]]}, engine.fresh_state(), {})
assert kb == {"inline_keyboard": [[{"text": "Get 3 days FREE", "url": "https://example.com", "style": "success"}]]}, kb
S(tap(A, f"bm:{pid}:n2:0:0:ask"))
S(tap(A, f"f:{pid}:n3:text"))
S(msg(A, "سنت چند است؟"))
S(tap(A, f"f:{pid}:n3:var"))
S(msg(A, "age"))
S(tap(A, f"cv:{pid}:n3:kind:number"))
S(tap(A, f"mk:{pid}:condition:n3:next"))
S(tap(A, f"f:{pid}:n4:rules"))
S(msg(A, "age >= 18"))
S(tap(A, f"mk:{pid}:message:n4:yes"))
S(tap(A, f"f:{pid}:n5:text"))
S(msg(A, "بزرگسال {age}", entities=[{"type": "bold", "offset": 0, "length": 7}]))
S(tap(A, f"mk:{pid}:message:n4:no"))
S(tap(A, f"f:{pid}:n6:text"))
S(msg(A, "کم‌سن"))
for c in (f"tree:{pid}:0", f"n:{pid}:n4", f"bt:{pid}:n2", f"bb:{pid}:n2:0:0", f"bg:{pid}:n2:0:0", f"be:{pid}:n2:0:0:0",
          f"co:{pid}:n4:yes", f"add:{pid}:-:-", f"chk:{pid}", f"data:{pid}", f"conn:{pid}", f"ver:{pid}", f"ls:{pid}:msg:0",
          f"pv:{pid}:n2", "my:0", "acct", "mode", "help"):
    S(tap(A, c))
    assert sent, c
print("ok  ساخت و ویرایش و همه‌ی صفحه‌ها")
p = store.db.projects.find_one({"_id": pid})
assert p["nodes"]["n5"]["cfg"]["text"] == "<b>بزرگسال</b> {age}"
assert not [x for x in validate.check(p["nodes"]) if x[0] == "error"], validate.check(p["nodes"])

S(tap(A, f"sim:{pid}"))
S(tap(A, f"s:{pid}:n2:0:0"))
S(msg(A, "abc"))
assert "پاسخ معتبر نیست" in texts()
S(msg(A, "۲۰"))
assert "بزرگسال</b> 20" in texts(), texts()
S(tap(A, f"simx:{pid}"))
print("ok  شبیه‌ساز و اعتبارسنجی")

# جداسازی کاربران
before = json.dumps(store.db.projects.find_one({"_id": pid}))
for c in (f"p:{pid}", f"dely:{pid}", f"puby:{pid}", f"cv:{pid}:n3:kind:text"):
    S(tap(B_, c))
assert json.dumps(store.db.projects.find_one({"_id": pid})) == before
print("ok  جداسازی داده‌ی کاربران")

token = "222222:" + "b" * 35
S(tap(A, f"tok:{pid}"))
S(msg(A, token))
assert any(m == "deleteMessage" for _, m, _ in sent)
rec = store.db.bots.find_one({"pid": pid})
assert token not in json.dumps(rec) and store.decrypt(rec["token"]) == token
S(tap(A, f"puby:{pid}"))
assert store.db.bots.find_one({"pid": pid})["live"] == 1
print("ok  اتصال توکن رمزشده، Webhook و انتشار")


def R(body):
    sent.clear()
    rec = store.db.bots.find_one({"pid": pid})
    assert post(f"/bot/{rec['hid']}", rec["secret"], body).status_code == 200
    assert not store.db.queue.find({"status": "failed"}), store.db.logs.find({})


rec = store.db.bots.find_one({"pid": pid})
assert web.post(f"/bot/{rec['hid']}", json={"update_id": 1}).status_code == 403
R(msg(END, "/start"))
assert "سلام Ali" in texts()
R(tap(END, "b:n2:0:0"))
assert "سنت" in texts()
R(msg(END, "15"))
assert "کم‌سن" in texts(), texts()
up = msg(END, "/start")
R(up)
sent.clear()
web.post(f"/bot/{rec['hid']}", json=up, headers={"X-Telegram-Bot-Api-Secret-Token": rec["secret"]})
assert not runtime.work_one(application.studio_handler)
print("ok  ربات منتشرشده پاسخ می‌دهد؛ Update تکراری اجرا نمی‌شود")

S(tap(A, f"f:{pid}:n2:text"))
S(msg(A, "نسخه دو"))
R(msg(END, "/start"))
assert "سلام" in texts()
S(tap(A, f"puby:{pid}"))
R(msg(END, "/start"))
assert "نسخه دو" in texts()
S(tap(A, f"rby:{pid}:1"))
R(msg(END, "/start"))
assert "سلام Ali" in texts()
print("ok  پیش‌نویس جدا، نسخه‌ی دو و بازگشت")

# قالب‌ها: معتبر و قابل اجرا (ذخیره، خواندن، خبر به مدیر)
for key in templates.TEMPLATES:
    assert not [x for x in validate.check(templates.build(key)) if x[0] == "error"], key
store.db.versions.insert_one({"_id": "x", "pid": pid, "no": 9, "t": 0, "nodes": json.dumps(templates.build("support"))})
store.db.bots.update_one({"pid": pid}, {"$set": {"live": 9}})
R(msg(END, "/start"))
R(tap(END, "b:n2:0:0"))
R(msg(END, "مشکل دارم <b>"))
assert "&lt;b&gt;" in texts()
R(tap(END, "b:n2:1:0"))
assert "مشکل دارم" in texts()
S(tap(A, f"data:{pid}"))
S(tap(A, f"col:{pid}:0"))
assert "مشکل دارم" in texts()
print("ok  داده‌ها و قالب پشتیبانی")

loop = templates.build("blank")
loop["n2"]["next"]["next"] = "n2"
assert any("حلقه" in m for _, _, m in validate.check(loop))
assert not runtime.public_host("https://127.0.0.1/x") and not runtime.public_host("http://example.com")


class IO:
    errors = 0

    def send(self, *a): pass
    def note(self, t): pass
    def error(self, *a): IO.errors += 1


engine.run(loop, "n1", engine.fresh_state(), {}, IO())
assert IO.errors == 1
S(tap(A, f"dely:{pid}"))
assert not store.db.bots.find_one({"pid": pid}) and not store.db.records.find({"pid": pid})
print("ok  حلقه، SSRF و حذف پروژه")
# هوش مصنوعی: طرح همراه با پیش‌نویس باید نمایش داده شود و ذخیره نشود
import ai_builder, ai_pool
ai_out = {"reply": "طرح آماده است.", "question": "آیا این طرح را تایید می‌کنی؟", "plan": "۱. هدف: بازی حدس\n۲. منو: شروع بازی",
          "name": "بازی حدس", "upsert": {"n1": {"type": "command", "cfg": {"command": "start"}, "next": {"next": "n2"}, "buttons": []},
                                  "n2": {"type": "message", "cfg": {"text": "سلام"}, "next": {}, "buttons": []}}, "delete": []}
orig_ask = ai_pool.ask
ai_pool.ask = lambda messages, on_part=None: ai_out


class PlanCtx:
    uid = chat = 555
    user = {}

    def state(self, v): self.user["state"] = v
    def view(self, text, rows=None): self.text, self.rows = text, rows; return {"ok": True}
    def say(self, text, rows=None): return self.view(text, rows)


c = PlanCtx()
ai_builder.build(c, None, "یه ربات بازی بساز")
ai_pool.ask = orig_ask
assert "طرح پیشنهادی" in c.text and "۱. هدف" in c.text, c.text
assert "<b>BOT</b>" in c.text and c.rows[0][0]["callback_data"] == "ag:ok", c.rows
assert not store.db.projects.find({"owner": 555}), "پیش‌نویس طرح نباید ذخیره شود"
assert c.user["state"]["plan"].startswith("۱. هدف"), c.user["state"]
print("ok  طرح هوش مصنوعی همراه با نقشه نمایش داده می‌شود و تا تایید ذخیره نمی‌شود")
print("همه‌ی تست‌ها موفق بود")
