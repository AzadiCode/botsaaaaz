"""ویرایشگر Workflow: نقشه‌ی متنی، صفحه‌ی بخش، فیلدها، دکمه‌ها و اتصال‌ها."""
import copy, re
import config, registry, engine, preview
from tg import esc, to_html
from ui import B, project, save, head, pager

NEW_TYPES = ["message", "ask", "condition", "branch", "command", "text", "set", "save", "load", "erase", "api", "delay", "notify", "pay", "sub"]
PRO_TYPES = {"set", "api", "sub", "erase"}
STYLES = {"success": "🟢 سبز", "primary": "🔵 آبی", "danger": "🔴 قرمز"}
DOTS = {"success": "🟢 ", "primary": "🔵 ", "danger": "🔴 "}


def label(n):
    return f"{registry.title(n).split()[0]} {n['id'][1:]}. {registry.summary(n)}"


def order(nodes):
    return sorted(nodes, key=lambda x: int(x[1:]))


def tree(ctx, p, page=0):
    """نمای درختی لاتین، مثل پیش‌نمایش هوش مصنوعی؛ هر برچسب لینک به تنظیمات همان بخش است."""
    pid = p["_id"]
    text = preview.render(p["nodes"], link=preview.linker(ctx, pid), done=True) if p["nodes"] else ""
    ids = order(p["nodes"])
    size = 8
    rows = []
    chunk = ids[page * size:(page + 1) * size]
    for k in range(0, len(chunk), 2):
        rows.append([B(preview.tag(p["nodes"][x], x), f"n:{pid}:{x}") for x in chunk[k:k + 2]])
    pager(rows, f"tree:{pid}", page, len(ids), size)
    rows.append([B("➕ بخش تازه", f"add:{pid}:-:-")])
    rows.append([B("⬅️ پروژه", f"p:{pid}")])
    ctx.view(head(p, "ساختار ربات") + (text or "خالی") + "\n\nهر بخش را از برچسب یا دکمه‌های بالا انتخاب کنید.", rows)


def node_list(ctx, p, kind, page=0):
    want = {"msg": ("message",), "logic": ("condition", "branch", "set", "delay", "sub"), "api": ("api",)}[kind]
    title = {"msg": "پیام‌ها و دکمه‌ها", "logic": "منطق و شرط‌ها", "api": "اتصال‌های API"}[kind]
    ids = [x for x in order(p["nodes"]) if p["nodes"][x]["type"] in want]
    rows = [[B(label(p["nodes"][x]), f"n:{p['_id']}:{x}")] for x in ids[page * 8:page * 8 + 8]]
    pager(rows, f"ls:{p['_id']}:{kind}", page, len(ids), 8)
    rows += [[B("➕ بخش تازه", f"add:{p['_id']}:-:-")], [B("⬅️ پروژه", f"p:{p['_id']}")]]
    ctx.view(head(p, title) + (f"{len(ids)} مورد" if ids else "هنوز موردی نیست."), rows)


def show_value(kind, v):
    if v in (None, ""):
        return "—"
    if kind.startswith("choice:"):
        return dict(x.split("=") for x in kind[7:].split(",")).get(v, v)
    if kind == "media":
        return {"photo": "عکس", "video": "ویدئو", "document": "فایل", "audio": "صدا", "voice": "ویس"}[v["kind"]]
    if kind == "html":
        v = re.sub(r"<[^>]+>", "", v)
        return v[:300]
    return esc(str(v)[:300])


