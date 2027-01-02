"""مینی‌اپ استودیو: صفحه‌ی index.html و API آن. گراف مینی‌اپ به بخش‌های موتور تبدیل می‌شود."""
import gzip
import ai_context
import os, re, time, json, hmac, hashlib, copy, threading
from urllib.parse import parse_qsl
from flask import request, jsonify, Response
from html import unescape
import config, validate, publish, registry, engine, runtime
import ai_builder, ai_pool, reports
import db as store
from tg import esc

PAGE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "index.html")
KINDS = {"start", "msg", "media", "menu", "ask", "cond", "branch", "set", "save", "load", "erase", "api", "delay", "note", "sub", "join", "pay", "adv"}
ANSWER = {"": "text", "num": "number", "tel": "phone", "mail": "email", "photo": "photo"}
OPS = ("set", "add", "sub", "mul", "div", "mod", "random", "append")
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


TEXT = {"message": "text", "ask": "text", "notify": "text", "command": "command", "text": "match", "api": "url", "pay": "title"}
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
            n["edit"] = c.get("edit", "no")
            if c.get("media"):
                n["media"] = c.get("media")
            if c.get("media") and not b.get("buttons"):
                n["k"] = "media"
                n["out"] = [po("next")]
            elif b.get("buttons"):
                n["k"] = "menu"
                rows = b.get("buttons") or []
                if rows and all(len(r) == len(rows[0]) for r in rows) and len(rows[0]) > 1:
                    n["cols"] = len(rows[0])
                for i, row in enumerate(rows):
                    for j, x in enumerate(row):
                        o = {"t": x["label"], "to": x.get("go"), "b": [i, j]}
                        if j == 0 and i > 0:
                            o["br"] = True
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
        elif t == "pay":
            n.update(k="pay", amount=str(c.get("amount", "")))
            n["out"] = [po("next"), po("error")]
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
        if b.get("grp"):
            n["g"] = b["grp"]
        N[nid] = n
    return {"N": N, "seq": max(int(x[1:]) for x in N)}


def refresh_ui(ui, nodes):
    """نمای ذخیره‌شده‌ای که دکمه‌ها را پنهان کرده دوباره ساخته می‌شود؛ جای بلوک‌ها می‌ماند."""
    stale = any((ui["N"].get(i) or {}).get("k") == "media" and b.get("buttons") for i, b in nodes.items())
    if not stale:
        return None
    g = decompile(nodes)
    for i, n in g["N"].items():
        old = ui["N"].get(i) or {}
        n["x"], n["y"] = old.get("x", 0), old.get("y", 0)
    return g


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
        elif t == "pay":
            if text.strip():
                cfg["title"] = text.strip()[:200]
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
    if t == "pay" and "amount" in n:
        cfg["amount"] = str(n.get("amount") or "").strip()[:40]
    if t == "join" and "target" in n:
        cfg["target"] = str(n.get("target") or "").strip()[:200]
    if t == "message" and "edit" in n:
        if n["edit"] == "yes":
            cfg["edit"] = "yes"
        elif cfg.get("edit") == "yes":
            cfg.pop("edit")
    if t == "message" and "media" in n:
        m = n.get("media")
        if isinstance(m, dict) and m.get("kind"):
            cfg["media"] = m
        else:
            cfg.pop("media", None)
    row_idx = 0
    prev_old_row = None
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
        if t == "message" and n.get("k") == "menu":
            old_row = old[0] if (isinstance(old, (list, tuple)) and old) else None
            if index > 0 and (o.get("br") or (old_row is not None and old_row != prev_old_row)):
                row_idx += 1
            prev_old_row = old_row if old_row is not None else prev_old_row
        key = row_idx if (t == "message" and n.get("k") == "menu") else (old[0] if old else 1000 + index)
        rows.setdefault(key, []).append(x)
    buttons = [rows[i] for i in sorted(rows)]
    if t == "message":                         # مسیر «خطا» در ویرایشگر سیم ندارد
        err = tos(b.get("next", {}).get("error"), N)
        if err and "error" not in nxt:
            nxt["error"] = pack(err)
    if t == "message" and b.get("buttons") and kind in ("menu", "media"):
        # اتصال‌های «بعدی/خطا» در منو دیده نمی‌شوند؛ نباید با ذخیره پاک شوند
        for p, v in b.get("next", {}).items():
            if p not in nxt and tos(v, N):
                nxt[p] = pack(tos(v, N))
        if kind == "media":                    # نمای قدیمیِ بدون دکمه
            buttons = [[{**x} for x in r if not x.get("go") or x["go"] in N] for r in b["buttons"]]
    return {**b, "id": n["id"], "cfg": cfg, "next": nxt, "buttons": buttons}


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
            b = {"label": label or "گزینه", "_br": bool(o.get("br"))}
            url = str(o.get("u") or "").strip()[:500]
            if url and not reply and re.match(r"^(https?://|tg://)\S+", url):
                b["url"] = url
            if dest:
                b["go"] = dest[0]
            if o.get("st") in engine.STYLES:
                b["style"] = o["st"]
            flat.append(b)
        if any(b.get("_br") for b in flat):
            buttons, cur = [], []
            for b in flat:
                if b.get("_br") and cur:
                    buttons.append(cur); cur = []
                cur.append({k: v for k, v in b.items() if k != "_br"})
                if len(cur) >= 4:
                    buttons.append(cur); cur = []
            if cur:
                buttons.append(cur)
            if not buttons:
                buttons = [[]]
        elif cols <= 1:
            buttons = [[{k: v for k, v in b.items() if k != "_br"}] for b in flat]
        else:
            buttons = [[{k: v for k, v in b.items() if k != "_br"} for b in flat[i:i + cols]] for i in range(0, len(flat), cols)]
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
    elif k == "pay":
        t, cfg = "pay", {"title": text[:200], "amount": str(n.get("amount") or "").strip()[:40]}
        nxt = {"next": pack(to(0)), "error": pack(to(1))}
    elif k == "join":
        cfg = {"target": str(n.get("target") or "").strip()[:200]}
        if text:
            cfg["text"] = esc(text)
        t, cfg, nxt = "join", cfg, {"next": pack(to(0))}
    else:
        t, cfg = "notify", {"text": esc(text)}
    if t == "message" and n.get("edit") == "yes":
        cfg["edit"] = "yes"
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
        grp = str(n.get("g") or "").strip()[:30]      # بخش بوم
        if grp:
            nodes[nid]["grp"] = grp
        else:
            nodes[nid].pop("grp", None)
    return nodes


