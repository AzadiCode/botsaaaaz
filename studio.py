"""روتر استودیو: خانه، پروژه‌ها، انتشار، نسخه‌ها، داده‌ها و مدیریت."""
import reports
import ai_pool
import copy, threading
import webapp
import json, time, datetime
import config, publish, validate, registry
import db as store
from tg import esc
from ui import B, Ctx, project, save, head, pager

HELP = ("📖 <b>راهنما</b>\n\n۱) «ساخت با هوش مصنوعی» را بزنید و ساده بنویسید چه رباتی می‌خواهید.\n"
        "۲) «اتصال و تست» را بزنید و توکن BotFather را بفرستید.\n۳) برای توسعه‌ی بیشتر، مینی‌اپ را باز کنید.")


def app_button(text, query=""):
    """دکمه‌ی باز کردن مینی‌اپ؛ ?ai= ایجنت را باز می‌کند. بدون https دکمه‌ای نیست."""
    if not config.BASE_URL.startswith("https://"):
        return []
    return [[{"text": text, "web_app": {"url": config.BASE_URL + "/app" + query}}]]


def admin_panel(ctx):
    d = store.db
    ctx.view(f"🛡 <b>پنل ادمین</b>\nکاربران: {d.users.count_documents({})}\nپروژه‌ها: {d.projects.count_documents({})}\n"
             f"ربات‌های وصل: {d.bots.count_documents({})}\nصف: {d.queue.count_documents({'status': 'queued'})}\n\n"
             "مسدودکردن: <code>/block آیدی</code> — <code>/unblock آیدی</code>",
             [[B("🧠 مدیریت مدل‌ها", "models:show")], [B("🧩 گزارش ارتقا", "models:gaps")],
              [B("🔄 تازه‌سازی", "adm"), B("🏠 خانه", "h")]])


def when(t):
    return datetime.datetime.fromtimestamp(t, datetime.timezone.utc).strftime("%Y-%m-%d %H:%M")


def home(ctx):
    rows = [[B("✨ ساخت با هوش مصنوعی", "ai:")]] + app_button("📱 ادیتور پیشرفته")
    rows.append([B("🤖 ربات‌های من", "my:0"), B("📖 راهنما", "help")])
    if ctx.uid in config.ADMIN_IDS:
        rows.append([B("🛡 پنل ادمین", "adm")])
    ctx.view("🏠 <b>استودیوی ربات‌ساز</b>\nربات تلگرام خودتان را همین‌جا بسازید.", rows)


def overview(ctx, p):
    pid = p["_id"]
    rec = store.db.bots.find_one({"pid": pid})
    status = "وصل نشده" if not rec else f"@{esc(rec['username'])} — " + (f"فعال (نسخه {rec['live']})" if rec["live"] else "منتشرنشده")
    rows = [[B("✨ تغییر با هوش مصنوعی", f"ai:{pid}")], [B("🔌 اتصال و تست", f"run:{pid}")]] \
        + app_button("🛠 ادیتور و ایجنت پیشرفته", f"?ai={pid}") + [
            [B("⚙️ اتصال‌ها", f"conn:{pid}"), B("🗃 داده‌ها", f"data:{pid}")],
            [B("🕘 نسخه‌ها", f"ver:{pid}"), B("✏️ نام", f"ren:{pid}")],
            [B("📝 توضیح ربات", f"about:{pid}"), B("🗑 حذف", f"del:{pid}")],
            [B("🏠 خانه", "h")]]
    ctx.view(head(p, "پروژه") + f"ربات: {status}", rows)


def confirm(ctx, text, yes, no):
    ctx.view("⚠️ " + text, [[B("✅ بله", yes), B("✖️ خیر", no)]])


def check_view(ctx, p):
    pid = p["_id"]
    problems = validate.check(p["nodes"])
    lines = [("❌ " if level == "error" else "⚠️ ") + (f"بخش {nid[1:]}: " if nid else "") + esc(msg)
             for level, nid, msg in problems[:20]]
    rows = [[B("✨ رفع با هوش مصنوعی", f"ai:{pid}")], [B("⬅️ پروژه", f"p:{pid}")]]
    ctx.view(head(p, "اعتبارسنجی") + ("\n".join(lines) if lines else "✅ مشکلی پیدا نشد."), rows)


