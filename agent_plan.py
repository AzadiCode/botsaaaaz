"""موتور نقشه‌ی کار: قدم‌های کوتاهِ هوش مصنوعی را با کد به بلوک‌های کامل تبدیل می‌کند."""
import copy

GUIDE = """
- برای کارهای رایج به‌جای upsert فقط "steps" بده (موتور خودش بلوک و اتصال می‌سازد):
 {"op":"command","id":"n1","command":"start","to":"n2"}
 {"op":"menu","id":"n2","text":"..","items":[["برچسب","n3"]]}
 {"op":"page","id":"n3","text":"..","back":"n2"}
 {"op":"form","id":"n4","questions":[["name","نامت؟"]],"done":"ثبت شد {name}","back":"n2"}  (داده را فقط می‌پرسد، ذخیره نمی‌کند)
 {"op":"text","id":"n3","text":"متن تازه"}  {"op":"button","id":"n2","label":"..","to":"n5"}  {"op":"delete","id":"n5"}
 {"op":"media","id":"n2","kind":"photo","mode":"together"}  (بلوک خالیِ رسانه برای بخش n2؛ kind: photo,video,animation,audio,voice,document,sticker؛ mode: together=هم‌زمان با همان پیام، before=پیام جدا قبل از آن. هر وقت کاربر عکس/ویدئو/فایل خواست همین را بده)
 {"op":"shop","id":"n2","title":"خوش‌آمد","products":[["نام","قیمت"]],"pay":"شماره کارت/کیف پول (از کاربر بپرس)","stars":false}  stars=true: پرداخت خودکار Telegram Stars؛ آنگاه قیمت‌ها عدد Stars  (هر ربات فروشگاهی: محصولات، ثبت سفارش با کد تراکنش، خبر به مدیر، پیگیری، پشتیبانی را کامل می‌سازد؛ id منوی اصلی است)
 برای هر چیز دیگر (ذخیره، شرط، مدیر و ...) همان upsert را بده."""


def _msg(nid, text, rows=()):
    return {"id": nid, "type": "message", "cfg": {"text": text}, "next": {}, "buttons": list(rows)}


def _shop(s, top):
    """فروشگاه کامل از بلوک‌های موجود موتور: (بلوک‌ها، آخرین شماره)."""
    up, home = {}, s["id"]
    def new():
        nonlocal top
        top += 1
        return f"n{top}"
    def add(i, kind, cfg, nxt=None, rows=()):
        up[i] = {"id": i, "type": kind, "cfg": cfg, "next": {"next": nxt} if nxt else {}, "buttons": list(rows)}
        return i
    def btn(label, go):
        return [{"label": label, "go": go}]
    back = [btn("🔙 بازگشت", home)]
    shop, pay, qty, account, code, save, tell, done, track, shown, help_, sent, thanks = (new() for _ in range(13))
    rows = []
    for name, price in s["products"][:30]:
        pick, cost = new(), new()
        add(pick, "set", {"var": "item", "op": "set", "value": str(name)}, cost)
        add(cost, "set", {"var": "price", "op": "set", "value": str(price)}, pay)
        rows.append(btn(f"{name} — {price}", pick))
    if not rows:
        raise ValueError
    stars = s.get("stars") is True
    add(home, "message", {"text": s["title"]}, rows=[btn("🛍 محصولات", shop), btn("📦 پیگیری سفارش", track),
                                                    btn("💬 پشتیبانی", help_)])
    add(shop, "message", {"text": "محصول را انتخاب کنید:"}, rows=rows + back)
    add(pay, "message", {"text": "🧾 {item}\nقیمت واحد: {price}\n\n" + str(s["pay"])}, qty)
    add(qty, "ask", {"text": "تعداد را بفرستید:", "var": "qty", "kind": "number"}, account)
    add(account, "ask", {"text": "آیدی گیرنده را بفرستید (مثلاً @username):", "var": "target"}, code)
    add(code, "ask", {"text": "بعد از واریز، کد پیگیری تراکنش را بفرستید:", "var": "trx"}, save)
    add(save, "save", {"coll": "orders", "fields": "محصول={item}\nتعداد={qty}\nگیرنده={target}\nتراکنش={trx}"}, tell)
    add(tell, "notify", {"text": "🛒 سفارش تازه\n{item} × {qty} (واحد {price})\nگیرنده: {target}\nتراکنش: {trx}\nکاربر: {user_id}"}, done)
    add(done, "message", {"text": "✅ سفارش ثبت شد و پس از بررسی تراکنش انجام می‌شود."}, rows=back)
    add(track, "load", {"coll": "orders", "var": "orders"}, shown)
    add(shown, "message", {"text": "📦 سفارش‌های شما:\n{orders}"}, rows=back)
    add(help_, "ask", {"text": "پیامتان را بنویسید:", "var": "msg"}, sent)
    add(sent, "notify", {"text": "💬 پشتیبانی از {user_id} {first_name}:\n{msg}"}, thanks)
    add(thanks, "message", {"text": "پیام شما ارسال شد."}, rows=back)
    if stars:   # پرداخت خودکار: بدون تعداد و کد دستی
        bill = new()
        up[pay]["next"] = {"next": account}
        up[account]["next"] = {"next": bill}
        add(bill, "pay", {"title": "{item}", "amount": "{price}"}, save)
        up[save]["cfg"]["fields"] = "محصول={item}\nگیرنده={target}\nتراکنش={trx}"
        up[tell]["cfg"]["text"] = "🛒 سفارش پرداخت‌شده\n{item} ({price} Stars)\nگیرنده: {target}\nتراکنش: {trx}\nکاربر: {user_id}"
        up[done]["cfg"]["text"] = "✅ پرداخت شد و سفارش ثبت شد."
        del up[qty], up[code]
    return up, top