def ai_build(nodes, request, tries=3, on_part=None, history=None, approved=True, pid=None, status=None):
    """درخواست کاربر را با هوش مصنوعی به بخش‌های موتور تبدیل می‌کند؛ خروجی: (پاسخ مدل، بخش‌ها، خطاها)."""
    logs = store.db.logs.find({"pid": pid}).sort("t", -1).limit(8) if pid else []
    p = store.db.projects.find_one({"_id": pid}) if pid else None
    base = {"CATALOG": ai_builder.catalog(), "APPROVED": bool(approved),
            "MEMORY": (p or {}).get("memo", []),
            "HISTORY": ["%s: %s" % (h.get("role"), str(h.get("content"))[:250]) for h in (history or [])][-4:],
            "PROBLEMS": validate.check(nodes) if nodes else [],
            "LOGS": [str(x.get("msg"))[:200] for x in logs],
            "KNOWN_GAPS": reports.known()}

    def ask(full):
        shown = nodes if full is None else {i: nodes[i] for i in nodes if i in full}
        info = {**base, "CURRENT": {i: {k: v for k, v in n.items() if k != "id" and v not in ({}, [])}
                                    for i, n in shown.items()}}
        if full is not None:
            info["OUTLINE"] = ai_context.outline(nodes, full)
        messages = [{"role": "system", "content": ai_builder.RULES},
                    {"role": "user", "content": json.dumps(info, ensure_ascii=False, default=str,
                                                           separators=(",", ":")) + "\nREQUEST: " + request}]
        return ai_builder.generate(nodes, messages, on_part, status, tries)

    full = ai_context.pick(nodes, request)
    out, new, errors = ask(full)
    if full is not None:        # مدل بلوکی را لازم دارد یا ندیده بازنویسی کرده: یک بار با ربات کامل
        unseen = (set(out.get("upsert") or {}) & set(nodes)) - full - set(out.get("by_code") or [])
        if unseen or out.get("need"):
            out, new, errors = ask(None)
    return out, new, errors


AIJOBS = {}      # شناسهٔ کار → وضعیت زندهٔ درخواست هوش مصنوعی در مینی‌اپ


def _scan_obj(text, key):
    """مقدار کامل‌شدهٔ یک کلید از متن نیمه‌کارهٔ JSON مدل (اگر تا این لحظه کامل شده باشد)."""
    m = re.search(r'"' + key + r'"\s*:\s*', text)
    if not m:
        return None
    try:
        return json.JSONDecoder().raw_decode(text, m.end())[0]
    except ValueError:
        return None