def collections(pid):
    return sorted({d["coll"] for d in store.db.records.find({"pid": pid})})


def data_view(ctx, p):
    pid = p["_id"]
    users = store.db.end_users.count_documents({"pid": pid})
    colls = collections(pid)
    rows = [[B(f"🗂 {c} ({store.db.records.count_documents({'pid': pid, 'coll': c})})", f"col:{pid}:{i}")]
            for i, c in enumerate(colls[:20])]
    rows.append([B("⬅️ پروژه", f"p:{pid}")])
    names = {n["cfg"].get("var") for n in p["nodes"].values() if n["type"] in ("ask", "set", "load", "api")}
    ctx.view(head(p, "داده‌ها و متغیرها") + f"کاربران ربات: {users}\nمتغیرها: {esc('، '.join(sorted(filter(None, names))) or '—')}\n"
             "متغیرهای آماده: first_name, user_id, username, start_arg\nمجموعه‌های داده:", rows)


def collection_view(ctx, p, idx):
    pid, colls = p["_id"], collections(p["_id"])
    if int(idx) >= len(colls):
        return data_view(ctx, p)
    name = colls[int(idx)]
    docs = store.db.records.find({"pid": pid, "coll": name}).sort("t", -1).limit(10)
    text = ""
    for d in docs:
        item = f"👤 {d['uid']} — {when(d['t'])}\n" + "\n".join(f"{esc(k)}: {esc(v[:150])}" for k, v in d["data"]) + "\n\n"
        if len(text) + len(item) > 3500:
            break
        text += item
    ctx.view(head(p, esc(name)) + text, [[B("🗑 پاک‌کردن مجموعه", f"clr:{pid}:{idx}")], [B("⬅️ داده‌ها", f"data:{pid}")]])


def conn_view(ctx, p):
    pid = p["_id"]
    rec = store.db.bots.find_one({"pid": pid})
    rows = [[B("🔑 وصل‌کردن توکن" if not rec else "🔑 تعویض توکن", f"tok:{pid}")]]
    if rec:
        rows.append([B("⏹ توقف ربات", f"stop:{pid}"), B("✂️ قطع اتصال", f"disc:{pid}")])
    rows += [[B("🧾 گزارش خطاها", f"log:{pid}")], [B("⬅️ پروژه", f"p:{pid}")]]
    ctx.view(head(p, "اتصال‌ها") + (f"ربات: @{esc(rec['username'])}" if rec else "رباتی وصل نیست.\nتوکن را از @BotFather بگیرید.")
             + "\n\nربات‌های ساخته‌شده فعلاً فقط در گفتگوی خصوصی کار می‌کنند.", rows)


def versions(ctx, p):
    pid = p["_id"]
    rec = store.db.bots.find_one({"pid": pid}) or {}
    vs = list(store.db.versions.find({"pid": pid}).sort("no", -1).limit(10))
    rows = [[B(("🟢 " if v["no"] == rec.get("live") else "") + f"نسخه {v['no']} — {when(v['t'])}", f"v:{pid}:{v['no']}")] for v in vs]
    rows.append([B("⬅️ پروژه", f"p:{pid}")])
    ctx.view(head(p, "نسخه‌ها") + ("نسخه را انتخاب کنید (زمان UTC):" if vs else "هنوز منتشر نشده."), rows)


def logs(ctx, p):
    items = store.db.logs.find({"pid": p["_id"]}).sort("t", -1).limit(15)
    text = "\n".join(f"{'❌' if x['level'] == 'error' else 'ℹ️'} {when(x['t'])} {esc(x['msg'][:150])}" for x in items)
    ctx.view(head(p, "گزارش") + (text or "خطایی ثبت نشده."), [[B("⬅️ اتصال‌ها", f"conn:{p['_id']}")]])