def node_view(ctx, p, nid, note=""):
    n = p["nodes"].get(nid)
    if not n:
        return tree(ctx, p)
    pid, spec, c = p["_id"], registry.NODES[n["type"]], n["cfg"]
    text = head(p, f"{spec['title']} {nid[1:]}") + (note + "\n\n" if note else "")
    text += f"<i>{spec['what']}</i>\n"
    if ctx.pro:
        text += f"ورودی: {spec['input']}\nخروجی: {spec['output']}\n"
    rows = []
    for key, lab, kind, pro, req in spec["fields"]:
        if pro and not ctx.pro:
            continue
        value = c.get(key)
        if kind.startswith("choice:") and not value:
            value = kind[7:].split("=")[0]
        text += f"\n<b>{lab}:</b> {show_value(kind, value)}"
        rows.append([B(f"✏️ {lab.split('(')[0]}", f"f:{pid}:{nid}:{key}")])
    sources = [x[1:] for x, m in p["nodes"].items() if any(t == nid for _, t in registry.edges(m))]
    if n["type"] not in registry.TRIGGERS:
        text += "\n\n<b>از کجا می‌آید:</b> " + ("بخش " + "، ".join(sources) if sources else "هیچ‌جا (وصل نیست)")
    for port, plab in spec["ports"].items():
        if port == "error" and not ctx.pro and not n["next"].get(port):
            continue
        t = n["next"].get(port)
        dest = label(p["nodes"][t]) if t in p["nodes"] else "—"
        text += f"\n<b>{plab} →</b> {esc(dest)}"
        rows.append([B(f"🔗 {plab}", f"co:{pid}:{nid}:{port}")] +
                    ([B("رفتن ↘️", f"n:{pid}:{t}")] if t in p["nodes"] else []))
    if "error" not in spec["ports"] or not n["next"].get("error"):
        text += "\nدر خطا: اجرا متوقف و در گزارش خطاها ثبت می‌شود." if "error" in spec["ports"] else ""
    if n["type"] == "message":
        rows.append([B("🔘 دکمه‌ها", f"bt:{pid}:{nid}"), B("👁 پیش‌نمایش", f"pv:{pid}:{nid}")])
    rows.append([B("📄 کپی", f"cp:{pid}:{nid}"), B("🗑 حذف", f"dl:{pid}:{nid}")])
    rows.append([B("🌳 نقشه", f"tree:{pid}:0"), B("⬅️ پروژه", f"p:{pid}")])
    ctx.view(text, rows)


def add_menu(ctx, p, src, port):
    pid = p["_id"]
    types = [t for t in NEW_TYPES if (ctx.pro or t not in PRO_TYPES) and (src == "-" or t not in registry.TRIGGERS)]
    btns = [B(registry.NODES[t]["title"], f"mk:{pid}:{t}:{src}:{port}") for t in types]
    rows = [btns[i:i + 2] for i in range(0, len(btns), 2)]
    rows.append([B("⬅️ برگشت", f"n:{pid}:{src}" if src != "-" else f"tree:{pid}:0")])
    ctx.view(head(p, "بخش تازه") + "چه کاری انجام دهد؟", rows)


def new_node(p, type_, cfg=None):
    if len(p["nodes"]) >= config.MAX_NODES:
        return None
    p["seq"] += 1
    nid = f"n{p['seq']}"
    p["nodes"][nid] = {"id": nid, "type": type_, "cfg": cfg or {}, "next": {}, "buttons": []}
    return nid


def make(ctx, p, type_, src, port):
    nid = new_node(p, type_) if type_ in registry.NODES else None
    if not nid:
        return ctx.view("سقف تعداد بخش‌ها پر است.", [[B("⬅️ نقشه", f"tree:{p['_id']}:0")]])
    n = p["nodes"].get(src)
    if n and port in registry.NODES[n["type"]]["ports"]:
        n["next"][port] = nid
    save(p)
    node_view(ctx, p, nid, "✅ ساخته شد. حالا تنظیمش کنید.")


def targets(ctx, p, nid, back, make_data, page=0, prefix=""):
    """فهرست مقصدها. make_data(target) داده‌ی دکمه را می‌سازد."""
    ids = [x for x in order(p["nodes"]) if x != nid and p["nodes"][x]["type"] not in registry.TRIGGERS]
    rows = [[B(label(p["nodes"][x]), make_data(x))] for x in ids[page * 8:page * 8 + 8]]
    pager(rows, prefix, page, len(ids), 8)
    return rows


def connect_menu(ctx, p, nid, port, page=0):
    pid = p["_id"]
    rows = [[B("➕ بخش تازه", f"add:{pid}:{nid}:{port}")]]
    rows += targets(ctx, p, nid, None, lambda t: f"ct:{pid}:{nid}:{port}:{t}", page, f"co:{pid}:{nid}:{port}")
    rows.append([B("✂️ قطع اتصال", f"ct:{pid}:{nid}:{port}:-"), B("⬅️ برگشت", f"n:{pid}:{nid}")])
    ctx.view(head(p, "اتصال") + "مقصد را انتخاب کنید:", rows)