def _scan_upsert(text):
    """بخش‌های (نودهای) کامل‌شدهٔ upsert را همان‌طور که مدل می‌نویسد بیرون می‌کشد."""
    m = re.search(r'"upsert"\s*:\s*\{', text)
    if not m:
        return {}
    dec, i, out = json.JSONDecoder(), m.end(), {}
    keyre, sepre = re.compile(r'\s*"((?:[^"\\]|\\.)*)"\s*:\s*'), re.compile(r"\s*,")
    while i < len(text):
        k = keyre.match(text, i)
        if not k:
            break
        j = k.end()
        if text[j:j + 1] != "{":
            break
        try:
            val, end = dec.raw_decode(text, j)
        except ValueError:
            break
        try:
            out[json.loads('"' + k.group(1) + '"')] = val
        except ValueError:
            pass
        sep = sepre.match(text, end)
        if not sep:
            break
        i = sep.end()
    return out


def _partial(text, key):
    """رشتهٔ در حال نوشته‌شدن مدل برای یک کلید JSON (برای نمایش زنده در چت)."""
    m = re.search(r'"' + key + r'"\s*:\s*"', text)
    if not m:
        return ""
    i, esc = m.end(), False
    for j in range(i, len(text)):
        c = text[j]
        if esc:
            esc = False
        elif c == "\\":
            esc = True
        elif c == '"':
            try:
                return json.loads('"' + text[i:j] + '"')[:600]
            except ValueError:
                return ""
    s = re.sub(r'\\(u[0-9a-fA-F]{0,3}|.)?$', '', text[i:])
    try:
        s = json.loads('"' + s + '"')
    except ValueError:
        s = s.replace('\\"', '"').replace("\\n", "\n").replace("\\t", " ")
    return s[:600]


def _live_nodes(nodes, text):
    """گراف موتور با اعمال بخش‌های کامل‌شدهٔ پاسخ در حال نوشتن؛ None اگر چیزی کامل نشده."""
    up, dl = _scan_upsert(text), _scan_obj(text, "delete")
    if not up and not isinstance(dl, list):
        return None
    new = copy.deepcopy(nodes)
    for nid in (dl if isinstance(dl, list) else []):
        new.pop(nid, None)
    for nid, n in up.items():
        if (re.fullmatch(r"n\d{1,4}", str(nid)) and isinstance(n, dict) and n.get("type") in registry.NODES
                and isinstance(n.get("cfg") or {}, dict) and isinstance(n.get("next") or {}, dict)
                and isinstance(n.get("buttons") or [], list)):
            new[nid] = {"id": nid, "type": n["type"], "cfg": n.get("cfg") or {}, "next": n.get("next") or {},
                        "buttons": n.get("buttons") or []}
    return new