def compile(nodes, out):
    """steps را در out به upsert/delete تبدیل می‌کند و فهرست خطاها را برمی‌گرداند."""
    steps = out.pop("steps", None) or []
    if not steps:
        return []
    up, drop, errors = {}, set(out.get("delete") or []), []
    explicit = out.get("upsert") or {}
    used = set(nodes) | set(explicit) | {str(s.get("id")) for s in steps if isinstance(s, dict)}
    top = max([int(i[1:]) for i in used if i[1:].isdigit()] or [0])

    def get(i):
        if i not in up:
            up[i] = copy.deepcopy(explicit.get(i) or nodes[i])
        return up[i]

    for k, s in enumerate(steps, 1):
        try:
            op, i = s["op"], s["id"]
            back = [[{"label": "🔙 بازگشت", "go": s["back"]}]] if s.get("back") else []
            if op == "command":
                up[i] = {"id": i, "type": "command", "cfg": {"command": s["command"].lstrip("/")},
                         "next": {"next": s["to"]}, "buttons": []}
            elif op == "shop":
                made, top = _shop(s, top)
                up.update(made)
            elif op == "menu":
                up[i] = _msg(i, s["text"], [[{"label": a, "go": b}] for a, b in s["items"]])
            elif op == "page":
                up[i] = _msg(i, s["text"], back)
            elif op == "form":
                qs, cur = s["questions"], i
                for var, question in qs:
                    top += 1
                    nxt = f"n{top}"
                    up[cur] = {"id": cur, "type": "ask", "cfg": {"text": question, "var": var},
                               "next": {"next": nxt}, "buttons": []}
                    cur = nxt
                up[cur] = _msg(cur, s["done"], back)
            elif op == "text":
                get(i)["cfg"]["text"] = s["text"]
            elif op == "button":
                get(i).setdefault("buttons", []).append([{"label": s["label"], "go": s["to"]}])
            elif op == "delete":
                drop.add(i)
                up.pop(i, None)
                for j, n in nodes.items():
                    refs = [b.get("go") for r in n.get("buttons") or [] for b in r]
                    for v in (n.get("next") or {}).values():
                        refs += v if isinstance(v, list) else [v]
                    if j == i or j in drop or i not in refs:
                        continue
                    n = get(j)
                    n["buttons"] = [r for r in ([b for b in r if b.get("go") != i] for r in n.get("buttons") or []) if r]
                    nx = {p: ([x for x in v if x != i] if isinstance(v, list) else v) for p, v in (n.get("next") or {}).items()}
                    n["next"] = {p: v for p, v in nx.items() if v and v != i}
            elif op == "media":
                kind, target = s.get("kind") or "photo", get(i)
                if kind not in ("photo", "video", "animation", "audio", "voice", "document", "sticker"):
                    raise ValueError
                ids = [j for j in {**nodes, **up} if j != i and j not in drop]
                def view(j):
                    return up.get(j) or explicit.get(j) or nodes[j]
                def flat(v):
                    return v if isinstance(v, list) else [v]
                parents = [j for j in ids if any(i in flat(v) for v in (view(j).get("next") or {}).values())]
                buttons = [j for j in {**nodes, **up} if any(b.get("go") == i for r in view(j).get("buttons") or [] for b in r)]
                together = s.get("mode") != "before" and target["type"] == "message" and bool(parents)
                top += 1
                m = f"n{top}"
                for j in set(parents) | (set() if together else set(buttons)):
                    n = get(j)
                    for p, v in list((n.get("next") or {}).items()):
                        if i in flat(v):
                            new = [y for x in flat(v) for y in (([m, i] if together else [m]) if x == i else [x])]
                            n["next"][p] = new if len(new) > 1 else new[0]
                    if not together:
                        for row in n.get("buttons") or []:
                            for b in row:
                                if b.get("go") == i:
                                    b["go"] = m
                up[m] = _msg(m, "")
                up[m]["cfg"]["media"] = {"kind": kind, "pick": True}      # کاربر خودش فایل می‌گذارد
                if not together:
                    up[m]["next"] = {"next": i}
                out["media_added"] = True
            else:
                errors.append(f"قدم {k}: op ناشناخته")
        except (KeyError, TypeError, ValueError, AttributeError):
            errors.append(f"قدم {k}: ناقص یا اشاره به بخش ناموجود")
    out["upsert"] = {**explicit, **up}
    out["delete"] = sorted(drop)
    out["by_code"] = sorted(set(up) - set(explicit))
    return errors