def connect(ctx, p, nid, port, target):
    n = p["nodes"].get(nid)
    if n and port in registry.NODES[n["type"]]["ports"]:
        if target in p["nodes"]:
            n["next"][port] = target
        else:
            n["next"].pop(port, None)
        save(p)
    node_view(ctx, p, nid)


def copy_node(ctx, p, nid):
    src = p["nodes"].get(nid)
    new = src and new_node(p, src["type"])
    if new:
        p["nodes"][new].update(cfg=copy.deepcopy(src["cfg"]), buttons=copy.deepcopy(src["buttons"]),
                               next=dict(src["next"]))
        save(p)
    node_view(ctx, p, new or nid, "📄 کپی ساخته شد." if new else "کپی ممکن نشد.")


def delete_node(ctx, p, nid):
    if p["nodes"].pop(nid, None):
        for n in p["nodes"].values():
            n["next"] = {k: v for k, v in n["next"].items() if v != nid}
            for row in n["buttons"]:
                for b in row:
                    if b.get("go") == nid:
                        del b["go"]          # دکمه می‌ماند؛ اعتبارسنج هشدار می‌دهد
        save(p)
    tree(ctx, p)


# ---------- ویرایش فیلد ----------
HINTS = {"command": "نام دستور را بفرستید، مثل help (حروف انگلیسی)",
         "html": "متن را بفرستید. قالب‌بندی تلگرام (پررنگ، لینک و…) حفظ می‌شود. متغیر: {first_name}",
         "media": "یک عکس، ویدئو، فایل، صدا یا ویس بفرستید (حداکثر ۲۰ مگابایت). برای حذف «-» بفرستید.",
         "var": "نام متغیر: حرف و عدد و _ (بدون فاصله)",
         "rules": "هر خط یک شرط. عملگرها: = != > < >= <= contains empty filled\nمثال: age >= 18",
         "lines": "هر خط یک حالت. مثال:\n18\n20",
         "pairs": "هر خط: نام=مقدار\nمثال: نام={first_name}",
         "int": "یک عدد بفرستید.", "line": "مقدار را بفرستید. برای پاک‌کردن «-»."}


def ask_field(ctx, p, nid, key):
    n = p["nodes"].get(nid)
    spec = n and next((f for f in registry.NODES[n["type"]]["fields"] if f[0] == key), None)
    if not spec:
        return tree(ctx, p)
    pid, kind = p["_id"], spec[2]
    if kind.startswith("choice:"):
        rows = [[B(x.split("=")[1], f"cv:{pid}:{nid}:{key}:{x.split('=')[0]}")] for x in kind[7:].split(",")]
        return ctx.view(head(p, spec[1]), rows + [[B("⬅️ برگشت", f"n:{pid}:{nid}")]])
    current = n["cfg"].get(key)
    show = f"\n\nمقدار فعلی:\n<code>{esc(str(current))[:1500]}</code>" if current and kind != "media" else ""
    ctx.prompt({"s": "field", "pid": pid, "nid": nid, "key": key}, head(p, spec[1]) + HINTS[kind] + show, f"n:{pid}:{nid}")


def set_choice(ctx, p, nid, key, value):
    n = p["nodes"].get(nid)
    if n:
        for f in registry.NODES[n["type"]]["fields"]:
            if f[0] == key and f[2].startswith("choice:") and value in [x.split("=")[0] for x in f[2][7:].split(",")]:
                n["cfg"][key] = value
                save(p)
    node_view(ctx, p, nid)


def parse(kind, msg, ntype):
    """(مقدار, خطا)"""
    text = (msg.get("text") or "").strip()
    if kind == "media":
        if text == "-":
            return "", None
        for k in ("photo", "video", "document", "audio", "voice"):
            obj = msg.get(k)
            if obj:
                obj = obj[-1] if isinstance(obj, list) else obj
                if obj.get("file_size", 0) > 20_000_000:
                    return None, "فایل بزرگ‌تر از ۲۰ مگابایت است."
                return {"kind": k, "file_id": obj["file_id"]}, None
        return None, "یک فایل یا رسانه بفرستید."
    if not text:
        return None, "فقط متن بفرستید."
    if kind == "html":
        return to_html(msg["text"], msg.get("entities")), None
    if kind == "command":
        v = text.lstrip("/").lower()
        return (v, None) if re.fullmatch(r"[a-z0-9_]{1,32}", v) else (None, "فقط a-z، عدد و _")
    if kind == "var":
        ok = re.fullmatch(r"(g\.)?[^\W\d]\w{0,30}", text) and (ntype == "set" or not text.startswith("g."))
        return (text, None) if ok else (None, "نام نامعتبر است.")
    if kind == "int":
        v = engine.number(text)
        return (v, None) if isinstance(v, int) and 1 <= v <= 86400 else (None, "عددی بین ۱ و ۸۶۴۰۰")
    if kind == "rules":
        bad = [x for x in text.splitlines() if x.strip() and not engine.RULE.match(x)]
        return (None, "خط نامعتبر: " + esc(bad[0])) if bad else (text[:1000], None)
    if kind == "pairs" and not engine.pairs(text) and text != "-":
        return None, "قالب: نام=مقدار"
    return ("" if text == "-" else text[:1000]), None