def _ai_finish(job, out, new, errors):
    """نتیجهٔ نهایی ساخت هوش مصنوعی: ذخیره در پروژه یا پیام راهنما/طرح."""
    uid = job["uid"]
    p = store.db.projects.find_one({"_id": job["pid"], "owner": uid})
    if not p:
        return {"error": "پروژه پیدا نشد."}
    if "start" in job and p.get("nodes") != job["start"]:      # هم‌زمان در ادیتور تغییر کرده
        return {"error": "ربات در این فاصله در ادیتور تغییر کرد؛ درخواست را دوباره بفرستید."}
    changed = bool(out.get("upsert") or out.get("delete"))
    msg = str(out.get("question") or out.get("reply") or out.get("plan") or "").strip()[:1500]
    plan = str(out.get("plan") or "").strip()[:1500]
    ideas = [str(x)[:70] for x in (out.get("next") or [])[:3]]
    no_file = "عکس را من نمی‌توانم بگذارم. از دکمه‌ی بلوک‌ها یک بلوک رسانه اضافه کنید، عکس را بارگذاری کنید و آن را از همان خروجی‌ای وصل کنید که به منو می‌رود."
    if changed and not errors and new == p.get("nodes"):         # ادعای تغییر، بدون تغییر واقعی
        return {"changed": False, "next": ideas,
                "message": no_file if out.get("no_file") else "چیزی در ربات تغییر نکرد. درخواست را دقیق‌تر بنویسید (کدام بخش، چه تغییری)."}
    if out.get("no_file"):
        msg = no_file
    if out.get("media_added"):
        msg = "بلوک رسانه ساخته و وصل شد. روی آن بزنید و فایل را بارگذاری کنید؛ تا آن موقع ربات فقط متن را می‌فرستد."
    if changed and errors:
        return {"error": "نتوانستم نسخهٔ سالمی بسازم: " + "؛ ".join(errors[:3])[:500], "next": ideas}
    if not changed:
        if not plan and not out.get("question"):
            msg = (msg + "\n\n" if msg else "") + "ℹ️ در ربات هیچ تغییری اعمال نشد.\n" + (
                ai_builder.report(p["nodes"]) if p.get("nodes") else "")
        return {"changed": False, "message": msg or "تغییری لازم نبود.", "plan": plan, "next": ideas}
    if not new:
        return {"error": "نتیجهٔ خالی بود؛ چیزی تغییر نکرد."}
    g = decompile(new)
    prev = {"nodes": p.get("nodes") or {}, "ui": p.get("ui"), "ui_nodes": p.get("ui_nodes"),
            "base": p.get("base"), "seq": p.get("seq", 0)}
    store.db.projects.update_one({"_id": p["_id"], "owner": uid}, {"$set": {
        "nodes": new, "ui": json.dumps(g, ensure_ascii=False), "ui_nodes": new, "base": new,
        "seq": max([int(x[1:]) for x in new] or [0]), "updated": time.time(), "ai_prev": prev}})
    # تغییر همین حالا اعمال شده؛ درخواست «تأیید» بی‌معنی است
    msg = "\n".join(x for x in re.split(r"(?<=[.!؟])\s+|\n", msg) if not re.search("تایید کنید|تأیید کنید|تایید می‌کنی|تأیید می‌کنی|طرح را تایید|طرح را تأیید", x))
    ideas = [x for x in ideas if not re.search("^(تایید|تأیید) ", x)]
    return {"graph": g, "changed": True, "message": (msg or "ساخته شد.") + "\n\n" + ai_builder.report(new), "canUndo": True,
            "name": str(out.get("name") or "")[:40], "next": ideas}


