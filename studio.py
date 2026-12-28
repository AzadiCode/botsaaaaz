"""روتر استودیو: خانه، پروژه‌ها، انتشار، نسخه‌ها، داده‌ها و مدیریت."""
import ai_builder
import ai_pool
import preview
import re
import json, time, datetime
import config, editor, sim, publish, validate, templates, registry
import db as store
from tg import esc
from ui import B, Ctx, project, save, head, pager

HELP = ("📖 <b>راهنما</b>\n\n۱) «ساخت با هوش مصنوعی» را بزنید و ساده بنویسید چه رباتی می‌خواهید.\n"
        "۲) در «استودیوی تصویری» بلوک‌ها را ببینید و تغییر دهید.\n۳) توکن BotFather را وصل و منتشر کنید.")


MANUAL = bool(config.env("MANUAL_EDITOR"))     # ویرایشگر دستی چت؛ پیش‌فرض خاموش
OLD = {"new", "tpl", "acct", "mode", "tree", "ls", "n", "add", "mk", "co", "ct", "f", "cv", "cp", "dl", "dly",
       "pv", "bt", "ba", "bb", "bc", "bcol", "bg", "bm", "be", "bs", "bn", "bu", "br", "bd"}


def admin_panel(ctx):
    d = store.db
    ctx.view(f"🛡 <b>پنل ادمین</b>\nکاربران: {d.users.count_documents({})}\nپروژه‌ها: {d.projects.count_documents({})}\n"
             f"ربات‌های وصل: {d.bots.count_documents({})}\nصف: {d.queue.count_documents({'status': 'queued'})}\n\n"
             "مسدودکردن: <code>/block آیدی</code> — <code>/unblock آیدی</code>",
             [[B("🧠 مدیریت مدل‌ها", "models:show")], [B("🧩 کمبودهای موتور", "models:gaps")],
              [B("🔄 تازه‌سازی", "adm"), B("🏠 خانه", "h")]])


def when(t):
    return datetime.datetime.fromtimestamp(t, datetime.timezone.utc).strftime("%Y-%m-%d %H:%M")


def home(ctx):
    rows = [[B("✨ ساخت با هوش مصنوعی", "ai:")]]
    if config.BASE_URL.startswith("https://"):
        rows.append([{"text": "📱 استودیوی تصویری", "web_app": {"url": config.BASE_URL + "/app"}}])
    rows.append([B("🤖 ربات‌های من", "my:0"), B("📖 راهنما", "help")])
    last = ctx.user.get("last")
    if last and project(ctx, last):
        rows.insert(2, [B("⏯ ادامه‌ی آخرین پروژه", f"p:{last}")])
    if ctx.uid in config.ADMIN_IDS:
        rows.append([B("🛡 پنل ادمین", "adm")])
    if MANUAL:
        rows += [[B("➕ ساخت دستی", "new"), B("⚙️ تنظیمات", "acct")]]
    ctx.view("🏠 <b>استودیوی ربات‌ساز</b>\nربات تلگرام خودتان را همین‌جا بسازید.", rows)


def overview(ctx, p):
    pid = p["_id"]
    store.db.users.update_one({"_id": ctx.uid}, {"$set": {"last": pid}})
    rec = store.db.bots.find_one({"pid": pid})
    status = "وصل نشده" if not rec else f"@{esc(rec['username'])} — " + (f"فعال (نسخه {rec['live']})" if rec["live"] else "منتشرنشده")
    errors = sum(1 for x in validate.check(p["nodes"]) if x[0] == "error")
    rows = [[B("🤖 تغییر و عیب‌یابی با هوش مصنوعی", f"ai:{pid}")],
            [B("🌳 ساختار ربات", f"tree:{pid}:0")],
            [B("💬 پیام‌ها و دکمه‌ها", f"ls:{pid}:msg:0"), B("🔀 منطق", f"ls:{pid}:logic:0")],
            [B("🗃 داده‌ها", f"data:{pid}"), B("🔌 اتصال‌ها", f"conn:{pid}")],
            [B("🧪 تست", f"sim:{pid}"), B("✅ اعتبارسنجی", f"chk:{pid}")],
            [B("🚀 انتشار", f"pub:{pid}"), B("🕘 نسخه‌ها", f"ver:{pid}")],
            [B("✏️ نام", f"ren:{pid}"), B("📝 توضیح ربات", f"about:{pid}")],
            [B("📑 کپی پروژه", f"dup:{pid}"), B("🗑 حذف", f"del:{pid}")],
            [B("🏠 خانه", "h")]]
    if not MANUAL:
        rows = [r for r in rows if not r[0].get("callback_data", "").startswith(("tree:", "ls:"))]
        if config.BASE_URL.startswith("https://"):
            rows.insert(1, [{"text": "📱 ویرایش تصویری", "web_app": {"url": config.BASE_URL + "/app"}}])
    ctx.view(head(p, "نمای کلی") + f"ربات: {status}\nبخش‌ها: {len(p['nodes'])}\nخطاهای فعلی: {errors}", rows)


