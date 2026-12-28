"""مینی‌اپ استودیو: صفحه‌ی index.html و API آن. گراف مینی‌اپ به بخش‌های موتور تبدیل می‌شود."""
import os, re, time, json, hmac, hashlib, copy
from urllib.parse import parse_qsl
from flask import request, send_file, jsonify
from html import unescape
import config, validate, publish, registry, engine, runtime
import ai_builder, ai_pool
import db as store
from tg import esc

PAGE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "index.html")
KINDS = {"start", "msg", "media", "menu", "ask", "cond", "branch", "set", "save", "load", "erase", "api", "delay", "note", "sub", "join", "adv"}
ANSWER = {"": "text", "num": "number", "tel": "phone", "mail": "email", "photo": "photo"}
OPS = ("set", "add", "sub", "mul", "append")
VARNAME = re.compile(r"[^\W\d]\w*")


def _media_kind(f):
    mt = (f.mimetype or "").lower()
    name = (f.filename or "").lower()
    if mt.startswith("image/"):
        if mt == "image/webp" or name.endswith(".webp"):
            return "sticker"
        return "photo"
    if mt.startswith("video/"):
        if "gif" in mt or name.endswith(".gif"):
            return "animation"
        return "video"
    if mt.startswith("audio/"):
        if "ogg" in mt or name.endswith(".ogg") or name.endswith(".oga"):
            return "voice"
        return "audio"
    if name.endswith((".jpg", ".jpeg", ".png")):
        return "photo"
    if name.endswith(".gif"):
        return "animation"
    if name.endswith((".mp4", ".mov", ".webm")):
        return "video"
    if name.endswith((".mp3", ".m4a", ".wav", ".flac")):
        return "audio"
    if name.endswith((".ogg", ".oga")):
        return "voice"
    if name.endswith(".webp"):
        return "sticker"
    return "document"


def user_id(init):
    """اعتبارسنجی initData تلگرام؛ شناسه‌ی کاربر یا None."""
    data = dict(parse_qsl(init, keep_blank_values=True))
    given = data.pop("hash", "")
    key = hmac.new(b"WebAppData", config.BOT_TOKEN.encode(), hashlib.sha256).digest()
    check = "\n".join(f"{k}={data[k]}" for k in sorted(data))
    if not given or not hmac.compare_digest(hmac.new(key, check.encode(), hashlib.sha256).hexdigest().encode(), given.encode()):
        return None
    try:
        if time.time() - int(data["auth_date"]) > 86400:
            return None
        return int(json.loads(data["user"])["id"])
    except (KeyError, ValueError, TypeError):
        return None


TEXT = {"message": "text", "ask": "text", "notify": "text", "command": "command", "text": "match", "api": "url"}
TYPES = {v: k for k, v in ANSWER.items() if k}


def uni(v, n=30, default=""):
    """نام متغیر معتبر یا مقدار پیش‌فرض."""
    v = str(v or "").strip()[:n]
    return v if VARNAME.fullmatch(v) else default


def tos(v, N):
    """مقصدهای یک خروجی در گراف مینی‌اپ: یکی یا چندتا (اجرای هم‌زمان)."""
    out = []
    for x in (v if isinstance(v, (list, tuple)) else [v]):
        if x in N and x not in out:
            out.append(x)
    return out


def pack(v):
    """فهرست مقصد → رشته (یکی)، فهرست (چندتا) یا None."""
    return v[0] if len(v) == 1 else (v or None)


def shown(b):
    """متن کوتاهی که در کارت بلوک و فیلد متن دیده می‌شود."""
    t, c = b["type"], b.get("cfg", {})
    if t == "condition":
        return str(c.get("rules", ""))
    if t == "branch":
        return str(c.get("var", ""))
    if t == "set":
        return str(c.get("value", ""))
    if t == "load":
        return str(c.get("coll", ""))
    if t not in TEXT:
        return registry.summary(b)
    v = str(c.get(TEXT[t]) or "")
    return "/" + v if t == "command" else v if "<" in v else unescape(v)