def _ai_run(jid, job, nodes, text, chat, approved):
    """در پس‌زمینه: پاسخ مدل را جریان می‌دهد، نودهای کامل‌شده را زنده نگه می‌دارد و در پایان ذخیره می‌کند."""
    def on_part(raw):
        if job.get("cancel"):
            return
        if len(raw) < len(job["text"]):            # مدل قبلی خطا داد و مدل تازه از اول می‌نویسد
            job["lsig"], job["draft"] = None, None
        job["text"], job["v"] = raw, job["v"] + 1
        try:
            sig = json.dumps([_scan_upsert(raw), _scan_obj(raw, "delete")], sort_keys=True, default=str)
            if sig == job.get("lsig"):
                return
            job["lsig"] = sig
            draft = _live_nodes(nodes, raw)
            if draft is not None:
                g = decompile(draft)
                job["draft"] = {"N": g["N"], "seq": max([int(x[1:]) for x in g["N"]] or [0])}
                job["dv"] += 1
        except Exception:
            job["lsig"] = None
    ai_pool.TRACE.calls = []
    try:
        out, new, errors = ai_build(nodes, text, on_part=on_part, history=chat, approved=approved, pid=job["pid"],
                                    status=lambda s: job.update(status=s))
        if not job.get("cancel"):
            reports.watch(job["uid"], job["pid"], text, out, errors, graph=new if not errors else nodes)
        res = {"error": "لغو شد."} if job.get("cancel") else _ai_finish(job, out, new, errors)
    except Exception as e:
        if not job.get("cancel"):
            reports.failed(e, job["uid"], text)
        res = {"error": ai_pool.explain(e) + " دوباره تلاش کنید."}
    if res.get("changed"):                      # حافظه‌ی کوتاه پروژه (بدون درخواست اضافه به مدل)
        p = store.db.projects.find_one({"_id": job["pid"]}) or {}
        store.db.projects.update_one({"_id": job["pid"]}, {"$set": {"asked_last": text, "memo": (p.get("memo", []) + [text[:120]])[-6:]}})
    res["took"] = ai_pool.trace_text(time.time() - job["at"])
    job["result"], job["done"], job["end"] = res, True, time.time()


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
    if action == "aijob":
        job = AIJOBS.get(str(d.get("job") or ""))
        if not job or job["uid"] != uid:
            return {"error": "درخواست پیدا نشد؛ دوباره بفرستید."}
        r = {"done": job["done"], "v": job["v"], "dv": job["dv"], "status": job.get("status", "")}
        if not job["done"]:
            raw = job.get("text") or ""
            r.update(reply=_partial(raw, "reply"), plan=_partial(raw, "plan"), question=_partial(raw, "question"))
            if job.get("draft") and int(d.get("dv") or 0) != job["dv"]:
                r["draft"] = job["draft"]
        else:
            r["result"] = job["result"]
        return r
    if action == "aicancel":
        job = AIJOBS.get(str(d.get("job") or ""))
        if job and job["uid"] == uid:
            job["cancel"], job["done"] = True, True
            job["result"] = job.get("result") or {"error": "لغو شد."}
            job["end"] = job.get("end") or time.time()
        return {"ok": True}
    p = store.db.projects.find_one({"_id": str(d.get("id")), "owner": uid})
    if not p:
        return {"error": "پروژه پیدا نشد."}
    if action == "open":
        parts = ai_builder.split_media(p["nodes"])
        if parts != p["nodes"] and len(parts) <= config.MAX_NODES:
            old = json.loads(p["ui"])["N"] if p.get("ui") else {}
            g = decompile(parts)
            for i, n in g["N"].items():
                at = old.get(i) or {}
                n["x"], n["y"] = at.get("x", 0), at.get("y", 0)
            for i in set(parts) - set(p["nodes"]):          # منوی تازه کنار رسانه‌ی خودش
                m = next(k for k, b in parts.items() if b.get("next", {}).get("next") == i and b["cfg"].get("media"))
                g["N"][i]["x"], g["N"][i]["y"] = g["N"][m]["x"] - 260, g["N"][m]["y"] + 40
            store.db.projects.update_one({"_id": p["_id"], "owner": uid}, {"$set": {
                "nodes": parts, "ui": json.dumps(g, ensure_ascii=False), "ui_nodes": parts, "base": parts,
                "seq": max(int(x[1:]) for x in parts)}})
            return {"project": info(p), "graph": g}
        if p.get("ui") and p.get("ui_nodes") == p["nodes"]:
            ui = json.loads(p["ui"])
            g = refresh_ui(ui, p["nodes"])
            if g:
                store.db.projects.update_one({"_id": p["_id"], "owner": uid}, {"$set": {
                    "ui": json.dumps(g, ensure_ascii=False), "base": p["nodes"]}})
            return {"project": info(p), "graph": g or ui}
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
        text = str(d.get("text") or "").strip()[:6000]
        if not text:
            return {"error": "پیام را بنویسید."}
        if not ai_pool.order():
            return {"error": "هوش مصنوعی هنوز تنظیم نشده است."}
        now = time.time()
        for k in [k for k, j in AIJOBS.items() if (j["done"] or j.get("cancel")) and now - j.get("end", now) > 600]:
            AIJOBS.pop(k, None)
        for k in [k for k, j in AIJOBS.items() if j["uid"] == uid]:
            AIJOBS.pop(k)["cancel"] = True          # کار لغوشده چیزی ذخیره نمی‌کند
        nodes = copy.deepcopy(p["nodes"])
        chat = [{"role": h["role"], "content": str(h.get("content") or "")[:600]}
                for h in (d.get("chat") or []) if isinstance(h, dict)
                and h.get("role") in ("user", "assistant") and str(h.get("content") or "").strip()][-8:]
        jid = store.new_id()
        job = {"uid": uid, "pid": p["_id"], "text": "", "v": 0, "dv": 0, "draft": None, "done": False,
               "result": None, "at": now}
        AIJOBS[jid] = job
        threading.Thread(target=_ai_run, args=(jid, job, nodes, text, chat, True), daemon=True).start()
        return {"job": jid}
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
        reports.record("undo", "undo_ai", "تغییر ایجنت برگردانده شد.", uid, p.get("asked_last") or "")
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
        # فشرده‌سازی و ETag: روی نت ضعیف صفحه سبک‌تر می‌آید و اگر عوض نشده باشد دوباره دانلود نمی‌شود
        with open(PAGE, "rb") as f:
            raw = f.read()
        gz = "gzip" in request.headers.get("Accept-Encoding", "")
        r = Response(gzip.compress(raw, 6) if gz else raw, mimetype="text/html")
        if gz:
            r.headers["Content-Encoding"] = "gzip"
        r.headers["Vary"] = "Accept-Encoding"
        r.headers["Cache-Control"] = "no-cache"
        r.set_etag(hashlib.sha1(raw).hexdigest() + ("-gz" if gz else ""))
        return r.make_conditional(request)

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
        except ValueError:
            return jsonify(error="داده‌ی ارسالی نامعتبر است."), 400
        except Exception as e:
            reports.crash(e, "مینی‌اپ/" + action[:20], uid)
            return jsonify(error="خطایی رخ داد و برای مدیر ثبت شد."), 500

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