# ── ایجنت داخل چت: همان ایجنت مینی‌اپ، فقط با نمایش ساده ──
def chat_start(ctx, pid=""):
    p = project(ctx, pid) if pid else None
    ctx.state({"s": "ai", "pid": p["_id"] if p else ""})
    ctx.say("✨ " + ("چه تغییری می‌خواهید؟" if p else "چه رباتی می‌خواهید؟ ساده بنویسید."),
            [[B("✖️ لغو", f"p:{p['_id']}" if p else "h")]])


def chat_busy(uid):
    return any(j["uid"] == uid and j.get("chat") and not j["done"] for j in list(webapp.AIJOBS.values()))


def chat_build(ctx, st, text):
    if not ai_pool.order():
        return ctx.say("هوش مصنوعی هنوز تنظیم نشده است.")
    if not text:
        return ctx.say("درخواست را به‌صورت متن بنویسید.")
    if chat_busy(ctx.uid):
        return ctx.say("درخواست قبلی هنوز در حال ساخت است…")
    p = project(ctx, st["pid"]) if st.get("pid") else None
    if st.get("pid") and not p:
        ctx.state(None)
        return home(ctx)
    fresh = not p
    if fresh:
        if store.db.projects.count_documents({"owner": ctx.uid}) >= config.MAX_PROJECTS:
            return ctx.say(f"سقف {config.MAX_PROJECTS} ربات پر است.", [[B("🤖 ربات‌های من", "my:0")]])
        nodes = webapp.compile_graph({"N": {                 # همان ربات خالیِ مینی‌اپ
            "n1": {"k": "start", "text": "/start", "out": [{"to": "n2"}]},
            "n2": {"k": "msg", "text": "سلام! خوش آمدید", "out": [{"to": None}]}}})
        p = {"_id": store.new_id(), "owner": ctx.uid, "name": "ربات من", "about": "", "nodes": nodes,
             "seq": 2, "updated": time.time()}
        store.db.projects.insert_one(dict(p))
    request = (st["asked"] + "\nپاسخ کاربر: " + text if st.get("asked") else text)[-6000:]
    nodes = copy.deepcopy(p["nodes"])
    job = {"uid": ctx.uid, "pid": p["_id"], "text": "", "v": 0, "dv": 0, "draft": None, "done": False,
           "result": None, "at": time.time(), "chat": True, "start": copy.deepcopy(nodes)}
    webapp.AIJOBS[store.new_id()] = job
    ctx.say("⏳ در حال ساخت…")
    threading.Thread(target=chat_work, args=(ctx, job, p, fresh, nodes, request, st.get("history") or []),
                     daemon=True).start()


def chat_work(ctx, job, p, fresh, nodes, request, history):
    pid = p["_id"]
    run = threading.Thread(target=webapp._ai_run, args=("", job, nodes, request, history, True), daemon=True)
    run.start()
    shown = ""
    while run.is_alive():
        run.join(2)
        status = job.get("status") or "⏳ در حال ساخت…"
        if job["draft"]:
            status += f"\n{len(job['draft']['N'])} بلوک"
        if run.is_alive() and status != shown and (job.get("status") or job["draft"]):
            shown = status
            ctx.view(esc(status))
    res = job["result"] or {"error": "ساخت ناتمام ماند. دوباره بفرستید."}
    changed = bool(res.get("changed"))
    if fresh and not changed:                    # چیزی ساخته نشد؛ ربات خالی در فهرست نماند
        store.db.projects.delete_one({"_id": pid, "owner": ctx.uid})
    keep = "" if fresh and not changed else pid
    if res.get("error"):
        ctx.state({"s": "ai", "pid": keep})
        return ctx.view("❌ " + esc(res["error"][:800]), [[B("🤖 ربات‌های من", "my:0")]])
    message = res.get("message", "")[:1500]
    history = (history + [{"role": "user", "content": request[:600]},
                          {"role": "assistant", "content": message[:600]}])[-4:]
    if not changed:                              # سؤال یا توضیح ایجنت؛ پاسخ کاربر ادامه‌ی همین درخواست است
        plan = res.get("plan", "")
        if plan and plan != message:
            message += "\n\n" + plan
        ctx.state({"s": "ai", "pid": keep, "asked": request[-2500:], "history": history})
        return ctx.view(esc(message), [[B("✖️ لغو", f"p:{keep}" if keep else "h")]])
    if fresh and res.get("name"):
        store.db.projects.update_one({"_id": pid}, {"$set": {"name": res["name"]}})
    ctx.state({"s": "ai", "pid": pid, "history": history})
    p = project(ctx, pid)
    rows = [[B("🔌 اتصال و تست", f"run:{pid}")]] + app_button("🛠 ادامه در ادیتور پیشرفته", f"?ai={pid}")
    rows.append([B("🤖 ربات‌های من", "my:0")] + ([] if fresh else [B("↩️ برگرداندن", f"undo:{pid}")]))
    ctx.view(f"✅ <b>{esc(p['name'])}</b> {'ساخته' if fresh else 'به‌روز'} شد\n\n{esc(message)}"
             "\n\nبرای تغییر بیشتر همین‌جا بنویسید.", rows)


