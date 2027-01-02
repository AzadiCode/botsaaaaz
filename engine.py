"""موتور اجرای قطعی Workflow. ربات واقعی و شبیه‌ساز هر دو از همین استفاده می‌کنند.

io باید داشته باشد: send(node, text_html, keyboard) · notify(html) · save/load/erase · api(...)
· delay(seconds, node_id, stack) · note(text)
state: {"vars":{}, "wait":None, "replies":{}}  و  gvars: متغیرهای سراسری
"""
import re, json, random
import config, registry
from tg import esc

VAR = re.compile(r"\{((?:g\.)?[^\W\d]\w{0,30})\}")
RULE = re.compile(r"^\s*((?:g\.)?[^\W\d]\w{0,30})\s*(>=|<=|!=|=|>|<|contains|empty|filled)\s*(.*?)\s*$")
DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")
STYLES = ("success", "primary", "danger")


class FlowError(Exception):
    pass


def number(v):
    try:
        x = float(str(v).translate(DIGITS).replace(",", "").strip())
    except ValueError:
        return None
    if x != x or abs(x) > 1e15:
        return None
    return int(x) if x.is_integer() else x


def get_var(state, gvars, name):
    if name.startswith("g."):
        return gvars.get(name[2:], "")
    return state["vars"].get(name, "")


def set_var(state, gvars, name, value):
    if isinstance(value, str):
        value = value[:2000]
    (gvars if name.startswith("g.") else state["vars"])[name[2:] if name.startswith("g.") else name] = value


def render(template, state, gvars, escape=True):
    def sub(m):
        v = str(get_var(state, gvars, m[1]))
        return esc(v) if escape else v
    return VAR.sub(sub, str(template or ""))


def check_rule(line, state, gvars):
    m = RULE.match(line)
    if not m:
        raise FlowError("شرط نامعتبر: " + line)
    left, op, right = get_var(state, gvars, m[1]), m[2], render(m[3], state, gvars, escape=False)
    # «guess = secret»: اگر طرف راست نام یک متغیرِ مقداردار است، مقدارش مقایسه می‌شود
    bag, key = (gvars, m[3][2:]) if m[3].startswith("g.") else (state["vars"], m[3])
    if key in bag:
        right = str(bag[key])
    if op == "empty":
        return str(left) == ""
    if op == "filled":
        return str(left) != ""
    if op == "contains":
        return right in str(left)
    a, b = number(left), number(right)
    if a is None or b is None:
        a, b = str(left), str(right)
        if op not in ("=", "!="):
            return False
    return {"=": a == b, "!=": a != b, ">": a > b, "<": a < b, ">=": a >= b, "<=": a <= b}[op]


def has_file(media):
    return bool(media and (media.get("file_id") or media.get("url")))


def pick_random(spec):
    """«1-100» عدد تصادفی؛ «سنگ|کاغذ|قیچی» یکی از گزینه‌ها."""
    m = re.fullmatch(r"\s*(-?\d{1,12})\s*(?:-|تا|\.\.)\s*(-?\d{1,12})\s*", spec.translate(DIGITS))
    if m:
        return random.randint(*sorted((int(m[1]), int(m[2]))))
    options = [x.strip() for x in spec.split("|") if x.strip()]
    if len(options) < 2:
        raise FlowError("تصادفی: «1-100» یا «الف|ب|ج» بنویسید")
    return random.choice(options)


def pairs(text):
    out = {}
    for line in str(text or "").splitlines():
        k, sep, v = line.partition("=")
        if sep and k.strip():
            out[k.strip()[:40]] = v.strip()
    return out


def keyboard(node, state, gvars):
    rows = node.get("buttons") or []
    if not rows:
        return None
    def look(b):
        # رنگ دکمه (Bot API 9.4): success=سبز، primary=آبی، danger=قرمز
        return {"style": b["style"]} if b.get("style") in STYLES else {}
    if node.get("cfg", {}).get("kb") == "reply":
        for row in rows:
            for b in row:
                if b.get("go"):
                    state["replies"][b["label"]] = b["go"]
        return {"keyboard": [[{"text": b["label"], **look(b)} for b in r] for r in rows], "resize_keyboard": True}
    out = []
    for i, row in enumerate(rows):
        line = []
        for j, b in enumerate(row):
            if b.get("url"):
                line.append({"text": b["label"], "url": render(b["url"], state, gvars, escape=False), **look(b)})
            else:
                nid = b.get("_nid") or node["id"]
                ii = b.get("_i", i)
                jj = b.get("_j", j)
                line.append({"text": b["label"], "callback_data": f"b:{nid}:{ii}:{jj}", **look(b)})
        out.append(line)
    return {"inline_keyboard": out}


