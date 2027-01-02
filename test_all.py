"""سناریوی کامل با تلگرام و دیتابیس شبیه‌سازی‌شده.   اجرا: python3 test_all.py"""
import os, json
os.environ.update(BOT_TOKEN="111111:" + "a" * 35, SECRET_KEY="test-secret-key-of-enough-length",
                  BASE_URL="https://example.test")
import app as application, runtime, studio, config, validate, engine, memory_db
import db as store

# --- داده‌ی نمونه برای تست ---


def _n(nid, type_, cfg=None, next_=None, buttons=None):
    return {"id": nid, "type": type_, "cfg": cfg or {}, "next": next_ or {}, "buttons": buttons or []}


def _start(to):
    return _n("n1", "command", {"command": "start", "desc": "شروع"}, {"next": to})


def blank():
    return [_start("n2"), _n("n2", "message", {"text": "سلام {first_name} 👋"})]


def support():
    return [_start("n2"),
            _n("n2", "message", {"text": "سلام {first_name}! چطور کمک کنیم؟"},
               buttons=[[{"label": "📨 ثبت درخواست", "go": "n3"}], [{"label": "🗂 درخواست‌های من", "go": "n7"}]]),
            _n("n3", "ask", {"text": "درخواست خود را بنویسید:", "var": "request"}, {"next": "n4"}),
            _n("n4", "save", {"coll": "tickets", "fields": "متن={request}"}, {"next": "n5"}),
            _n("n5", "notify", {"text": "درخواست تازه از {first_name} ({user_id}):\n{request}"}, {"next": "n6", "error": "n6"}),
            _n("n6", "message", {"text": "ثبت شد ✅"}),
            _n("n7", "load", {"coll": "tickets", "var": "list", "scope": "mine"}, {"next": "n8", "empty": "n9"}),
            _n("n8", "message", {"text": "{list}"}),
            _n("n9", "message", {"text": "هنوز درخواستی ندارید."})]


def signup():
    return [_start("n2"),
            _n("n2", "message", {"text": "قوانین: محترمانه رفتار کنید."}, buttons=[[{"label": "✅ می‌پذیرم", "go": "n3"}]]),
            _n("n3", "ask", {"text": "شماره موبایل خود را بفرستید:", "var": "phone", "kind": "phone"}, {"next": "n4"}),
            _n("n4", "save", {"coll": "members", "fields": "نام={first_name}\nشماره={phone}"}, {"next": "n5"}),
            _n("n5", "message", {"text": "ثبت‌نام شدید 🎉"}, buttons=[[{"label": "ℹ️ درباره ما", "go": "n6"}]]),
            _n("n6", "message", {"text": "متن معرفی خود را اینجا بنویسید."})]


TEMPLATES = {"blank": ("📄 ربات خالی", blank), "support": ("🎧 پشتیبانی", support), "signup": ("📋 ثبت‌نام", signup)}


def build(key):
    return {n["id"]: n for n in TEMPLATES[key][1]()}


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
pid = "p1"
nodes = {n["id"]: n for n in [
    _start("n2"),
    _n("n2", "message", {"text": "سلام {first_name}"}, buttons=[[{"label": "ثبت نام", "go": "n3"}]]),
    _n("n3", "ask", {"text": "سنت چند است؟", "var": "age", "kind": "number"}, {"next": "n4"}),
    _n("n4", "condition", {"rules": "age >= 18"}, {"yes": "n5", "no": "n6"}),
    _n("n5", "message", {"text": "<b>بزرگسال</b> {age}"}),
    _n("n6", "message", {"text": "کم‌سن"})]}
store.db.projects.insert_one({"_id": pid, "owner": A, "name": "ربات من", "about": "", "nodes": nodes, "seq": 6, "updated": 1})
for c in (f"p:{pid}", f"chk:{pid}", f"data:{pid}", f"conn:{pid}", f"ver:{pid}", "my:0", "help"):
    S(tap(A, c))
    assert sent, c
for c in ("new", "acct", f"tree:{pid}:0", f"n:{pid}:n2"):     # دکمه‌های پیام‌های قدیمی
    S(tap(A, c))
assert store.db.projects.count_documents({"owner": A}) == 1
print("ok  صفحه‌ها؛ ساخت دستی در دسترس نیست")