def create(ctx, name, nodes):
    if store.db.projects.count_documents({"owner": ctx.uid}) >= config.MAX_PROJECTS:
        return ctx.view(f"سقف {config.MAX_PROJECTS} پروژه پر است.", [[B("🏠 خانه", "h")]])
    p = {"_id": store.new_id(), "owner": ctx.uid, "name": name[:40], "about": "", "nodes": nodes,
         "seq": max(int(x[1:]) for x in nodes), "updated": time.time()}
    store.db.projects.insert_one(dict(p))
    overview(ctx, p)


def confirm(ctx, text, yes, no):
    ctx.view("⚠️ " + text, [[B("✅ بله", yes), B("✖️ خیر", no)]])


def check_view(ctx, p):
    pid = p["_id"]
    problems = validate.check(p["nodes"])
    lines = [("❌ " if level == "error" else "⚠️ ") + (f"بخش {nid[1:]}: " if nid else "") + esc(msg)
             for level, nid, msg in problems[:20]]
    ids = list(dict.fromkeys(nid for _, nid, _ in problems if nid))[:8]
    rows = [[B(f"🔧 رفع بخش {x[1:]}", f"n:{pid}:{x}")] for x in ids]
    rows.append([B("⬅️ پروژه", f"p:{pid}")])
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
    rows += [([B("🌐 درخواست‌های API", f"ls:{pid}:api:0")] if MANUAL else []) + [B("🧾 گزارش خطاها", f"log:{pid}")], [B("⬅️ پروژه", f"p:{pid}")]]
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


