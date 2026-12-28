"""مینی‌اپ استودیو: صفحه‌ی index.html و API آن. گراف مینی‌اپ به بخش‌های موتور تبدیل می‌شود."""
import os, re, time, json, hmac, hashlib
from urllib.parse import parse_qsl
from flask import request, send_file, jsonify
import config, validate, publish
import db as store
from tg import esc

PAGE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "index.html")
KINDS = {"start", "msg", "menu", "ask", "cond", "save", "api", "note"}
ANSWER = {"": "text", "num": "number", "tel": "phone", "mail": "email"}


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


def compile_graph(g):
    """گراف مینی‌اپ → nodes موتور. ورودی خراب ValueError می‌دهد."""
    N = g["N"]
    if not isinstance(N, dict) or not 1 <= len(N) <= config.MAX_NODES or N.get("n1", {}).get("k") != "start":
        raise ValueError
    nodes = {}
    for nid, n in N.items():
        k = n["k"]
        if not re.fullmatch(r"n\d{1,6}", nid) or k not in KINDS:
            raise ValueError
        text, var = str(n.get("text", ""))[:4096].strip(), str(n.get("v") or "").strip()[:30]
        if var and not re.fullmatch(r"[^\W\d]\w*", var):
            var = ""
        outs = [(str(o.get("t", ""))[:60], o.get("to") if o.get("to") in N else None) for o in n["out"][:20]]
        to = lambda i: outs[i][1] if i < len(outs) else None
        nxt, buttons = {"next": to(0)}, []
        if k == "start":
            cmd = text[1:].lower() if text.startswith("/") else ""
            if re.fullmatch(r"[a-z0-9_]{1,32}", cmd):
                t, cfg = "command", {"command": cmd}
            else:
                t, cfg = "text", {"match": text}
        elif k == "msg":
            t, cfg = "message", {"text": esc(text)}
        elif k == "menu":
            t, cfg, nxt = "message", {"text": esc(text)}, {}
            buttons = [[{"label": label or "گزینه", **({"go": dest} if dest else {})}] for label, dest in outs]
        elif k == "ask":
            t, cfg = "ask", {"text": esc(text), "var": var or "answer", "kind": ANSWER.get(n.get("type") or "", "text")}
        elif k == "cond":
            value = str(n.get("r") or "").replace("\n", " ")[:200]
            t, cfg, nxt = "condition", {"rules": f"{var} = {value}" if var else ""}, {"yes": to(0), "no": to(1)}
        elif k == "save":
            t, cfg = "save", {"coll": "records", "fields": f"{var}={{{var}}}" if var else ""}
        elif k == "api":
            t, cfg = "api", {"url": text, "method": "GET", "var": var or "result"}
        else:
            t, cfg = "notify", {"text": esc(text)}
        nodes[nid] = {"id": nid, "type": t, "cfg": cfg, "next": {a: b for a, b in nxt.items() if b}, "buttons": buttons}
    return nodes


def editable(p):
    """پروژه‌ای که در چت ساخته یا تغییر کرده، از مینی‌اپ بازنویسی نمی‌شود."""
    return bool(p.get("ui")) and p.get("ui_nodes") == p.get("nodes")


def info(p):
    rec = store.db.bots.find_one({"pid": p["_id"]})
    return {"id": p["_id"], "name": p["name"], "editable": editable(p),
            "bot": rec["username"] if rec else "", "live": rec["live"] if rec else 0}


def api(uid, action, d):
    if action == "list":
        return {"projects": [info(p) for p in store.db.projects.find({"owner": uid}).sort("updated", -1)]}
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
    if not editable(p):
        return {"error": "این پروژه در چت ساخته یا تغییر کرده؛ آن را در چت ویرایش کنید."}
    if action == "open":
        return {"project": info(p), "graph": json.loads(p["ui"])}
    if action == "save":
        nodes = compile_graph(d["graph"])
        store.db.projects.update_one({"_id": p["_id"], "owner": uid}, {"$set": {
            "nodes": nodes, "ui": json.dumps(d["graph"], ensure_ascii=False), "ui_nodes": nodes,
            "seq": max(int(x[1:]) for x in nodes), "updated": time.time()}})
        return {"ok": True}
    if action == "token":
        ok, msg = publish.connect(p, str(d.get("token", "")))
        return {"message": msg, "project": info(p)} if ok else {"error": msg}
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