for c in (f"sim:{pid}", f"s:{pid}:n2:0:0"):          # دکمه‌های تست قدیمی: دیگر تستی در چت نیست
    S(tap(A, c))
    assert "سلام {first_name}" not in texts()
assert "callback_data\": \"sim:" not in json.dumps(S(tap(A, f"p:{pid}")))
print("ok  تست داخل چت حذف شده")

# جداسازی کاربران
before = json.dumps(store.db.projects.find_one({"_id": pid}))
for c in (f"p:{pid}", f"dely:{pid}", f"puby:{pid}", f"ren:{pid}"):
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

draft = store.db.projects.find_one({"_id": pid})["nodes"]
draft["n2"]["cfg"]["text"] = "نسخه دو"
store.db.projects.update_one({"_id": pid}, {"$set": {"nodes": draft}})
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
for key in TEMPLATES:
    assert not [x for x in validate.check(build(key)) if x[0] == "error"], key
store.db.versions.insert_one({"_id": "x", "pid": pid, "no": 9, "t": 0, "nodes": json.dumps(build("support"))})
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

loop = build("blank")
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
# ایجنت چت: همان ایجنت مینی‌اپ؛ بعد از ساخت دکمه‌ی اتصال و تست
import ai_builder, ai_pool, webapp, threading, time
CH = 40
orig_ask, orig_order = ai_pool.ask, ai_pool.order
ai_pool.order = lambda: ["m"]


def say(body):
    S(body)
    for t in threading.enumerate():
        if t.daemon and "chat_work" in t.name:
            t.join(10)


def ask_with(out):
    ai_pool.ask = lambda *a, **k: json.loads(json.dumps(out))


S(msg(CH, "/start"))
S(tap(CH, "ai:"))
ask_with({"question": "ربات چه چیزی بفروشد؟"})
say(msg(CH, "یک ربات فروش بساز"))
assert "چه چیزی بفروشد" in texts() and not store.db.projects.find({"owner": CH}), texts()
ask_with({"reply": "ساختم.", "name": "فروشگاه", "upsert": {"n2": {"type": "message", "cfg": {"text": "کتاب داریم"}}}})
say(msg(CH, "کتاب"))
bot = store.db.projects.find_one({"owner": CH})
assert bot["name"] == "فروشگاه" and bot["nodes"]["n2"]["cfg"]["text"] == "کتاب داریم", texts()
out = json.dumps([d for _, _, d in sent], ensure_ascii=False)
assert f"run:{bot['_id']}" in out and f"/app?ai={bot['_id']}" in out and "sim:" not in out
ask_with({"reply": "عوض شد.", "upsert": {"n2": {"type": "message", "cfg": {"text": "دفتر داریم"}}}})
say(msg(CH, "دفتر"))
assert store.db.projects.find_one({"_id": bot["_id"]})["nodes"]["n2"]["cfg"]["text"] == "دفتر داریم"
S(tap(CH, f"undo:{bot['_id']}"))
assert store.db.projects.find_one({"_id": bot["_id"]})["nodes"]["n2"]["cfg"]["text"] == "کتاب داریم"
ai_pool.ask, ai_pool.order = orig_ask, orig_order
print("ok  ساخت و تغییر با ایجنت در چت")
# همان رفتار مینی‌اپ: متن بدون دستکاری، تاریخچه‌ی گفتگو، ردیف‌های تازه/تغییر، پیشنهادها
got = []
_run = webapp._ai_run
webapp._ai_run = lambda jid, job, nodes, text, chat, approved: (got.append((text, chat)), _run(jid, job, nodes, text, chat, approved))
ai_pool.order = lambda: ["m"]
ask_with({"reply": "دکمه اضافه شد.", "next": ["رنگش را آبی کن"],
          "upsert": {"n2": {"type": "message", "cfg": {"text": "منو", "edit": "yes"}}}})
say(msg(CH, "منو را ویرایشی کن"))
assert got[-1][0] == "منو را ویرایشی کن" and got[-1][1][-1]["content"] == got[-1][0] and len(got[-1][1]) > 1
assert "— <i>تغییر</i>" in texts() and "رنگش را آبی کن" in json.dumps([d for _, _, d in sent], ensure_ascii=False)
S(tap(CH, "my:0"))                                      # رفتن به صفحه‌ی دیگر گفتگو را نمی‌بندد
say(tap(CH, "ag:0"))
assert got[-1][0] == "رنگش را آبی کن"
_slow = threading.Event()
ai_pool.ask = lambda *a, **k: (_slow.wait(5), {"reply": "x", "upsert": {"n2": {"type": "message", "cfg": {"text": "نباید"}}}})[1]
S(msg(CH, "عوض کن"))
S(tap(CH, "agstop"))
_slow.set()
for t in threading.enumerate():
    if t.daemon:
        t.join(5)