def decompile(nodes):
    """بخش‌های موتور → گراف مینی‌اپ. بخش اصلی با src نگه داشته می‌شود تا چیزی از دست نرود."""
    N = {}
    for nid, b in nodes.items():
        t, c, nxt = b["type"], b.get("cfg", {}), b.get("next", {})
        ports = registry.NODES[t]["ports"]
        n = {"id": nid, "src": nid, "k": "adv", "x": 0, "y": 0, "text": shown(b), "out": [], "v": c.get("var", "")}

        def po(p):
            return {"t": ports.get(p, ""), "to": nxt.get(p), "p": p}

        if t == "command":
            n.update(k="start", text="/" + str(c.get("command", "")))
            n["out"] = [po("next")]
        elif t == "text":
            n.update(k="start", text=str(c.get("match", "")))
            n["out"] = [po("next")]
        elif t == "message":
            n["kb"] = c.get("kb", "inline")
            if c.get("media"):
                n["k"] = "media"
                n["media"] = c.get("media")
                n["out"] = [po("next")]
            elif b.get("buttons"):
                n["k"] = "menu"
                rows = b.get("buttons") or []
                if rows and all(len(r) == len(rows[0]) for r in rows) and len(rows[0]) > 1:
                    n["cols"] = len(rows[0])
                for i, row in enumerate(rows):
                    for j, x in enumerate(row):
                        o = {"t": x["label"], "to": x.get("go"), "b": [i, j]}
                        if x.get("url"):
                            o["u"] = x["url"]
                        if x.get("style"):
                            o["st"] = x["style"]
                        n["out"].append(o)
            else:
                n["k"] = "msg"
                n["out"] = [po("next")]
        elif t == "ask":
            n.update(k="ask", type=TYPES.get(c.get("kind"), ""))
            if c.get("retry"):
                n["retry"] = c["retry"]
            n["out"] = [po("next")]
        elif t == "condition":
            n.update(k="cond", mode=c.get("mode", "all"))
            n["out"] = [po("yes"), po("no")] + ([po("error")] if nxt.get("error") else [])
        elif t == "branch":
            cases = [x.strip() for x in str(c.get("cases", "")).splitlines() if x.strip()][:8]
            n.update(k="branch")
            n["out"] = [{"t": x, "to": nxt.get(f"c{i}")} for i, x in enumerate(cases)] + \
                       [{"t": "بقیه", "to": nxt.get("next"), "p": "next"}]
        elif t == "set":
            n.update(k="set", text=str(c.get("value", "")), op=c.get("op", "set"))
        elif t == "save":
            n.update(k="save", text=str(c.get("coll", "")), fields=str(c.get("fields", "")))
        elif t == "load":
            n.update(k="load", text=str(c.get("coll", "")), scope=c.get("scope", "mine"))
        elif t == "erase":
            n.update(k="erase", text=str(c.get("coll", "")))
        elif t == "api":
            n.update(k="api", method=c.get("method", "GET"))
            for key in ("body", "headers", "path"):
                if c.get(key):
                    n[key] = c[key]
        elif t == "delay":
            n.update(k="delay", text=str(c.get("seconds", 1)))
        elif t == "notify":
            n.update(k="note")
        elif t == "sub":
            n.update(k="sub", text="")
        elif t == "join":
            n.update(k="join", target=c.get("target", ""))
            if c.get("text"):
                n["text"] = c.get("text")
            n["out"] = [po("next")]
        if n["k"] not in ("msg", "menu", "media") and not n["out"]:
            keep = [p for p in ports if nxt.get(p) or p != "error"]
            n["out"] = [{"t": ports[p] if len(keep) > 1 else "", "to": nxt.get(p), "p": p} for p in keep]
        if n["k"] == "adv":
            n["title"] = registry.title(b)
        N[nid] = n
    return {"N": N, "seq": max(int(x[1:]) for x in N)}


