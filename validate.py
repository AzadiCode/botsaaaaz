"""اعتبارسنجی پیش از انتشار. خروجی: فهرست (سطح, شناسه‌ی بخش, پیام)."""
import re, json
import registry, engine

SYSTEM_VARS = {"first_name", "user_id", "username", "start_arg", "button"}


def check(nodes):
    out = []
    err = lambda n, m: out.append(("error", n, m))
    warn = lambda n, m: out.append(("warn", n, m))
    triggers = [n for n in nodes.values() if n["type"] in registry.TRIGGERS]
    if not any(n["type"] == "command" and n["cfg"].get("command") == "start" for n in triggers):
        err(None, "بخش «شروع با دستور /start» وجود ندارد")
    seen_cmd = set()
    defined, used = set(SYSTEM_VARS), []
    for nid, n in nodes.items():
        spec, c = registry.NODES[n["type"]], n.get("cfg", {})
        for key, label, kind, _, required in spec["fields"]:
            if required and c.get(key) in (None, ""):
                err(nid, f"«{label}» خالی است")
        if n["type"] in registry.TRIGGERS:
            k = (n["type"], c.get("command") or c.get("match"))
            if k in seen_cmd:
                err(nid, "شروع‌کننده‌ی تکراری")
            seen_cmd.add(k)
        for _, target in registry.edges(n):
            if target not in nodes:
                err(nid, "اتصال به بخشی که وجود ندارد")
        if n["type"] == "message":
            plain = re.sub(r"<[^>]+>", "", c.get("text") or "")
            if not plain and not c.get("media"):
                err(nid, "پیام نه متن دارد نه رسانه")
            if len(plain) > (1024 if c.get("media") else 4096):
                err(nid, "متن از سقف تلگرام بلندتر است")
            if sum(len(r) for r in n.get("buttons", [])) > 100:
                err(nid, "تعداد دکمه‌ها زیاد است")
            if c.get("kb") == "reply" and any(b.get("url") for r in n.get("buttons", []) for b in r):
                err(nid, "دکمه‌ی لینک در کیبورد پایین صفحه ممکن نیست")
            for r in n.get("buttons", []):
                for b in r:
                    if not b.get("go") and not b.get("url"):
                        err(nid, f"دکمه‌ی «{b['label']}» عملکرد ندارد")
                    if b.get("style") and b["style"] not in engine.STYLES:
                        err(nid, f"رنگ دکمه‌ی «{b['label']}» نامعتبر است")
        elif n["type"] == "condition":
            for line in str(c.get("rules", "")).splitlines():
                m = engine.RULE.match(line)
                if line.strip() and not m:
                    err(nid, "شرط نامعتبر: " + line[:40])
                elif m:
                    used.append((nid, m[1]))
            if not (n["next"].get("yes") or n["next"].get("no")):
                err(nid, "هیچ‌کدام از مسیرهای بله/خیر وصل نیست")
        elif n["type"] == "api":
            if c.get("url") and not c["url"].startswith("https://"):
                err(nid, "آدرس باید با https:// شروع شود")
            if c.get("body"):
                try:
                    json.loads(engine.VAR.sub("x", c["body"]))
                except ValueError:
                    err(nid, "بدنه JSON معتبر نیست")
        elif n["type"] == "delay":
            v = engine.number(c.get("seconds"))
            if v is None or not 1 <= v <= 86400:
                err(nid, "مدت مکث باید بین ۱ و ۸۶۴۰۰ باشد")
            if not n["next"].get("next"):
                warn(nid, "بعد از مکث چیزی وصل نیست")
        elif n["type"] == "sub" and not n["next"].get("call"):
            err(nid, "زیرمسیر انتخاب نشده")
        elif n["type"] == "branch":
            cases = [x for x in str(c.get("cases", "")).splitlines() if x.strip()]
            if len(cases) > 8:
                err(nid, "حداکثر ۸ حالت برای انشعاب")
            if c.get("var"):
                used.append((nid, c["var"]))
        elif n["type"] == "join":
            target = str(c.get("target") or "").strip()
            if target and not (target.startswith("@") or target.lstrip("-").isdigit()):
                err(nid, "کانال/گروه باید با @ شروع شود یا شناسه‌ی عددی باشد")
        if n["type"] in ("ask", "set", "load", "api") and c.get("var"):
            defined.add(c["var"])
        if n["type"] == "pay":
            defined.add("trx")
        used += [(nid, v) for x in c.values() if isinstance(x, str) for v in engine.VAR.findall(x)]
        if n["type"] in registry.TRIGGERS and not n["next"].get("next"):
            err(nid, "بعد از شروع چیزی وصل نیست")
    for nid, v in used:
        if v not in defined and not v.startswith("g."):
            warn(nid, f"متغیر «{v}» هیچ‌جا مقداردهی نمی‌شود")

    # بخش‌های دست‌نیافتنی
    reach, todo = set(), [n["id"] for n in triggers]
    while todo:
        x = todo.pop()
        if x in nodes and x not in reach:
            reach.add(x)
            todo += [t for _, t in registry.edges(nodes[x])]
    for nid in nodes:
        if nid not in reach:
            warn(nid, "هیچ مسیری به این بخش نمی‌رسد")

    # حلقه‌ای که بدون دخالت کاربر تکرار می‌شود
    def auto(n):
        if n["type"] == "ask":
            return []
        return [x for t in n.get("next", {}).values() for x in (t if isinstance(t, list) else [t]) if x in nodes]

    color = {}

    def loop(x):
        color[x] = 1
        for y in auto(nodes[x]):
            if color.get(y) == 1 or (not color.get(y) and loop(y)):
                return True
        color[x] = 2
        return False

    for nid in nodes:
        if not color.get(nid) and loop(nid):
            err(nid, "حلقه‌ی بی‌پایان بدون دخالت کاربر")
            break
    return out