assert store.db.projects.find_one({"_id": bot["_id"]})["nodes"]["n2"]["cfg"]["text"] != "نباید"
S(msg(CH, "/start"))
sent.clear()
say(msg(CH, "سلام"))
assert "استودیوی ربات‌ساز" in texts()
webapp._ai_run, ai_pool.ask, ai_pool.order = _run, orig_ask, orig_order
print("ok  ایجنت چت مثل مینی‌اپ: تاریخچه، پیشنهاد، توقف، خروج")
S(tap(CH, f"run:{bot['_id']}"))
S(msg(CH, "333333:" + "c" * 35))
assert store.db.bots.find_one({"pid": bot["_id"]})["live"] == 1 and "t.me/demo_bot?start=test" in json.dumps(sent[-1][2])
S(tap(CH, f"run:{bot['_id']}"))
assert "t.me/demo_bot" in json.dumps(sent[-1][2]) and store.db.bots.find_one({"pid": bot["_id"]})["live"] == 1
S(tap(CH, f"dely:{bot['_id']}"))
print("ok  اتصال و تست: توکن، انتشار و لینک خود ربات")
import webapp, registry
_m = lambda i, **c: {"id": i, "type": "message", "cfg": {"text": "x", **c}, "next": {}, "buttons": [[{"label": "b", "go": "n2"}]]}
_g = {"n1": {"id": "n1", "type": "command", "cfg": {"command": "start"}, "next": {"next": "n2"}, "buttons": []},
      "n2": _m("n2", media={"kind": "photo", "url": "https://a/b.jpg"}), "n3": _m("n3")}
_g["n3"]["next"] = {"next": "n2"}
_ui = webapp.decompile(_g)
_back = webapp.compile_graph(_ui, _g)
assert _ui["N"]["n2"]["k"] == "menu" and _back["n2"]["buttons"] and _back["n2"]["cfg"]["media"] and _back["n3"]["next"]
_ui["N"]["n2"].update(k="media", out=[{"t": "", "to": None, "p": "next"}])
assert webapp.refresh_ui(_ui, _g)["N"]["n2"]["k"] == "menu" and webapp.compile_graph(_ui, _g)["n2"]["buttons"]
print("ok  دکمه‌های پیام عکس‌دار با ذخیره پاک نمی‌شوند")
_c = lambda i, t, nx=None, btn=None: {"id": i, "type": t, "cfg": {"command": "start"} if t == "command" else {"text": "x"},
                                      "next": {"next": nx} if nx else {}, "buttons": [[{"label": "b", "go": btn}]] if btn else []}
_bad = {"n1": _c("n1", "command", "n2"), "n2": _c("n2", "message"), "n3": _c("n3", "message", btn="n2")}
assert ai_builder.apply({}, {"upsert": _bad})[1], "بلوک بی‌ورودی نباید پذیرفته شود"
_fix = {"n2": _c("n2", "message", btn="n3")}
assert not ai_builder.apply({}, {"upsert": {**_bad, **_fix}})[1]
assert "⚠️" in ai_builder.report(_bad)
print("ok  ربات نیمه‌وصلِ ایجنت رد می‌شود")
_g["n2"]["buttons"][0][0]["go"] = "n3"
_g["n3"]["next"] = {}
_s = ai_builder.split_media(_g)
_menu = _s["n3"]["buttons"] and [i for i in _s if i not in _g][0]
assert _s["n1"]["next"]["next"] == ["n2", _menu] and _s["n2"]["cfg"]["media"] and not _s["n2"]["buttons"] and not ai_builder.problems(_s)


class Sent(IO):
    def __init__(self): self.got = []
    def send(self, node, text, kb): self.got.append((bool(node["cfg"].get("media")), bool(kb)))