def from_base(n, b, N):
    """تغییرات مینی‌اپ را روی بخش اصلی اعمال می‌کند."""
    t, cfg = b["type"], dict(b.get("cfg", {}))
    kind, raw = n["k"], str(n.get("text", ""))[:4096]
    text = None if kind == "adv" or raw == shown(b) else raw
    var = uni(n.get("v"))
    ports = registry.NODES[t]["ports"]
    raw_out = [o for o in (n.get("out") or [])[:100] if isinstance(o, dict)]
    nxt, rows = {}, {}
    if t == "branch":
        case_outs = [o for o in raw_out if o.get("p") is None][:8]
        cases = [str(o.get("t") or "").strip()[:60] for o in case_outs]
        if var:
            cfg["var"] = var
        if any(cases):
            cfg["cases"] = "\n".join([x for x in cases if x])
        for i, o in enumerate(case_outs):
            tg = tos(o.get("to"), N)
            if tg:
                nxt[f"c{i}"] = pack(tg)
        for o in raw_out:
            tg = tos(o.get("to"), N) if o.get("p") == "next" else []
            if tg:
                nxt["next"] = pack(tg)
        return {**b, "id": n["id"], "cfg": cfg, "next": nxt, "buttons": []}
    if text is not None:
        if t == "condition":
            cfg["rules"] = text[:1000]
        elif t == "command":
            cmd = text.strip().lstrip("/").lower()
            if re.fullmatch(r"[a-z0-9_]{1,32}", cmd):
                cfg["command"] = cmd
        elif t == "text":
            if text.strip():
                cfg["match"] = text.strip()[:200]
        elif t == "api":
            cfg["url"] = text.strip()[:500]
        elif t in ("message", "ask", "notify", "join"):
            html = "<" not in str(cfg.get("text") or "")
            cfg["text"] = esc(text) if html else text
        elif t == "set":
            cfg["value"] = text.strip()[:500]
        elif t in ("save", "load", "erase"):
            if text.strip():
                cfg["coll"] = text.strip()[:40]
        elif t == "delay":
            sec = engine.number(text)
            if isinstance(sec, int) and 1 <= sec <= 86400:
                cfg["seconds"] = sec
    if t == "condition" and "mode" in n:
        if n["mode"] == "any":
            cfg["mode"] = "any"
        else:
            cfg.pop("mode", None)
    elif t == "message" and "kb" in n:
        if n["kb"] == "reply":
            cfg["kb"] = "reply"
        else:
            cfg.pop("kb", None)
    elif t == "ask":
        if var:
            cfg["var"] = var
        if "type" in n and n.get("type") != TYPES.get(cfg.get("kind"), ""):
            cfg["kind"] = ANSWER.get(n.get("type") or "", "text")
        if "retry" in n:
            r = str(n.get("retry") or "").strip()[:200]
            if r:
                cfg["retry"] = r
            else:
                cfg.pop("retry", None)
    elif t == "api":
        if var:
            cfg["var"] = var
        if "method" in n:
            cfg["method"] = "POST" if n.get("method") == "POST" else "GET"
        for key in ("body", "headers", "path"):
            if key in n:
                val = str(n.get(key) or "").strip()[:2000]
                if val:
                    cfg[key] = val
                else:
                    cfg.pop(key, None)
    elif t == "load":
        if var:
            cfg["var"] = var
        if "scope" in n:
            cfg["scope"] = "all" if n.get("scope") == "all" else "mine"
    elif t == "save" and "fields" in n:
        cfg["fields"] = str(n.get("fields") or "")[:2000]
    elif t == "set":
        if var:
            cfg["var"] = var
        if "op" in n and n.get("op") in OPS:
            cfg["op"] = n["op"]
    if t == "join" and "target" in n:
        cfg["target"] = str(n.get("target") or "").strip()[:200]
    if t == "message" and "media" in n:
        m = n.get("media")
        if isinstance(m, dict) and m.get("kind"):
            cfg["media"] = m
        else:
            cfg.pop("media", None)
    for index, o in enumerate(raw_out):
        tg = tos(o.get("to"), N)
        if o.get("p") in ports:
            if tg:
                nxt[o["p"]] = pack(tg)
            continue
        old = o.get("b")
        x = {}
        if old:
            try:
                x = dict(b["buttons"][old[0]][old[1]])
            except (KeyError, IndexError, TypeError):
                x = {}
        x["label"] = str(o.get("t") or "گزینه")[:60]
        x.pop("go", None)
        if tg:
            x["go"] = tg[0]
        if "u" in o:
            url = str(o.get("u") or "").strip()[:500]
            if url and re.match(r"^(https?://|tg://)\S+", url):
                x["url"] = url
            else:
                x.pop("url", None)
        if "st" in o:
            if o["st"] in engine.STYLES:
                x["style"] = o["st"]
            else:
                x.pop("style", None)
        if cfg.get("kb") == "reply":
            x.pop("url", None)
        rows.setdefault(old[0] if old else 1000 + index, []).append(x)
    return {**b, "id": n["id"], "cfg": cfg, "next": nxt, "buttons": [rows[i] for i in sorted(rows)]}