def go_live(ctx, p):
    """انتشار و دادن لینک خود ربات؛ تست در همان ربات انجام می‌شود."""
    pid = p["_id"]
    ok, text = publish.publish(p)
    if not ok:
        return ctx.view("❌ " + esc(text), [[B("⚙️ اتصال‌ها", f"conn:{pid}"), B("⬅️ ربات", f"p:{pid}")]])
    return open_bot(ctx, p)


def open_bot(ctx, p):
    pid = p["_id"]
    name = store.db.bots.find_one({"pid": pid})["username"]
    rows = [[{"text": "▶️ باز کردن ربات", "url": f"https://t.me/{name}?start=test"}]]
    rows += app_button("🛠 ادامه در ادیتور پیشرفته", f"?ai={pid}")
    rows.append([B("⚙️ اتصال‌ها", f"conn:{pid}"), B("🤖 ربات‌های من", "my:0")])
    ctx.view(f"✅ ربات @{esc(name)} فعال است. بازش کنید و Start را بزنید.", rows)


def run_bot(ctx, p):
    pid = p["_id"]
    if any(x[0] == "error" for x in validate.check(p["nodes"])):
        return check_view(ctx, p)
    rec = store.db.bots.find_one({"pid": pid})
    if not rec:
        return ctx.prompt({"s": "token", "pid": pid, "go": True},
                          "در @BotFather ربات بسازید و توکن آن را اینجا بفرستید. پیام توکن فوراً پاک می‌شود.", f"p:{pid}")
    if not rec["live"]:
        return go_live(ctx, p)
    live = store.db.versions.find_one({"pid": pid, "no": rec["live"]})
    if live and json.loads(live["nodes"]) == p["nodes"]:
        return open_bot(ctx, p)
    return confirm(ctx, "تغییرات تازه برای کاربران ربات منتشر شود؟", f"puby:{pid}", f"p:{pid}")