_io, _st = Sent(), engine.fresh_state()
engine.handle(_s, {"text": "/start"}, _st, {}, _io)
assert _io.got == [(True, True)], _io.got
_io.got = []
engine.handle(_s, {"button": (_menu, 0, 0)}, _st, {}, _io)
assert _io.got == [(False, True)], _io.got
_io.got = []
engine.handle(_s, {"button": ("n3", 0, 0)}, _st, {}, _io)          # بازگشت به خوش‌آمد: دوباره یک پیام
assert _io.got == [(True, True)], _io.got
print("ok  رسانه و منوی هم‌زمان یک پیام می‌شوند (شروع و بازگشت)")
# رفت و برگشت موتور ↔ ویرایشگر برای همه‌ی انواع بلوک: هیچ اتصال یا تنظیمی نباید گم شود
_V = {"command": "start", "match": "hi", "text": "<b>a</b>", "rules": "a = 1", "mode": "any", "var": "v", "value": "5", "op": "add",
      "coll": "c", "fields": "n={v}", "scope": "all", "url": "https://a.com/x", "method": "POST", "body": "{}", "headers": "A=b",
      "path": "d.p", "seconds": 30, "cases": "x\ny", "target": "@ch", "retry": "r", "kind": "phone", "desc": "d",
      "title": "t", "amount": "{v}"}
for _t, _spec in registry.NODES.items():
    _nx = {p: f"n{i + 2}" for i, p in enumerate(_spec["ports"])}
    if _t == "branch":
        _nx = {"c0": "n2", "c1": "n3", "next": "n4"}
    for _links in (_nx, {list(_spec["ports"])[0]: ["n2", "n3"]}):
        _cfg = {f[0]: _V[f[0]] for f in _spec["fields"] if f[0] in _V}
        _all = {"n1": {"id": "n1", "type": _t, "cfg": _cfg, "next": _links, "buttons": []}}
        for _i in range(2, 12):
            _all[f"n{_i}"] = {"id": f"n{_i}", "type": "message", "cfg": {"text": "t"}, "next": {}, "buttons": []}
        _out = webapp.compile_graph(webapp.decompile(_all), _all)["n1"]
        assert _out["cfg"] == _cfg and _out["next"] == _links, (_t, _links, _out)
assert not [t for t in registry.NODES if webapp.decompile({"n1": _n("n1", t)})["N"]["n1"]["k"] == "adv"]
print("ok  همه‌ی انواع بلوک در ویرایشگر سالم می‌مانند")
_pg = {"N": {"n1": {"k": "start", "text": "/start", "out": [{"to": "n2"}]},
             "n2": {"k": "pay", "text": "اشتراک", "amount": "50", "out": [{"to": "n3"}, {"to": None}]},
             "n3": {"k": "msg", "text": "{trx}", "out": [{"to": None}]}}}
_pn = webapp.compile_graph(_pg)
assert _pn["n2"]["cfg"] == {"title": "اشتراک", "amount": "50"} and _pn["n2"]["next"] == {"next": "n3"}
assert not [x for x in validate.check(_pn) if x[0] == "error"]
_ed = webapp.decompile(_pn)
_ed["N"]["n2"].update(text="طلایی", amount="70")
assert webapp.compile_graph(_ed, _pn)["n2"]["cfg"] == {"title": "طلایی", "amount": "70"}
print("ok  بلوک پرداخت در مینی‌اپ ساخته و ویرایش می‌شود")
# الگوهایی که به ایجنت داده می‌شود باید خودشان از همه‌ی بررسی‌ها و ویرایشگر سالم رد شوند
for _name, _p in registry.PATTERNS.items():
    _new, _err = ai_builder.apply({}, {"upsert": _p})
    assert not _err, (_name, _err)
    assert webapp.compile_graph(webapp.decompile(_new), _new) == _new, _name
_new, _err = ai_builder.apply({}, {"upsert": {
    "n1": {"type": "command", "cfg": {"command": "/Start"}, "next": {"next": "n2"}},
    "n2": {"type": "ask", "cfg": {"text": "؟", "var": "{full name}", "kind": "عدد"}, "next": {"next": "n3"}},
    "n3": {"type": "save", "cfg": {"coll": "c", "fields": {"a": "{full_name}"}}, "next": {"next": "n4"}},
    "n4": {"type": "message", "cfg": {"text": "x"}, "buttons": [{"label": "b", "to": "n2"}]}}})