def compile_node(n, nid, N):
    """یک بلوک تازه‌ی مینی‌اپ را به بخش موتور تبدیل می‌کند."""
    k = n["k"]
    raw_out = [o for o in (n.get("out") or [])[:20] if isinstance(o, dict)]
    outs = [(str(o.get("t", ""))[:60], tos(o.get("to"), N)) for o in raw_out]
    to = lambda i: outs[i][1] if i < len(outs) else []
    text, var = str(n.get("text", ""))[:4096].strip(), uni(n.get("v"))
    nxt, buttons = {"next": pack(to(0))}, []
    if k == "start":
        cmd = text[1:].lower() if text.startswith("/") else ""
        if re.fullmatch(r"[a-z0-9_]{1,32}", cmd):
            t, cfg = "command", {"command": cmd}
        else:
            t, cfg = "text", {"match": text[:200]}
    elif k == "msg":
        t, cfg = "message", {"text": esc(text)}
    elif k == "media":
        t, cfg = "message", {"text": esc(text)}
        m = n.get("media")
        if isinstance(m, dict) and m.get("kind"):
            cfg["media"] = m
    elif k == "menu":
        reply = n.get("kb") == "reply"
        cfg, nxt = ({"text": esc(text), "kb": "reply"} if reply else {"text": esc(text)}), {}
        cols = n.get("cols")
        try:
            cols = int(cols)
        except (TypeError, ValueError):
            cols = 1
        cols = max(1, min(4, cols))
        flat = []
        for i, o in enumerate(raw_out):
            label, dest = outs[i]
            b = {"label": label or "گزینه"}
            url = str(o.get("u") or "").strip()[:500]
            if url and not reply and re.match(r"^(https?://|tg://)\S+", url):
                b["url"] = url
            if dest:
                b["go"] = dest[0]
            if o.get("st") in engine.STYLES:
                b["style"] = o["st"]
            flat.append(b)
        if cols <= 1:
            buttons = [[b] for b in flat]
        else:
            buttons = [flat[i:i + cols] for i in range(0, len(flat), cols)]
        t = "message"
    elif k == "ask":
        cfg = {"text": esc(text), "var": var or "answer", "kind": ANSWER.get(n.get("type") or "", "text")}
        retry = str(n.get("retry") or "").strip()[:200]
        if retry:
            cfg["retry"] = retry
        t = "ask"
    elif k == "cond":
        rules = str(n.get("rules") or "").strip()[:1000]
        if not rules and var:
            rules = (var + " = " + str(n.get("r") or "").replace("\n", " "))[:200]
        cfg = {"rules": rules}
        if n.get("mode") == "any":
            cfg["mode"] = "any"
        t, nxt = "condition", {"yes": pack(to(0)), "no": pack(to(1))}
    elif k == "branch":
        cases = [label.strip()[:60] for label, _ in outs[:-1] if label.strip()][:8]
        cfg = {"var": var, "cases": "\n".join(cases)}
        nxt = {f"c{i}": pack(dest) for i, (_, dest) in enumerate(outs[:len(cases)]) if dest}
        if outs:
            nxt["next"] = pack(outs[-1][1])
        t = "branch"
    elif k == "set":
        t, cfg = "set", {"var": var or "x", "op": n.get("op") if n.get("op") in OPS else "set", "value": text[:500]}
    elif k == "save":
        fields = n.get("fields") if n.get("fields") is not None else (f"{var}={{{var}}}" if var else "")
        t, cfg = "save", {"coll": (text or "records")[:40], "fields": str(fields)[:2000]}
    elif k == "load":
        t, cfg, nxt = "load", {"coll": (text or "records")[:40], "var": var or "list",
                                 "scope": "all" if n.get("scope") == "all" else "mine"}, {"next": pack(to(0)), "empty": pack(to(1))}
    elif k == "erase":
        t, cfg = "erase", {"coll": (text or "records")[:40]}
    elif k == "api":
        cfg = {"url": text[:500], "method": "POST" if n.get("method") == "POST" else "GET", "var": var or "result"}
        for key in ("body", "headers", "path"):
            val = str(n.get(key) or "").strip()[:2000]
            if val:
                cfg[key] = val
        t, nxt = "api", {"next": pack(to(0)), "error": pack(to(1))}
    elif k == "delay":
        sec = engine.number(text)
        t, cfg = "delay", {"seconds": int(sec) if isinstance(sec, int) and 1 <= sec <= 86400 else 1}
    elif k == "sub":
        t, cfg, nxt = "sub", {}, {"call": to(0)[0] if to(0) else None, "next": pack(to(1))}
    elif k == "join":
        cfg = {"target": str(n.get("target") or "").strip()[:200]}
        if text:
            cfg["text"] = esc(text)
        t, cfg, nxt = "join", cfg, {"next": pack(to(0))}
    else:
        t, cfg = "notify", {"text": esc(text)}
    return {"id": nid, "type": t, "cfg": cfg, "next": {a: b for a, b in nxt.items() if b}, "buttons": buttons}