def on_callback(ctx, data):
    cmd, *a = data.split(":")
    st = ctx.user.get("state") or {}
    if st:
        ctx.state(None)                              # هر جابه‌جایی، ورودی نیمه‌کاره را لغو می‌کند
    if cmd == "adm" or (cmd == "models" and ctx.uid not in config.ADMIN_IDS):
        return admin_panel(ctx) if ctx.uid in config.ADMIN_IDS else home(ctx)
    if cmd == "models":
        return ai_pool.callback(ctx, a)
    if cmd == "ai":
        return chat_start(ctx, a[0] if a else "")
    if cmd == "h":
        return home(ctx)
    if cmd == "help":
        return ctx.view(HELP, [[B("🏠 خانه", "h")]])
    if cmd == "my":
        page = int(a[0])
        items = list(store.db.projects.find({"owner": ctx.uid}).sort("updated", -1))
        rows = [[B("🤖 " + p["name"], f"p:{p['_id']}")] for p in items[page * 8:page * 8 + 8]]
        pager(rows, "my", page, len(items), 8)
        rows.append([B("🏠 خانه", "h")])
        return ctx.view("🤖 <b>ربات‌های من</b>" + ("" if items else "\nهنوز پروژه‌ای ندارید."), rows)

    p = project(ctx, a[0]) if a else None
    if not p:
        return home(ctx)
    pid, r = p["_id"], a[1:]
    simple = {"p": overview, "conn": conn_view, "data": data_view, "chk": check_view, "ver": versions,
              "log": logs, "run": run_bot}
    if cmd in simple:
        return simple[cmd](ctx, p)
    if cmd == "undo":
        r = webapp.api(ctx.uid, "aiundo", {"id": pid})
        return ctx.view(esc(r.get("error") or r["message"]), [[B("⬅️ ربات", f"p:{pid}")]])
    if cmd == "ren":
        return ctx.prompt({"s": "rename_p", "pid": pid}, "نام تازه‌ی پروژه:", f"p:{pid}")
    if cmd == "about":
        return ctx.prompt({"s": "about", "pid": pid}, "توضیح ربات را بفرستید (با انتشار اعمال می‌شود):", f"p:{pid}")
    if cmd == "tok":
        return ctx.prompt({"s": "token", "pid": pid}, "توکن ربات را بفرستید. پیام توکن بلافاصله پاک می‌شود.", f"conn:{pid}")
    if cmd == "del":
        return confirm(ctx, "پروژه با همه‌ی داده‌ها و نسخه‌ها حذف شود؟", f"dely:{pid}", f"p:{pid}")
    if cmd == "dely":
        publish.disconnect(p)
        for c in (store.db.versions, store.db.records, store.db.end_users, store.db.logs):
            c.delete_many({"pid": pid})
        store.db.globals.delete_one({"_id": pid})
        store.db.projects.delete_one({"_id": pid, "owner": ctx.uid})
        return home(ctx)
    if cmd == "col":
        return collection_view(ctx, p, r[0])
    if cmd == "clr":
        return confirm(ctx, "همه‌ی رکوردهای این مجموعه پاک شود؟", f"clry:{pid}:{r[0]}", f"col:{pid}:{r[0]}")
    if cmd == "clry":
        colls = collections(pid)
        if int(r[0]) < len(colls):
            store.db.records.delete_many({"pid": pid, "coll": colls[int(r[0])]})
        return data_view(ctx, p)
    if cmd == "stop":
        return confirm(ctx, "ربات متوقف شود؟", f"stopy:{pid}", f"conn:{pid}")
    if cmd == "stopy":
        publish.stop(p)
        return conn_view(ctx, p)
    if cmd == "disc":
        return confirm(ctx, "اتصال ربات قطع و توکن حذف شود؟", f"discy:{pid}", f"conn:{pid}")
    if cmd == "discy":
        publish.disconnect(p)
        return conn_view(ctx, p)
    if cmd == "pub":
        if any(x[0] == "error" for x in validate.check(p["nodes"])):
            return check_view(ctx, p)
        return confirm(ctx, "نسخه‌ی فعلی برای کاربران ربات منتشر شود؟", f"puby:{pid}", f"p:{pid}")
    if cmd == "puby":
        return go_live(ctx, p)
    if cmd == "v":
        no = r[0]
        return ctx.view(head(p, f"نسخه {no}"), [[B("⏪ فعال‌کردن روی ربات", f"rb:{pid}:{no}")],
                                                [B("📥 برگرداندن به پیش‌نویس", f"rs:{pid}:{no}")], [B("⬅️ نسخه‌ها", f"ver:{pid}")]])
    if cmd == "rb":
        return confirm(ctx, f"نسخه {r[0]} روی ربات فعال شود؟", f"rby:{pid}:{r[0]}", f"ver:{pid}")
    if cmd == "rby":
        ok, text = publish.rollback(p, int(r[0]))
        return ctx.view(("✅ " if ok else "❌ ") + esc(text), [[B("⬅️ پروژه", f"p:{pid}")]])
    if cmd == "rs":
        return confirm(ctx, "پیش‌نویس فعلی با این نسخه جایگزین شود؟", f"rsy:{pid}:{r[0]}", f"ver:{pid}")
    if cmd == "rsy":
        v = store.db.versions.find_one({"pid": pid, "no": int(r[0])})
        if v:
            p["nodes"] = json.loads(v["nodes"])
            p["seq"] = max([p["seq"]] + [int(x[1:]) for x in p["nodes"]])
            save(p)
        return overview(ctx, p)
    home(ctx)