assert not _err and _new["n2"]["cfg"]["kind"] == "number" and _new["n3"]["cfg"]["fields"] == "a={full_name}", _err
assert _new["n4"]["buttons"] == [[{"label": "b", "go": "n2"}]]
assert ai_builder.apply({}, {"upsert": {"n1": {"type": "ask", "cfg": {"text": "x", "var": "a", "kind": "date"}}}})[1]
print("ok  یک مرجع واحد برای قالب‌ها؛ اشتباه‌های رایج مدل خودکار درست می‌شود")
# ── گزارش ارتقا ──
import reports, threading as _th
_admins, config.ADMIN_IDS = config.ADMIN_IDS, {1}
def _wait():
    for t in _th.enumerate():
        if t is not _th.current_thread() and t.daemon: t.join(1)
_b = FakeBot("999999:x"); sent.clear(); store.db.gaps.delete_many({})
_audit, reports.audit = reports.audit, lambda r, g: None
_long = "ربات فروشگاه می‌خوام. درگاه پرداخت داشته باشه. پیام همگانی بفرسته. خروجی اکسل بده. " + "توضیح " * 200 + "پایان 09123456789"
reports.watch(5, None, _long, {"gaps": [{"key": "payment", "missing": "درگاه پرداخت"}], "upsert": {"n1": 1}}, [], _b); _wait()
assert [d["files"] if "files" in d else m for _, m, d in sent] == ["sendDocument"] * 2 and reports.known() == ["payment"]
_full, _doc = reports.requests_text(reports.open_items()), reports.document(reports.open_items())
assert "پایان <phone>" in _full and "09123456789" not in _full + _doc
assert "منطق پنهان نساز" in _doc and "خودت آن را بساز" in _doc
assert all(x in _doc for x in ("پیام همگانی", "خروجی و گزارش داده", "ارتقای کلی"))
sent.clear(); reports.watch(5, None, "سلام دکمه را آبی کن", {"upsert": {"n1": 1}}, [], _b); _wait()
assert not sent
reports.audit = lambda r, g: []          # همه انجام شده: گزارشی ساخته نمی‌شود
reports.watch(5, None, "یک. منوی اصلی بساز. دکمه تماس بگذار. دکمه درباره بگذار. " * 3, {"upsert": {"n1": 1}}, [], _b); _wait()
assert not sent
reports.audit = lambda r, g: [{"need": "سبد خرید", "why": "ساخته نشد", "class": "سبد", "upgrade": "بلوک سبد"}]
reports.watch(5, None, "فروشگاه با سبد خرید و دسته‌بندی. " * 12, {"upsert": {"n1": 1}}, [], _b); _wait()
assert any(g["kind"] == "partial" for g in reports.open_items()) and len(sent) == 2
reports.audit = _audit
reports.watch(5, None, "گروه", {"reply": "این کار را نمی‌توانم انجام دهم."}, [], _b); _wait()
assert any(g["_id"].startswith("refused_") for g in reports.open_items())
sent.clear(); reports.failed(ai_pool.AIError("سقف توکن مدل پر شد"), 5, "x", _b); _wait()
assert any(g["kind"] == "limit" for g in reports.open_items()) and sent[-1][1] == "sendDocument"
try:
    {}["x"]
except KeyError as e:
    sent.clear(); reports.crash(e, "تست", bot=_b); _wait()
assert any(g["kind"] == "crash" for g in reports.open_items())
sent.clear(); reports.failed(ai_pool.requests.Timeout(), 5, "x", _b); _wait()
assert sent[-1][1] == "sendMessage"
for g in reports.open_items(): store.db.gaps.update_one({"_id": g["_id"]}, {"$set": {"done": True}})
assert not reports.open_items()
sent.clear(); reports.record("gap", "payment", "درگاه", 5, bot=_b); _wait()
assert "دوباره رخ داد" in reports.document(reports.open_items()) and sent
config.ADMIN_IDS = _admins
print("ok  گزارش ارتقا: ثبت، دسته‌بندی، حذف داده‌ی حساس و اطلاع ادمین")
# ── قدم فروشگاه: درخواست گزارش و دو نمونه‌ی مشابه ──
for _title, _items in (("STARLUX", [["۱۰۰ استارز", "۲۰۰ هزار"], ["گیفت NFT", "۱ میلیون"]]),
                       ("فروشگاه کتاب", [["رمان", "۹۰ هزار"]]), ("کافه", [["قهوه", "۸۰ هزار"]])):
    _new, _err = ai_builder.apply({}, {"steps": [
        {"op": "command", "id": "n1", "command": "start", "to": "n2"},
        {"op": "shop", "id": "n2", "title": _title, "products": _items, "pay": "کارت: …"}]})
    assert not _err and {"save", "notify", "load"} <= {n["type"] for n in _new.values()}, _err