def compile_graph(g, base=None):
    """گراف مینی‌اپ → nodes موتور. ورودی خراب ValueError می‌دهد."""
    N = g["N"]
    if not isinstance(N, dict) or not 1 <= len(N) <= config.MAX_NODES:
        raise ValueError
    nodes = {}
    for nid, n in N.items():
        k = n["k"]
        if not re.fullmatch(r"n\d{1,6}", nid) or k not in KINDS:
            raise ValueError
        if n.get("src"):
            nodes[nid] = from_base(n, (base or {})[n["src"]], N)
        elif k == "adv":
            raise ValueError
        else:
            nodes[nid] = compile_node(n, nid, N)
    return nodes


def ai_build(nodes, request, tries=3):
    """درخواست کاربر را با هوش مصنوعی به بخش‌های موتور تبدیل می‌کند؛ خروجی: (پاسخ مدل، بخش‌ها، خطاها)."""
    info = {"CATALOG": ai_builder.catalog(), "CURRENT": nodes, "APPROVED": True,
            "PROBLEMS": validate.check(nodes) if nodes else [],
            "KNOWN_GAPS": [g["_id"] for g in store.db.gaps.find({})][:60]}
    messages = [{"role": "system", "content": ai_builder.RULES},
                {"role": "user", "content": json.dumps(info, ensure_ascii=False, default=str) + "\nREQUEST: " + request}]
    out, new, errors = {}, dict(nodes), []
    for _ in range(tries):
        out = ai_pool.ask(messages)
        new, errors = ai_builder.apply(nodes, out)
        if not (out.get("upsert") or out.get("delete")) or not errors:
            break
        messages += [{"role": "assistant", "content": json.dumps(out, ensure_ascii=False)},
                     {"role": "user", "content": "خطاها را اصلاح و JSON کامل را دوباره بده: " + json.dumps(errors, ensure_ascii=False)}]
    return out, new, errors


def info(p):
    rec = store.db.bots.find_one({"pid": p["_id"]})
    return {"id": p["_id"], "name": p["name"], "bot": rec["username"] if rec else "", "live": rec["live"] if rec else 0,
            "editable": True, "users": store.db.end_users.count_documents({"pid": p["_id"]}),
            "data": store.db.records.count_documents({"pid": p["_id"]})}