def step(node, state, gvars, io, stack):
    """یک بخش را اجرا می‌کند و پورت خروجی را برمی‌گرداند؛ None یعنی توقف."""
    t, c = node["type"], node.get("cfg", {})
    if t in registry.TRIGGERS:
        return "next"
    if t == "message":
        text, kb = render(c.get("text"), state, gvars), keyboard(node, state, gvars)
        if c.get("media") and not has_file(c["media"]):
            if not text and not kb:
                return "next"
            node = {**node, "cfg": {k: v for k, v in c.items() if k != "media"}}
        if not (c.get("edit") == "yes" and io.edit(node, text, kb)):
            io.send(node, text, kb)
        return "next"
    if t == "pay":
        amount = number(re.sub(r"<[^>]+>", "", render(c.get("amount"), state, gvars)).strip())
        if amount is None or not 1 <= float(amount) <= 100000 or float(amount) != int(float(amount)):
            raise FlowError("مبلغ فاکتور باید عدد صحیح Stars باشد")
        title = re.sub(r"<[^>]+>", "", render(c.get("title"), state, gvars)).strip()[:32] or "پرداخت"
        payload = f"{node['id']}:{random.getrandbits(40):x}"
        inv = state.setdefault("inv", {})
        # متغیرهای لحظه‌ی صدور فاکتور نگه داشته می‌شوند تا فاکتور ارزان برای کالای گران خرج نشود
        inv[payload] = {"amount": int(float(amount)), "vars": dict(state["vars"]), "stack": list(stack)}
        while len(inv) > 5:
            del inv[next(iter(inv))]
        io.invoice(node, title, int(float(amount)), payload)
        return None
    if t == "ask":
        state["wait"] = {"node": node["id"], "stack": list(stack)}
        kb = None
        if c.get("kind") == "phone":
            kb = {"keyboard": [[{"text": "📱 ارسال شماره", "request_contact": True}]],
                  "resize_keyboard": True, "one_time_keyboard": True}
        io.send(node, render(c.get("text"), state, gvars), kb)
        return None
    if t == "condition":
        results = [check_rule(x, state, gvars) for x in str(c.get("rules", "")).splitlines() if x.strip()]
        ok = any(results) if c.get("mode") == "any" else all(results)
        io.note("شرط برقرار بود ← بله" if ok else "شرط برقرار نبود ← خیر")
        return "yes" if ok else "no"
    if t == "set":
        name, op = c.get("var", ""), c.get("op", "set")
        value = render(c.get("value"), state, gvars, escape=False)
        old = get_var(state, gvars, name)
        if op == "random":
            value = pick_random(value)
        elif op in ("add", "sub", "mul", "div", "mod"):
            a, b = number(old or 0), number(value)
            if a is None or b is None:
                raise FlowError(f"عملیات عددی روی مقدار غیرعددی ({name})")
            if op in ("div", "mod") and b == 0:
                raise FlowError("تقسیم بر صفر")
            value = number(a + b if op == "add" else a - b if op == "sub" else a * b if op == "mul"
                           else round(a / b, 2) if op == "div" else a % b)
            if value is None:
                raise FlowError("عدد بیش از حد بزرگ است")
        elif op == "append":
            value = str(old) + value
        set_var(state, gvars, name, value)
        io.note(f"{name} = {value}")
        return "next"
    if t == "save":
        io.save(c["coll"], {k: render(v, state, gvars, escape=False) for k, v in pairs(c.get("fields")).items()})
        return "next"
    if t == "load":
        rows = io.load(c["coll"], c.get("scope", "mine"))
        text = "\n".join("• " + " | ".join(f"{k}: {v}" for k, v in r.items()) for r in rows)
        set_var(state, gvars, c["var"], text)
        return "next" if rows else "empty"
    if t == "erase":
        io.erase(c["coll"])
        return "next"
    if t == "api":
        url = render(c.get("url"), state, gvars, escape=False)
        body = None
        if c.get("body"):
            # مقدارها برای درج داخل رشته‌ی JSON امن می‌شوند
            body = VAR.sub(lambda m: json.dumps(str(get_var(state, gvars, m[1])))[1:-1], c["body"])
        headers = {k: render(v, state, gvars, escape=False) for k, v in pairs(c.get("headers")).items()}
        result = io.api(c.get("method", "GET"), url, body, headers)
        for key in filter(None, str(c.get("path", "")).split(".")):
            if isinstance(result, list) and key.isdigit() and int(key) < len(result):
                result = result[int(key)]
            elif isinstance(result, dict) and key in result:
                result = result[key]
            else:
                raise FlowError("مسیر در پاسخ API نبود: " + c["path"])
        set_var(state, gvars, c["var"], json.dumps(result, ensure_ascii=False) if isinstance(result, (dict, list)) else str(result))
        return "next"
    if t == "delay":
        nxt = node.get("next", {}).get("next")
        if nxt:
            io.delay(int(c.get("seconds") or 1), nxt, list(stack))
            stack.clear()
        return None
    if t == "notify":
        io.notify(render(c.get("text"), state, gvars))
        return "next"
    if t == "branch":
        value = str(get_var(state, gvars, c.get("var", ""))).strip()
        cases = c.get("cases") or []
        if isinstance(cases, str):
            cases = [x for x in cases.splitlines() if x.strip()]
        for i, case in enumerate(cases):
            if render(case, state, gvars, escape=False).strip() == value:
                return f"c{i}"
        return "next"
    if t == "join":
        target = str(c.get("target") or c.get("chat") or "").strip()
        text = render(c.get("text") or "برای ادامه در کانال/گروه عضو شوید.", state, gvars)
        try:
            is_member = io.member(target)
        except Exception:
            is_member = False
        if is_member:
            io.note("عضویت تأیید شد")
            return "next"
        join_url = None
        t0 = target.lstrip("@")
        if target.startswith("@") and t0:
            join_url = "https://t.me/" + t0
        node["buttons"] = []
        rows = []
        if join_url:
            rows.append([{"label": "عضویت", "url": join_url}])
        rows.append([{"label": "عضو شدم", "go": node["id"]}])
        node["buttons"] = rows
        kb = keyboard(node, state, gvars)
        # پاک‌کردن دکمه‌های موقت تا گراف ذخیره‌شده خراب نشود
        node["buttons"] = []
        io.send(node, text, kb)
        return None
    if t == "sub":
        target = node.get("next", {}).get("call")
        if not target:
            return "next"
        back = node.get("next", {}).get("next")
        if back:
            if len(stack) >= 5:
                raise FlowError("زیرمسیرهای تو در تو بیش از حد")
            stack.append(back)
        return "call"
    raise FlowError("نوع بخش ناشناخته")