def got_field(ctx, p, st, msg):
    n = p["nodes"].get(st["nid"])
    spec = n and next((f for f in registry.NODES[n["type"]]["fields"] if f[0] == st["key"]), None)
    if not spec:
        ctx.state(None)
        return tree(ctx, p)
    value, error = parse(spec[2], msg, n["type"])
    if error:
        return ctx.say("⚠️ " + error, [[B("✖️ لغو", f"n:{p['_id']}:{n['id']}")]])
    n["cfg"][st["key"]] = value
    save(p)
    ctx.state(None)
    node_view(ctx, p, n["id"], "✅ ذخیره شد.")


# ---------- دکمه‌ها ----------
def buttons(ctx, p, nid):
    n = p["nodes"].get(nid)
    if not n or n["type"] != "message":
        return tree(ctx, p)
    pid = p["_id"]
    rows = [[B(DOTS.get(b.get("style"), "") + b["label"] + ("" if b.get("go") or b.get("url") else " ⚠️"), f"bb:{pid}:{nid}:{i}:{j}")
             for j, b in enumerate(r)] for i, r in enumerate(n["buttons"])]
    rows += [[B("➕ دکمه‌ی تازه", f"ba:{pid}:{nid}")], [B("⬅️ برگشت", f"n:{pid}:{nid}")]]
    ctx.view(head(p, f"دکمه‌های پیام {nid[1:]}") + "چینش دقیقاً مثل پایین است. برای تنظیم، دکمه را بزنید.", rows)


def button_at(p, nid, i, j):
    try:
        return p["nodes"][nid]["buttons"][int(i)][int(j)]
    except (KeyError, IndexError, ValueError):
        return None


def button_view(ctx, p, nid, i, j):
    b = button_at(p, nid, i, j)
    if not b:
        return buttons(ctx, p, nid)
    pid, key = p["_id"], f"{nid}:{i}:{j}"
    if b.get("url"):
        action = "باز کردن لینک " + esc(b["url"])
    elif b.get("go") in p["nodes"]:
        action = "اجرای " + esc(label(p["nodes"][b["go"]]))
    else:
        action = "⚠️ تنظیم نشده"
    rows = [[B("✏️ نام", f"bn:{pid}:{key}"), B("🎯 عملکرد", f"bg:{pid}:{key}")],
            [B("🎨 رنگ", f"bc:{pid}:{key}"), B("↕️ هم‌ردیف/ردیف جدا", f"br:{pid}:{key}")],
            [B("🗑 حذف", f"bd:{pid}:{key}")]]
    if b.get("go") in p["nodes"]:
        rows.append([B("رفتن به مقصد ↘️", f"n:{pid}:{b['go']}")])
    rows.append([B("⬅️ دکمه‌ها", f"bt:{pid}:{nid}")])
    color = STYLES.get(b.get("style"), "بدون رنگ (پیش‌فرض)")
    ctx.view(head(p, "دکمه") + f"<b>{esc(b['label'])}</b>\nرنگ: {color}\nبا انتخاب: {action}", rows)


def color_menu(ctx, p, nid, i, j):
    b = button_at(p, nid, i, j)
    if not b:
        return buttons(ctx, p, nid)
    pid, key = p["_id"], f"{nid}:{i}:{j}"
    rows = [[B(lab, f"bcol:{pid}:{key}:{val}")] for val, lab in [("", "⚪️ بدون رنگ (پیش‌فرض)")] + list(STYLES.items())]
    rows.append([B("⬅️ برگشت", f"bb:{pid}:{key}")])
    ctx.view(head(p, "رنگ دکمه") + f"<b>{esc(b['label'])}</b>\nرنگ فعلی: {STYLES.get(b.get('style'), 'بدون رنگ')}\n"
             "رنگ فقط در تلگرام نسخه‌های بعد از فوریه ۲۰۲۶ دیده می‌شود.", rows)