def api(uid, action, d):
    if action == "list":
        items = [info(p) for p in store.db.projects.find({"owner": uid}).sort("updated", -1)]
        stats = {"users": sum(x["users"] for x in items), "bots": len(items),
                 "live": sum(1 for x in items if x["live"]), "data": sum(x["data"] for x in items)}
        return {"projects": items, "stats": stats}
    if action == "new":
        if store.db.projects.count_documents({"owner": uid}) >= config.MAX_PROJECTS:
            return {"error": f"سقف {config.MAX_PROJECTS} پروژه پر است."}
        nodes = compile_graph(d["graph"])
        p = {"_id": store.new_id(), "owner": uid, "name": str(d.get("name") or "ربات من")[:40], "about": "",
             "nodes": nodes, "ui": json.dumps(d["graph"], ensure_ascii=False), "ui_nodes": nodes,
             "seq": max(int(x[1:]) for x in nodes), "updated": time.time()}
        store.db.projects.insert_one(dict(p))
        return {"project": info(p), "graph": d["graph"]}
    p = store.db.projects.find_one({"_id": str(d.get("id")), "owner": uid})
    if not p:
        return {"error": "پروژه پیدا نشد."}
    if action == "open":
        if p.get("ui") and p.get("ui_nodes") == p["nodes"]:
            return {"project": info(p), "graph": json.loads(p["ui"])}
        g = decompile(p["nodes"])          # ساخته یا تغییرکرده با هوش مصنوعی
        store.db.projects.update_one({"_id": p["_id"], "owner": uid}, {"$set": {
            "ui": json.dumps(g, ensure_ascii=False), "ui_nodes": p["nodes"], "base": p["nodes"]}})
        return {"project": info(p), "graph": g, "auto": True}
    if action == "save":
        nodes = compile_graph(d["graph"], p.get("base"))
        store.db.projects.update_one({"_id": p["_id"], "owner": uid}, {"$set": {
            "nodes": nodes, "ui": json.dumps(d["graph"], ensure_ascii=False), "ui_nodes": nodes,
            "seq": max(int(x[1:]) for x in nodes), "updated": time.time(), "ai_prev": None}})
        return {"ok": True}
    if action == "ai":
        text = str(d.get("text") or "").strip()[:2000]
        if not text:
            return {"error": "درخواست را بنویسید."}
        if not ai_pool.order():
            return {"error": "هوش مصنوعی هنوز تنظیم نشده است."}
        if uid in ai_builder.BUSY:
            return {"error": "درخواست قبلی در حال ساخت است…"}
        nodes = copy.deepcopy(p["nodes"])
        ai_builder.BUSY.add(uid)
        try:
            out, new, errors = ai_build(nodes, text)
        except Exception:
            return {"error": "ارتباط با هوش مصنوعی برقرار نشد؛ دوباره تلاش کنید."}
        finally:
            ai_builder.BUSY.discard(uid)
        changed = bool(out.get("upsert") or out.get("delete"))
        msg = str(out.get("question") or out.get("reply") or out.get("plan") or "").strip()[:1200]
        if changed and errors:
            return {"error": "نتوانستم نسخه‌ی سالمی بسازم؛ درخواست را ساده‌تر بنویسید."}
        if not changed:
            return {"changed": False, "message": msg or "تغییری لازم نبود."}
        if not new:
            return {"error": "نتیجه‌ی خالی بود؛ چیزی تغییر نکرد."}
        g = decompile(new)
        prev = {"nodes": p.get("nodes") or {}, "ui": p.get("ui"), "ui_nodes": p.get("ui_nodes"),
                "base": p.get("base"), "seq": p.get("seq", 0)}
        store.db.projects.update_one({"_id": p["_id"], "owner": uid}, {"$set": {
            "nodes": new, "ui": json.dumps(g, ensure_ascii=False), "ui_nodes": new, "base": new,
            "seq": max([int(x[1:]) for x in new] or [0]), "updated": time.time(), "ai_prev": prev}})
        return {"graph": g, "changed": True, "message": msg or "ساخته شد.", "canUndo": True,
                "name": str(out.get("name") or "")[:40]}
    if action == "aiundo":
        prev = p.get("ai_prev")
        if not isinstance(prev, dict) or not prev.get("nodes"):
            return {"error": "تغییری برای برگرداندن نیست."}
        nodes = prev["nodes"]
        if prev.get("ui") and prev.get("ui_nodes") == nodes:
            g, ui, uin = json.loads(prev["ui"]), prev["ui"], prev["ui_nodes"]
        else:
            g = decompile(nodes)
            ui, uin = json.dumps(g, ensure_ascii=False), nodes
        store.db.projects.update_one({"_id": p["_id"], "owner": uid}, {"$set": {
            "nodes": nodes, "ui": ui, "ui_nodes": uin, "base": prev.get("base"),
            "seq": prev.get("seq", 0), "updated": time.time(), "ai_prev": None}})
        return {"ok": True, "graph": g, "message": "به حالت قبل برگشت."}
    if action == "token":
        ok, msg = publish.connect(p, str(d.get("token", "")))
        return {"message": msg, "project": info(p)} if ok else {"error": msg}
    if action == "disconnect":
        publish.disconnect(p)
        return {"message": "اتصال توکن قطع شد.", "project": info(p)}
    if action == "delete":
        pid = p["_id"]
        publish.disconnect(p)
        for c in (store.db.versions, store.db.records, store.db.end_users, store.db.logs):
            c.delete_many({"pid": pid})
        store.db.globals.delete_one({"_id": pid})
        store.db.projects.delete_one({"_id": pid, "owner": uid})
        return {"ok": True, "message": "ربات حذف شد."}
    if action == "publish":
        bad = [[n, m] for level, n, m in validate.check(p["nodes"]) if level == "error"]
        if bad:
            return {"error": bad[0][1], "node": bad[0][0]}
        ok, msg = publish.publish(p)
        return {"message": msg, "project": info(p)} if ok else {"error": msg}
    return {"error": "درخواست ناشناخته"}