assert reports.requests_text([{"samples": ["متن من"]}]) == "متن من"
print("ok  فروشگاه کامل با یک قدم؛ فایل درخواست فقط متن کاربر است")
# ── پرداخت Stars: درخواست گزارش و دو نمونه‌ی مشابه ──
import engine as _e
class _IO:
    def __init__(s): s.sent, s.saved = [], []
    def invoice(s, node, title, amount, payload): s.sent.append((amount, payload))
    def send(s, *a, **k): pass
    def note(s, *a): pass
    def notify(s, t): pass
    def save(s, c, d): s.saved.append(d)
    def error(s, *a): raise AssertionError(a)
for _name, _price in (("۱۰۰ استارز", 150), ("گیفت NFT", 900), ("دوره آموزشی", 50)):
    _n, _err = ai_builder.apply({}, {"steps": [{"op": "command", "id": "n1", "command": "start", "to": "n2"},
        {"op": "shop", "id": "n2", "title": "x", "products": [[_name, _price]], "pay": "Stars", "stars": True}]})
    assert not _err, _err
    _st, _io = _e.fresh_state(), _IO()
    _bill = next(i for i, b in _n.items() if b["type"] == "pay")
    _st["vars"].update(item=_name, price=str(_price), target="@a")
    _e.run(_n, _bill, _st, {}, _io)
    _amount, _pl = _io.sent[0]
    assert _amount == _price and not _io.saved
    _st["vars"]["item"] = "کالای دیگر"
    assert _e.paid(_n, _pl, "ch1", _st, {}, _io) and _name in str(_io.saved) and "ch1" in str(_io.saved)
    assert not _e.paid(_n, _pl, "ch1", _st, {}, _io) and len(_io.saved) == 1
print("ok  پرداخت Stars: فاکتور، ثبت بعد از پرداخت، بدون ثبت دوباره یا جابه‌جایی کالا")
# ── ویرایش پیام: درخواست گزارش (منو) و دو نمونه‌ی مشابه (بازگشت، صفحه‌ی بعد) ──
class _Bot:
    def __init__(s, ok=True): s.calls, s.ok = [], ok
    def call(s, method, **d):
        s.calls.append(method)
        return {"ok": s.ok or method != "editMessageText", "result": {"message_id": 1}}


for _label in ("منو", "بازگشت", "صفحه‌ی بعد"):
    _n, _err = ai_builder.apply({}, {"upsert": {
        "n1": {"type": "command", "cfg": {"command": "start"}, "next": {"next": "n2"}},
        "n2": {"type": "message", "cfg": {"text": "a"}, "buttons": [[{"label": _label, "go": "n3"}]]},
        "n3": {"type": "message", "cfg": {"text": "b", "edit": "yes"}, "buttons": [[{"label": "x", "go": "n2"}]]}}})
    assert not _err and webapp.compile_graph(webapp.decompile(_n), _n) == _n, _err
    for _ok, _want in ((True, ["editMessageText"]), (False, ["editMessageText", "sendMessage"])):
        _b = _Bot(_ok)
        _io = runtime.LiveIO({"pid": "z", "owner": 1, "bot_id": 1}, _b, 5, 5, 1)
        _io.clicked = 9
        engine.handle(_n, {"button": ("n2", 0, 0)}, engine.fresh_state(), {}, _io)
        assert _b.calls == _want, _b.calls
_new = webapp.compile_graph({"N": {"n1": {"k": "start", "text": "/start", "out": [{"to": "n2"}]},
                                   "n2": {"k": "msg", "text": "a", "edit": "yes", "out": [{"to": None}]}}})
assert _new["n2"]["cfg"]["edit"] == "yes"
_ed = webapp.decompile(_new)
_ed["N"]["n2"]["edit"] = "no"
assert "edit" not in webapp.compile_graph(_ed, _new)["n2"]["cfg"]
print("ok  ویرایش پیام به جای پیام تازه")
print("همه‌ی تست‌ها موفق بود")