def paid(nodes, payload, charge, state, gvars, io):
    """ادامه‌ی مسیر بعد از پرداخت موفق. False یعنی فاکتور شناخته نشد."""
    inv = state.get("inv", {}).pop(payload, None)
    node = nodes.get(payload.split(":")[0])
    if not inv or not node:
        return False
    state["vars"].update(inv["vars"])
    state["vars"]["trx"] = charge
    state["wait"] = None
    run(nodes, node.get("next", {}).get("next"), state, gvars, io, inv["stack"])
    return True


def waits(node):
    """آیا بعد از این پیام باید منتظر دکمه ماند؟"""
    return node["type"] == "message" and any(b.get("go") for r in node.get("buttons", []) for b in r)


def targets(v):
    """مقصدهای یک خروجی: یکی یا چندتا. چند مقصد یعنی اجرای هم‌زمان."""
    if isinstance(v, (list, tuple)):
        return [x for x in v if x]
    return [v] if v else []


def run(nodes, start, state, gvars, io, stack=None):
    """اجرای مسیر از یک نقطه. اگر خروجی چند مقصد داشته باشد، همه اجرا می‌شوند."""
    stack = list(stack or [])
    first = targets(start)
    if not first:
        return
    pending = first[1:]                 # بقیه‌ی مسیرهای هم‌زمان
    nid = first[0]
    try:
        for _ in range(config.MAX_STEPS):
            if not nid:
                if not stack:
                    return
                nid = stack.pop()
            node = nodes.get(nid)
            if not node:
                nid = None
                continue
            try:
                port = step(node, state, gvars, io, stack)
            except (FlowError, KeyError) as e:
                io.note(f"⚠️ خطا در «{registry.title(node)} {nid}»: {e}")
                io.error(nid, str(e))
                err = targets(node.get("next", {}).get("error"))
                pending.extend(err[1:])
                nid = err[0] if err else None
                if not nid:
                    return
                continue
            if port is None:
                return
            nxt = targets(node.get("next", {}).get(port))
            if node["type"] == "message" and not nxt and waits(node):
                return
            # ادغام اتصال‌های هم‌زمان: اگر یک خروجی چند مقصد داشته باشد
            # و بعضی از آن‌ها بلوک‌های پیام/رسانه/منو باشند، همه در یک پیام ارسال می‌شوند.
            msg_targets = [t for t in nxt if nodes.get(t) and nodes[t].get("type") == "message"]
            if len(nxt) > 1 and msg_targets:
                other_targets = [t for t in nxt if t not in msg_targets]
                for t in other_targets:
                    run(nodes, t, state, gvars, io, list(stack))
                texts, media, buttons, collected = [], None, [], []
                for t in msg_targets:
                    cfg = nodes[t].get("cfg", {})
                    txt = render(cfg.get("text", ""), state, gvars)
                    if txt and str(txt).strip():
                        texts.append(str(txt))
                    if media is None and has_file(cfg.get("media")):
                        media = cfg.get("media")
                    for ii, row in enumerate(nodes[t].get("buttons") or []):
                        new_row = []
                        for jj, b in enumerate(row):
                            nb = dict(b)
                            nb["_nid"] = t
                            nb["_i"] = ii
                            nb["_j"] = jj
                            new_row.append(nb)
                        buttons.append(new_row)
                    collected.extend(targets(nodes[t].get("next", {}).get("next")))
                synth = {"id": msg_targets[0] if msg_targets else "merged", "type": "message", "cfg": {"text": "\n".join(texts) or "…"}, "buttons": buttons}
                if media:
                    synth["cfg"]["media"] = media
                kb = keyboard(synth, state, gvars) if buttons else None
                io.send(synth, synth["cfg"]["text"], kb)
                for t in collected:
                    run(nodes, t, state, gvars, io, list(stack))
                if buttons:
                    return
                nid = None
                continue
            pending.extend(nxt[1:])
            nid = nxt[0] if nxt else None
        io.error(nid, "سقف تعداد گام‌ها؛ احتمالاً حلقه")
        io.note("⚠️ اجرا به سقف گام‌ها رسید و متوقف شد")
    finally:
        for s in pending:               # مسیرهای دیگر همان خروجی
            run(nodes, s, state, gvars, io, list(stack))