def register(app):
    @app.get("/app")
    def page():
        return send_file(PAGE, max_age=0)

    @app.get("/api/ping")
    def ping():
        return jsonify(ok=True, t=time.time())

    @app.post("/api/<action>")
    def call(action):
        uid = user_id(request.headers.get("X-Init-Data", ""))
        if not uid:
            return jsonify(error="مینی‌اپ را از داخل ربات استودیو باز کنید."), 401
        if (store.db.users.find_one({"_id": uid}) or {}).get("blocked"):
            return jsonify(error="دسترسی ندارید."), 403
        try:
            return jsonify(api(uid, action, request.get_json(silent=True) or {}))
        except (ValueError, KeyError, TypeError, AttributeError):
            return jsonify(error="داده‌ی ارسالی نامعتبر است."), 400

    @app.post("/api/upload")
    def upload():
        uid = user_id(request.headers.get("X-Init-Data", ""))
        if not uid:
            return jsonify(error="مینی‌اپ را از داخل ربات استودیو باز کنید."), 401
        if (store.db.users.find_one({"_id": uid}) or {}).get("blocked"):
            return jsonify(error="دسترسی ندارید."), 403
        f = request.files.get("file")
        if not f:
            return jsonify(error="فایلی ارسال نشد."), 400
        kind = _media_kind(f)
        method = "send" + kind.capitalize()
        try:
            r = runtime.studio_bot.call(method, chat_id=uid, files={kind: (f.filename, f.stream, f.mimetype)}, caption="")
        except Exception:
            r = {"ok": False, "description": "خطا"}
        if not r.get("ok"):
            return jsonify(error="آپلود نشد: " + str(r.get("description"))), 400
        obj = r["result"].get(kind)
        obj = obj[-1] if isinstance(obj, list) else obj
        if not obj or not obj.get("file_id"):
            return jsonify(error="file_id دریافت نشد."), 400
        return jsonify(ok=True, kind=kind, file_id=obj["file_id"])