def on_message(ctx, msg):
    text = (msg.get("text") or "").strip()
    st = ctx.user.get("state") or {}
    if text.startswith("/"):
        parts = text.split()
        if ctx.uid in config.ADMIN_IDS and parts[0] in ("/admin", "/block", "/unblock"):
            if len(parts) > 1 and parts[1].isdigit():
                store.db.users.update_one({"_id": int(parts[1])}, {"$set": {"blocked": parts[0] == "/block"}})
            return ctx.say(f"کاربران: {store.db.users.count_documents({})}\nپروژه‌ها: {store.db.projects.count_documents({})}\n"
                           f"ربات‌های وصل: {store.db.bots.count_documents({})}\nصف: {store.db.queue.count_documents({'status': 'queued'})}"
                           "\n\n/block آیدی — /unblock آیدی")
        if ctx.uid in config.ADMIN_IDS and parts[0] == "/models":
            return ai_pool.panel(ctx)
        if ctx.uid in config.ADMIN_IDS and parts[0] == "/gaps":
            return reports.panel(ctx)
        if parts[0] in ("/app", "/studio"):
            if not config.BASE_URL.startswith("https://"):
                return ctx.say("BASE_URL تنظیم نشده است.")
            return ctx.say("📱 استودیوی تصویری — با دکمهٔ پایین در همین چت باز می‌شود (چت دیده می‌ماند).",
                           [[{"text": "📱 باز کردن مینی‌اپ", "web_app": {"url": config.BASE_URL + "/app"}}]])
        ctx.state(None)
        return home(ctx)
    if not st:
        return home(ctx)
    if st["s"] == "prov":
        return ai_pool.wizard(ctx, st, msg)
    if st["s"] == "ai":
        return chat_build(ctx, st, text)
    p = project(ctx, st["pid"])
    if not p:
        ctx.state(None)
        return home(ctx)
    if st["s"] == "token":
        ctx.bot.call("deleteMessage", chat_id=ctx.chat, message_id=msg["message_id"])
        ok, result = publish.connect(p, text)
        ctx.state(None)
        if ok and st.get("go"):
            ctx.mid = None
            return go_live(ctx, p)
        return ctx.say(("✅ " if ok else "❌ ") + esc(result), [[B("🔌 اتصال‌ها", f"conn:{p['_id']}")]])
    if text and st["s"] in ("rename_p", "about"):
        p["name" if st["s"] == "rename_p" else "about"] = text[:40 if st["s"] == "rename_p" else 512]
        save(p)
        ctx.state(None)
        return overview(ctx, p)
    if st["s"] not in ("rename_p", "about"):     # وضعیت قدیمی ویرایشگر حذف‌شده
        ctx.state(None)
        return home(ctx)
    ctx.say("متن بفرستید یا لغو کنید.", [[B("✖️ لغو", f"p:{p['_id']}")]])


def handle(bot, update):
    cq = update.get("callback_query")
    msg = cq.get("message") if cq else update.get("message")
    if not msg or msg["chat"]["type"] != "private":
        return
    who = (cq or msg)["from"]
    uid = who["id"]
    user = store.db.users.find_one({"_id": uid})
    if not user:
        user = {"_id": uid, "mode": "simple", "state": None, "name": who.get("first_name", "")[:40], "joined": time.time()}
        try:
            store.db.users.insert_one(dict(user))
        except store.DuplicateKeyError:
            user = store.db.users.find_one({"_id": uid})
    if cq:
        bot.call("answerCallbackQuery", callback_query_id=cq["id"])
    if user.get("blocked"):
        return
    ctx = Ctx(bot, user, msg["chat"]["id"], msg["message_id"] if cq else None)
    if cq:
        on_callback(ctx, cq.get("data") or "")
    else:
        on_message(ctx, msg)
