"""نمای درختی زنده: یک پیام سنجاق‌شده که بعد از هر تغییر، خودش ویرایش می‌شود."""
import re, hashlib
import validate, editor, db as store
from tg import esc


def clip(v, n=45):
    v = " ".join(re.sub(r"<[^>]+>", "", str(v)).split())
    return v[:n] + ("…" if len(v) > n else "")


def details(n):
    c, t = n.get("cfg", {}), n["type"]
    out = [f"✉️ {clip(c['text'])}"] if c.get("text") else []
    if t == "ask":
        out.append(f"ذخیره در: {c.get('var')} ({c.get('kind') or 'text'})")
    elif t == "condition":
        out.append("شرط: " + clip(c.get("rules", "")))
    elif t in ("save", "load", "erase"):
        out.append(f"داده: {c.get('coll')}")
    buttons = [b["label"] for row in n.get("buttons", []) for b in row]
    if buttons:
        out.append("🔘 " + clip(" | ".join(buttons), 70))
    return out


def render(p):
    nodes = p["nodes"]
    found = validate.check(nodes)
    errors = [m for level, _, m in found if level == "error"]
    head = (f"🗺 {p['name']}\n{len(nodes)} بخش | " + (f"⛔️ {len(errors)} خطا: {clip(errors[0], 60)}" if errors else "✅ سالم"))
    lines = []
    for line in editor.tree_lines(nodes):
        lines.append(line)
        m = re.search(r"(\d+)\. ", line)
        if m and not line.endswith("↩︎") and f"n{m[1]}" in nodes:
            pad = " " * (line.find(line.lstrip(" │├└─")) + 3)
            lines += [pad + "· " + d for d in details(nodes["n" + m[1]])]
    text = head + "\n\n" + "\n".join(lines)
    return text if len(text) <= 3900 else text[:3850] + "\n… (ادامه در «🌳 ساختار ربات»)"


def refresh(ctx):
    try:
        user = store.db.users.find_one({"_id": ctx.uid}) or {}
        p = store.db.projects.find_one({"_id": user.get("last"), "owner": ctx.uid})
        if not p or not p.get("nodes"):
            return
        text, old = render(p), user.get("preview") or {}
        mark = hashlib.md5(text.encode()).hexdigest()
        if old.get("hash") == mark:
            return
        data = dict(chat_id=ctx.chat, text=esc(text), parse_mode="HTML")
        msg = old.get("msg")
        if msg:
            r = ctx.bot.call("editMessageText", message_id=msg, **data)
            if not r.get("ok") and "not modified" not in str(r.get("description")):
                msg = None
        if not msg:
            r = ctx.bot.call("sendMessage", **data)
            if not r.get("ok"):
                return
            msg = r["result"]["message_id"]
            ctx.bot.call("pinChatMessage", chat_id=ctx.chat, message_id=msg, disable_notification=True)
        store.db.users.update_one({"_id": ctx.uid}, {"$set": {"preview": {"msg": msg, "hash": mark}}})
    except Exception:
        store.log_event("preview", "error", "نمای درختی به‌روز نشد")
