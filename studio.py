"""روتر استودیو: خانه، پروژه‌ها، انتشار، نسخه‌ها، داده‌ها و مدیریت."""
import reports
import ai_pool
import copy, threading, re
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


# ── ایجنت داخل چت: همان ایجنت مینی‌اپ؛ همان درخواست، تاریخچه، پاسخ، پیشنهادها و برگرداندن ──
HELLO = "سلام! من ایجنت ربات‌ساز هستم. بگو چه رباتی می‌خواهی یا چه چیزی را عوض کنم؛ خودم می‌سازم و وصل می‌کنم."
STARTERS = ["یک ربات ثبت‌نام با نام و شماره موبایل بساز", "این ربات را بررسی و اصلاح کن", "چه ربات‌هایی می‌توانم بسازم؟"]
APPROVE = "طرح بالا را تأیید می‌کنم؛ کامل بساز."


def set_agent(ctx, value):
    ctx.user["agent"] = value
    store.db.users.update_one({"_id": ctx.uid}, {"$set": {"agent": value}})


def idea_rows(ideas):
    return [[B(x[:60], f"ag:{i}")] for i, x in enumerate(ideas[:4])]


def chat_start(ctx, pid=""):
    p = project(ctx, pid) if pid else None
    pid = p["_id"] if p else ""
    old = ctx.user.get("agent") or {}
    history = old.get("history", []) if pid and old.get("pid") == pid else []   # مثل مینی‌اپ: هر ربات گفتگوی خودش
    set_agent(ctx, {"pid": pid, "history": history, "ideas": STARTERS})
    ctx.say(HELLO, idea_rows(STARTERS) + [[B("✖️ خروج", f"p:{pid}" if pid else "h")]])


def chat_job(uid):
    return next((j for j in list(webapp.AIJOBS.values())
                 if j["uid"] == uid and j.get("chat") and not j["done"] and not j.get("cancel")), None)


def chat_build(ctx, text):
    ag = ctx.user.get("agent") or {"pid": "", "history": []}
    if not ai_pool.order():
        return ctx.say("هوش مصنوعی هنوز تنظیم نشده است.")
    text = text[:6000]
    if not text:
        return ctx.say("پیام را بنویسید.")
    if chat_job(ctx.uid):
        return ctx.say("ایجنت هنوز در حال کار است.", [[B("⏹ توقف", "agstop")]])
    p = project(ctx, ag["pid"]) if ag.get("pid") else None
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
    history = (ag.get("history", []) + [{"role": "user", "content": text[:500]}])[-8:]
    nodes = copy.deepcopy(p["nodes"])
    jid = store.new_id()
    job = {"uid": ctx.uid, "pid": p["_id"], "text": "", "v": 0, "dv": 0, "draft": None, "done": False,
           "result": None, "at": time.time(), "chat": True, "start": copy.deepcopy(nodes)}
    webapp.AIJOBS[jid] = job
    set_agent(ctx, {"pid": "" if fresh else p["_id"], "history": history, "job": jid})
    ctx.say("ایجنت در حال فکر کردن…", [[B("⏹ توقف", "agstop")]])
    threading.Thread(target=chat_work, args=(ctx, jid, job, p, fresh, nodes, text, history),
                     name="chat_work", daemon=True).start()


def diff_rows(old, new):
    """ردیف‌های «تازه/تغییر» به ترتیب مسیر ربات، مثل پنل ایجنت مینی‌اپ."""
    order, todo = [], [i for i, n in new.items() if n["type"] in registry.TRIGGERS]
    while todo:
        i = todo.pop(0)
        if i in new and i not in order:
            order.append(i)
            n = new[i]
            todo += [t for v in n.get("next", {}).values() for t in (v if isinstance(v, list) else [v])]
            todo += [b.get("go") for r in n.get("buttons", []) for b in r]
    order += [i for i in new if i not in order]
    same = lambda n: {k: v for k, v in n.items() if k != "grp"}
    items = [(i, "تازه") for i in order if i not in old]
    items += [(i, "تغییر") for i in order if i in old and same(old[i]) != same(new[i])]
    lines = []
    for i, tag in items[:14]:
        label = re.sub(r"</?[a-z][^<>]*>", "", str(webapp.shown(new[i]) or registry.title(new[i])))
        lines.append(f"• {esc(' '.join(label.split())[:42])} — <i>{tag}</i>")
    if len(items) > 14:
        lines.append(f"و {len(items) - 14} بلوک دیگر")
    return "\n".join(lines)