def run_with_media(nodes, target, state, gvars, io):
    """دکمه به منویی می‌رسد که رسانه‌ی هم‌زمان دارد: هر دو دوباره به صورت یک پیام ارسال می‌شوند."""
    def has_media(i):
        return nodes.get(i, {}).get("type") == "message" and bool(nodes[i]["cfg"].get("media"))

    if nodes.get(target, {}).get("type") == "message" and not has_media(target):
        for n in nodes.values():
            for v in n.get("next", {}).values():
                group = targets(v)
                if target in group and any(has_media(x) for x in group) and \
                        all(nodes.get(x, {}).get("type") == "message" for x in group):
                    start = {"id": "_group", "type": "command", "cfg": {}, "next": {"next": group}, "buttons": []}
                    return run({**nodes, "_group": start}, "_group", state, gvars, io)
    run(nodes, target, state, gvars, io)


def fresh_state():
    return {"vars": {}, "wait": None, "replies": {}}


def handle(nodes, event, state, gvars, io):
    """event: {"text"|None, "phone"|None, "photo"|None, "button":(nid,i,j)|None}"""
    btn = event.get("button")
    if btn:
        nid, i, j = btn
        if nid in nodes and nodes[nid].get("type") == "join":
            state["wait"] = None
            run(nodes, nid, state, gvars, io)
            return True
        try:
            pressed = nodes[nid]["buttons"][i][j]
            target = pressed["go"]
        except (KeyError, IndexError):
            return False
        state["wait"] = None
        state["vars"]["button"] = pressed.get("label", "")
        run_with_media(nodes, target, state, gvars, io)
        return True
    text = event.get("text") or ""
    triggers = [n for n in nodes.values() if n["type"] in registry.TRIGGERS]
    if text.startswith("/"):
        cmd = text.split()[0][1:].split("@")[0].lower()
        for n in triggers:
            if n["type"] == "command" and n["cfg"].get("command") == cmd:
                state["wait"] = None
                parts = text.split(maxsplit=1)
                state["vars"]["start_arg"] = parts[1][:64] if len(parts) > 1 else ""
                run(nodes, n["id"], state, gvars, io)
                return True
    if text in state["replies"] and state["replies"][text] in nodes:
        state["wait"] = None
        state["vars"]["button"] = text
        run(nodes, state["replies"][text], state, gvars, io)
        return True
    wait = state.get("wait")
    if wait and wait["node"] in nodes:
        node = nodes[wait["node"]]
        c, kind = node["cfg"], node["cfg"].get("kind", "text")
        value = None
        if kind == "photo":
            value = event.get("photo")
        elif kind == "number":
            value = number(text) if text else None
        elif kind == "phone":
            raw = (event.get("phone") or text).translate(DIGITS).replace(" ", "")
            value = raw if re.fullmatch(r"\+?\d{10,15}", raw) else None
        elif kind == "email":
            value = text if re.fullmatch(r"\S+@\S+\.\S+", text) else None
        else:
            value = text or None
        if value is None:
            io.send(None, esc(c.get("retry") or "پاسخ معتبر نیست، دوباره بفرستید."), None)
            return True
        set_var(state, gvars, c["var"], value)
        state["wait"] = None
        run(nodes, node.get("next", {}).get("next"), state, gvars, io, wait["stack"])
        return True
    for match in (text, "*"):
        for n in triggers:
            if n["type"] == "text" and text and n["cfg"].get("match") == match:
                run(nodes, n["id"], state, gvars, io)
                return True
    return False