def set_color(ctx, p, nid, i, j, value):
    b = button_at(p, nid, i, j)
    if b:
        if value in STYLES:
            b["style"] = value
        else:
            b.pop("style", None)
        save(p)
    button_view(ctx, p, nid, i, j)


def action_menu(ctx, p, nid, i, j):
    pid, key = p["_id"], f"{nid}:{i}:{j}"
    rows = [[B("💬 پیام تازه", f"bm:{pid}:{key}:message"), B("📝 دریافت ورودی", f"bm:{pid}:{key}:ask")],
            [B("🔀 اجرای شرط", f"bm:{pid}:{key}:condition"), B("💾 ذخیره‌ی داده", f"bm:{pid}:{key}:save")],
            [B("📚 بخش موجود", f"be:{pid}:{key}:0"), B("🔗 لینک", f"bu:{pid}:{key}")]]
    if ctx.pro:
        rows.append([B("🌐 درخواست API", f"bm:{pid}:{key}:api")])
    rows.append([B("⬅️ برگشت", f"bb:{pid}:{key}")])
    ctx.view(head(p, "عملکرد دکمه") + "با زدن دکمه چه شود؟", rows)


def set_action(ctx, p, nid, i, j, go=None, url=None):
    b = button_at(p, nid, i, j)
    if b:
        b.pop("go", None)
        b.pop("url", None)
        if go in p["nodes"]:
            b["go"] = go
        if url:
            b["url"] = url
        save(p)
    button_view(ctx, p, nid, i, j)


def action_new(ctx, p, nid, i, j, type_):
    b = button_at(p, nid, i, j)
    new = b and type_ in registry.NODES and new_node(p, type_)
    if not new:
        return buttons(ctx, p, nid)
    b.pop("url", None)
    b["go"] = new
    save(p)
    node_view(ctx, p, new, f"✅ به دکمه‌ی «{esc(b['label'])}» وصل شد.")


def move_row(ctx, p, nid, i, j):
    b = button_at(p, nid, i, j)
    if b:
        rows, i = p["nodes"][nid]["buttons"], int(i)
        if len(rows[i]) > 1:
            rows[i].remove(b)
            rows.insert(i + 1, [b])
        elif i > 0 and len(rows[i - 1]) < 4:
            rows[i - 1].append(b)
            rows.pop(i)
        save(p)
    buttons(ctx, p, nid)


def delete_button(ctx, p, nid, i, j):
    b = button_at(p, nid, i, j)
    if b:
        rows = p["nodes"][nid]["buttons"]
        rows[int(i)].pop(int(j))
        p["nodes"][nid]["buttons"] = [r for r in rows if r]
        save(p)
    buttons(ctx, p, nid)


def got_button(ctx, p, st, msg):
    text = (msg.get("text") or "").strip()
    nid = st["nid"]
    n = p["nodes"].get(nid)
    if not text or not n:
        return ctx.say("فقط متن بفرستید.", [[B("✖️ لغو", f"n:{p['_id']}:{nid}")]])
    if st["s"] == "newbtn":
        if sum(map(len, n["buttons"])) >= 30:
            ctx.state(None)
            return ctx.say("سقف ۳۰ دکمه.", [[B("⬅️ دکمه‌ها", f"bt:{p['_id']}:{nid}")]])
        n["buttons"].append([{"label": text[:40]}])
        save(p)
        ctx.state(None)
        return action_menu(ctx, p, nid, len(n["buttons"]) - 1, 0)
    if st["s"] == "rename":
        b = button_at(p, nid, st["i"], st["j"])
        if b:
            b["label"] = text[:40]
            save(p)
    elif st["s"] == "url":
        if not re.match(r"^(https?://|tg://)\S+\.?\S*$", text):
            return ctx.say("لینک باید با https:// شروع شود.", [[B("✖️ لغو", f"bt:{p['_id']}:{nid}")]])
        ctx.state(None)
        return set_action(ctx, p, nid, st["i"], st["j"], url=text[:500])
    ctx.state(None)
    button_view(ctx, p, nid, st["i"], st["j"])