def chat_work(ctx, jid, job, p, fresh, nodes, text, history):
    pid = p["_id"]
    run = threading.Thread(target=webapp._ai_run, args=(jid, job, nodes, text, history, True), daemon=True)
    run.start()
    shown = ""
    while run.is_alive() and not job.get("cancel"):
        run.join(1.5)
        raw = job["text"]
        live = next((x for x in (webapp._partial(raw, k) for k in ("reply", "plan", "question")) if x.strip()), "")
        view = "\n\n".join(x for x in (live, job.get("status") or ("دارم نقشه را می‌کشم…" if job["draft"] else "")) if x)
        if run.is_alive() and view and view != shown and not job.get("cancel"):
            shown = view
            ctx.view(esc(view), [[B("⏹ توقف", "agstop")]])
    res = {"error": "متوقف شد."} if job.get("cancel") else job["result"] or {"error": "پاسخ نامعتبر بود."}
    changed = bool(res.get("changed"))
    if fresh and not changed:                    # چیزی ساخته نشد؛ ربات خالی در فهرست نماند
        store.db.projects.delete_one({"_id": pid, "owner": ctx.uid})
        pid = ""
    if fresh and changed and res.get("name"):
        store.db.projects.update_one({"_id": pid}, {"$set": {"name": res["name"]}})
    ideas = res.get("next") or []
    message = res.get("message", "").split("🔎")[0].replace("⚠️", "").strip()[:1500] or "انجام شد."
    plan = res.get("plan", "")
    if job.get("cancel"):
        said = None
    elif res.get("error"):
        said = "خطا: " + res["error"]
    else:
        said = message if changed else message + ("\n" + plan if plan else "")
    if said:
        history = (history + [{"role": "assistant", "content": said[:1200]}])[-8:]
    current = (store.db.users.find_one({"_id": ctx.uid}) or {}).get("agent") or {}
    if current.get("job") == jid:                # اگر کاربر گفتگو را عوض نکرده باشد
        set_agent(ctx, {"pid": pid, "history": history, "ideas": ideas})
    menu = [[B("🤖 ربات‌های من", "my:0")]]
    if res.get("error"):
        return ctx.view(esc(res["error"][:800]), idea_rows(ideas) + menu)
    if not changed:
        rows = []
        if plan:
            if plan != message:
                message += "\n\n" + plan
            rows.append([B("همین را بساز", "ag:ok"), B("لغو", "ag:no")])
        return ctx.view(esc(message), rows + idea_rows(ideas) + menu)
    new = project(ctx, pid)["nodes"]
    rows = [[B("↩️ برگرداندن", f"undo:{pid}")], [B("🔌 اتصال و تست", f"run:{pid}")]]
    rows += app_button("🛠 ادامه در ادیتور پیشرفته", f"?ai={pid}") + idea_rows(ideas) + menu
    ctx.view(esc(message) + "\n\n" + diff_rows(nodes, new), rows)


def chat_action(ctx, choice):
    ag = ctx.user.get("agent") or {}
    if choice == "no":
        set_agent(ctx, {**ag, "history": ag.get("history", []) + [{"role": "assistant", "content": "کاربر طرح را لغو کرد."}]})
        return ctx.view("لغو شد.")
    ideas = ag.get("ideas") or []
    if choice == "ok" and ag:
        return chat_build(ctx, APPROVE)
    if choice.isdigit() and int(choice) < len(ideas):
        return chat_build(ctx, ideas[int(choice)])
    ctx.say("این دکمه قدیمی است؛ درخواست را بنویسید.")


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
    if cmd == "ag":
        return chat_action(ctx, a[0])
    if cmd == "agstop":
        job = chat_job(ctx.uid)
        if job:
            job["cancel"] = True
        return
    if cmd == "h":
        set_agent(ctx, None)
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
        ag = ctx.user.get("agent")
        if ag and not r.get("error"):
            set_agent(ctx, {**ag, "history": (ag.get("history", []) + [{"role": "assistant", "content": r["message"]}])[-8:]})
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
        set_agent(ctx, None)
        return home(ctx)
    if not st:                                   # گفتگوی باز با ایجنت
        return chat_build(ctx, text) if ctx.user.get("agent") else home(ctx)
    if st["s"] == "prov":
        return ai_pool.wizard(ctx, st, msg)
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
