"""پیش‌نمایش زنده‌ی ربات هنگام ساخت هوش مصنوعی: درخت خوانای راست‌به‌چپ."""
import re, json, time
import registry
from tg import esc

LRM = "\u200e"
TAGS = {"message": "MSG", "ask": "ASK", "condition": "IF", "set": "SET", "save": "SAVE", "load": "LOAD",
        "erase": "DEL", "delay": "WAIT", "api": "API", "sub": "SUB"}
MAX_LINES = 30          # تلگرام هر پیام را به حدود ۱۰۰ قالب‌بندی محدود می‌کند


def clip(v, n=18):
    v = " ".join(re.sub(r"<[^>]+>", "", str(v or "")).split())
    return esc(v[:n] + ("…" if len(v) > n else ""))


def hint(n):
    c, t = n.get("cfg", {}), n["type"]
    v = (c.get("text") if t == "message" else c.get("var") if t in ("ask", "set") else
         c.get("coll") if t in ("save", "load", "erase") else c.get("rules") if t == "condition" else
         c.get("seconds") if t == "delay" else "")
    return f" \u2068{clip(v)}\u2069" if v else ""     # متن فارسی جهت خط را به‌هم نزند


def render(name, nodes, old=None, head="", done=False):
    old, seen, lines = old or {}, set(), []

    def kids(n):
        out = []
        for row in n.get("buttons", []):
            for b in row:
                out.append((f"[{clip(b.get('label'), 14)}] ", b.get("go"), "↗ url" if b.get("url") else ""))
        for port, t in n.get("next", {}).items():
            if t:
                out.append(("" if port == "next" else f"<i>{esc(port)}</i> → ", t, ""))
        return out

    def walk(i, prefix, edge, label, extra=""):
        stem = f"<code>{prefix}{edge}</code> " if edge else ""
        n = nodes.get(i)
        if not n:
            return lines.append(stem + label + (extra or "⏳ …"))
        if i in seen:
            return lines.append(f"{stem}{label}↩ /{i}")
        seen.add(i)
        mark = "" if not old else " 🟢" if i not in old else " 🟡" if old[i] != n else ""
        lines.append(f"{stem}{label}/{i} <b>{TAGS.get(n['type'], n['type'].upper())}</b>{hint(n)}{mark}")
        below = prefix + {"├─": "│  ", "└─": "   "}.get(edge, "")
        children = kids(n)
        for k, (lab, t, ex) in enumerate(children):
            walk(t, below, "└─" if k == len(children) - 1 else "├─", lab, ex)

    for i in sorted(nodes, key=lambda x: int(x[1:])):
        n = nodes[i]
        if n["type"] in registry.TRIGGERS:
            c = n.get("cfg", {})
            seen.add(i)
            title = "/" + clip(c.get("command")) if n["type"] == "command" else "“" + clip(c.get("match")) + "”"
            lines.append(f"\n⚡️ <code>{title}</code>")
            if n.get("next", {}).get("next"):
                walk(n["next"]["next"], "", "└─", "")

    loose = [i for i in nodes if i not in seen]
    data = sorted({str(n["cfg"].get("coll")) for n in nodes.values() if n.get("cfg", {}).get("coll")})
    names = sorted({str(n["cfg"].get("var")) for n in nodes.values() if n.get("cfg", {}).get("var")})
    buttons = sum(len(r) for n in nodes.values() for r in n.get("buttons", []))
    out = [f"🤖 <b>{clip(name, 32)}</b>  {head}", f"<code>{len(nodes)} nodes · {buttons} buttons</code>"]
    out += lines[:MAX_LINES]
    if len(lines) > MAX_LINES:
        out.append(f"<i>+{len(lines) - MAX_LINES} more lines</i>")
    info = []
    if data:
        info.append("🗃 DB: " + clip(", ".join(data), 80))
    if names:
        info.append("🔤 VARS: " + clip(", ".join(names), 80))
    if done and loose:
        info.append(f"⚠️ unlinked: " + " ".join("/" + i for i in loose[:6]))
    if done and old:
        info.append(f"🟢 new  🟡 edited  🗑 removed: {len(set(old) - set(nodes))}")
    if info:
        out.append("\n<blockquote expandable>" + "\n".join(info) + "</blockquote>")
    return "\n".join(LRM + x for x in "\n".join(out).split("\n"))


def partial(text):
    """بخش‌هایی که در خروجیِ ناتمام مدل کامل شده‌اند."""
    found, decoder = {}, json.JSONDecoder()
    for m in re.finditer(r'"(n\d{1,4})"\s*:\s*(?=\{)', text):
        try:
            n = decoder.raw_decode(text, m.end())[0]
        except ValueError:
            continue
        if n.get("type") in registry.NODES:
            found[m[1]] = {"id": m[1], "type": n["type"], "cfg": n.get("cfg") or {},
                           "next": n.get("next") or {}, "buttons": n.get("buttons") or []}
    return found


def live(ctx, name, nodes):
    """تابعی که با رسیدن هر تکه از پاسخ مدل، پیام را ویرایش می‌کند."""
    last = {"at": 0, "count": 0}

    def on_part(text):
        new = partial(text)
        if len(new) > last["count"] and time.time() - last["at"] >= 1.5:
            last.update(at=time.time(), count=len(new))
            try:
                ctx.view(render(name, {**nodes, **new}, nodes, "⏳ <code>building</code>"))
            except Exception:
                pass
    return on_part