def on_callback(ctx, data):
    cmd, *a = data.split(":")
    st = ctx.user.get("state") or {}
    if cmd == "s":                                   # دکمه‌ی داخل شبیه‌ساز
        p = project(ctx, a[0])
        if p and st.get("s") == "sim" and st["pid"] == a[0]:
            sim.feed(ctx.__class__(ctx.bot, ctx.user, ctx.chat), p, json.loads(st["data"]), {"button": (a[1], int(a[2]), int(a[3]))})
        return
    if st:
        ctx.state(None)                              # هر جابه‌جایی، ورودی نیمه‌کاره را لغو می‌کند
    if cmd == "adm" or (cmd == "models" and ctx.uid not in config.ADMIN_IDS):
        return admin_panel(ctx) if ctx.uid in config.ADMIN_IDS else home(ctx)
    if not MANUAL and cmd in OLD:
        p = project(ctx, a[0]) if a else None
        return overview(ctx, p) if p else home(ctx)
    if cmd == "ai":
        return ai_builder.start(ctx, a[0])
    if cmd == "models":
        return ai_pool.callback(ctx, a)
    if cmd == "ag":
        return ai_builder.action(ctx, a[0], st)
    if cmd == "undo":
        return ai_builder.undo(ctx, a[0])
    if cmd == "h":
        return home(ctx)
    if cmd == "help":
        return ctx.view(HELP, [[B("🏠 خانه", "h")]])
    if cmd in ("acct", "mode"):
        if cmd == "mode":
            ctx.user["mode"] = "simple" if ctx.pro else "pro"
            store.db.users.update_one({"_id": ctx.uid}, {"$set": {"mode": ctx.user["mode"]}})
        return ctx.view(f"⚙️ <b>تنظیمات</b>\nحالت ویرایشگر: {'حرفه‌ای' if ctx.pro else 'ساده'}",
                        [[B("🔄 تغییر حالت", "mode")], [B("🏠 خانه", "h")]])
    if cmd == "new":
        return ctx.view("📋 <b>قالب را انتخاب کنید:</b>",
                        [[B(t, f"tpl:{k}")] for k, (t, _) in templates.TEMPLATES.items()] + [[B("🏠 خانه", "h")]])
    if cmd == "tpl" and a[0] in templates.TEMPLATES:
        return ctx.prompt({"s": "name", "tpl": a[0]}, "نام پروژه را بفرستید:", "h")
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
              "log": logs, "sim": sim.start}
    if cmd in simple:
        return simple[cmd](ctx, p)
    if cmd == "simx":
        ctx.bot.call("sendMessage", chat_id=ctx.chat, text="تست تمام شد.", reply_markup={"remove_keyboard": True})
        ctx.mid = None
        return overview(ctx, p)
    if cmd == "tree":
        return editor.tree(ctx, p, int(r[0]))
    if cmd == "ls":
        return editor.node_list(ctx, p, r[0], int(r[1]))
    if cmd == "n":
        return editor.node_view(ctx, p, r[0])
    if cmd == "add":
        return editor.add_menu(ctx, p, r[0], r[1])
    if cmd == "mk":
        return editor.make(ctx, p, *r)
    if cmd == "co":
        return editor.connect_menu(ctx, p, r[0], r[1], int(r[2]) if len(r) > 2 else 0)
    if cmd == "ct":
        return editor.connect(ctx, p, *r)
    if cmd == "f":
        return editor.ask_field(ctx, p, *r)
    if cmd == "cv":
        return editor.set_choice(ctx, p, *r)
    if cmd == "cp":
        return editor.copy_node(ctx, p, r[0])
    if cmd == "dl":
        return confirm(ctx, f"بخش {r[0][1:]} حذف شود؟", f"dly:{pid}:{r[0]}", f"n:{pid}:{r[0]}")
    if cmd == "dly":
        return editor.delete_node(ctx, p, r[0])
    if cmd == "pv" and r[0] in p["nodes"]:
        import engine
        state = engine.fresh_state()
        state["vars"].update(first_name=ctx.user.get("name", ""), user_id=ctx.uid)
        node = p["nodes"][r[0]]
        io = sim.SimIO(ctx, {}, "preview")
        io.send(node, engine.render(node["cfg"].get("text"), state, {}), engine.keyboard(node, state, {}))
        ctx.mid = None
        return editor.node_view(ctx, p, r[0], "👁 پیش‌نمایش بالا فرستاده شد.")
    if cmd == "bt":
        return editor.buttons(ctx, p, r[0])
    if cmd == "ba":
        return ctx.prompt({"s": "newbtn", "pid": pid, "nid": r[0]}, "نام دکمه را بفرستید:", f"bt:{pid}:{r[0]}")
    if cmd == "bb":
        return editor.button_view(ctx, p, *r)
    if cmd == "bc":
        return editor.color_menu(ctx, p, *r)
    if cmd == "bcol":
        return editor.set_color(ctx, p, *r)
    if cmd == "bg":
        return editor.action_menu(ctx, p, *r)
    if cmd == "bm":
        return editor.action_new(ctx, p, *r)
    if cmd == "be":
        nid, i, j, page = r
        rows = editor.targets(ctx, p, nid, None, lambda t: f"bs:{pid}:{nid}:{i}:{j}:{t}", int(page), f"be:{pid}:{nid}:{i}:{j}")
        return ctx.view(head(p, "مقصد دکمه"), rows + [[B("⬅️ برگشت", f"bg:{pid}:{nid}:{i}:{j}")]])
    if cmd == "bs":
        return editor.set_action(ctx, p, r[0], r[1], r[2], go=r[3])
    if cmd in ("bn", "bu"):
        kind, text = ("rename", "نام تازه‌ی دکمه:") if cmd == "bn" else ("url", "لینک (https://…) را بفرستید:")
        return ctx.prompt({"s": kind, "pid": pid, "nid": r[0], "i": r[1], "j": r[2]}, text, f"bb:{pid}:{':'.join(r)}")
    if cmd == "br":
        return editor.move_row(ctx, p, *r)
    if cmd == "bd":
        return editor.delete_button(ctx, p, *r)
    if cmd == "ren":
        return ctx.prompt({"s": "rename_p", "pid": pid}, "نام تازه‌ی پروژه:", f"p:{pid}")
    if cmd == "about":
        return ctx.prompt({"s": "about", "pid": pid}, "توضیح ربات را بفرستید (با انتشار اعمال می‌شود):", f"p:{pid}")
    if cmd == "tok":
        return ctx.prompt({"s": "token", "pid": pid}, "توکن ربات را بفرستید. پیام توکن بلافاصله پاک می‌شود.", f"conn:{pid}")
    if cmd == "dup":
        return create(ctx, "کپی " + p["name"], p["nodes"])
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
        ok, text = publish.publish(p)
        return ctx.view(("✅ " if ok else "❌ ") + esc(text), [[B("🔌 اتصال‌ها", f"conn:{pid}"), B("⬅️ پروژه", f"p:{pid}")]])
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
        if parts[0] == "/start" and len(parts) > 1 and parts[1].startswith("e-") and MANUAL:
            ctx.bot.call("deleteMessage", chat_id=ctx.chat, message_id=msg["message_id"])
            _, pid, nid, *btn = parts[1].split("-") + [""] * (len(parts[1].split("-")) < 3)
            p = project(ctx, pid)
            if not p or nid not in p["nodes"]:
                return ctx.say("این بخش دیگر وجود ندارد.")
            if len(btn) == 2 and all(x.isdigit() for x in btn):
                r, j = int(btn[0]), int(btn[1])
                rows = p["nodes"][nid].get("buttons", [])
                if r < len(rows) and j < len(rows[r]):
                    return editor.button_view(ctx, p, nid, r, j)
            return editor.node_view(ctx, p, nid)
        if ctx.uid in config.ADMIN_IDS and parts[0] in ("/admin", "/block", "/unblock"):
            if len(parts) > 1 and parts[1].isdigit():
                store.db.users.update_one({"_id": int(parts[1])}, {"$set": {"blocked": parts[0] == "/block"}})
            return ctx.say(f"کاربران: {store.db.users.count_documents({})}\nپروژه‌ها: {store.db.projects.count_documents({})}\n"
                           f"ربات‌های وصل: {store.db.bots.count_documents({})}\nصف: {store.db.queue.count_documents({'status': 'queued'})}"
                           "\n\n/block آیدی — /unblock آیدی")
        if ctx.uid in config.ADMIN_IDS and parts[0] == "/models":
            return ai_pool.panel(ctx)
        if ctx.uid in config.ADMIN_IDS and parts[0] == "/gaps":
            return ctx.say(ai_builder.gaps_text())
        if st.get("s") == "sim":
            p = project(ctx, st["pid"])
            if p and parts[0] not in ("/menu", "/exit"):
                return sim.feed(ctx, p, json.loads(st["data"]), {"text": text})
        ctx.state(None)
        return home(ctx)
    if not st:
        return home(ctx)
    if st["s"] == "prov":
        return ai_pool.wizard(ctx, st, msg)
    if st["s"] == "ai":
        return ai_builder.submit(ctx, st["pid"], text)
    if st["s"] == "name":
        if not text:
            return ctx.say("نام را به‌صورت متن بفرستید.")
        ctx.state(None)
        return create(ctx, text, templates.build(st["tpl"]))
    p = project(ctx, st["pid"])
    if not p:
        ctx.state(None)
        return home(ctx)
    if st["s"] == "sim":
        photo, contact = msg.get("photo"), msg.get("contact") or {}
        return sim.feed(ctx, p, json.loads(st["data"]), {"text": text or None, "photo": photo[-1]["file_id"] if photo else None,
                                                          "phone": contact.get("phone_number")})
    if st["s"] == "field":
        return editor.got_field(ctx, p, st, msg)
    if st["s"] in ("newbtn", "rename", "url"):
        return editor.got_button(ctx, p, st, msg)
    if st["s"] == "token":
        ctx.bot.call("deleteMessage", chat_id=ctx.chat, message_id=msg["message_id"])
        ok, result = publish.connect(p, text)
        ctx.state(None)
        return ctx.say(("✅ " if ok else "❌ ") + esc(result), [[B("🔌 اتصال‌ها", f"conn:{p['_id']}")]])
    if text and st["s"] in ("rename_p", "about"):
        p["name" if st["s"] == "rename_p" else "about"] = text[:40 if st["s"] == "rename_p" else 512]
        save(p)
        ctx.state(None)
        return overview(ctx, p)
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
