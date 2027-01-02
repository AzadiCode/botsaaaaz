"""پیش‌نمایش زنده‌ی ربات هنگام ساخت هوش مصنوعی: درخت خوانای راست‌به‌چپ."""
import re, json, time
import registry, validate
from tg import esc

LRM = "\u200e"
TAGS = {"message": "MSG", "ask": "ASK", "condition": "IF", "branch": "CASE", "set": "SET", "save": "SAVE",
        "load": "LOAD", "erase": "DEL", "delay": "WAIT", "pay": "PAY", "api": "API", "sub": "SUB"}
PORTS = {"yes": "Y", "no": "N", "error": "ERR", "empty": "EMPTY"}
MAX_LINES = 30          # تلگرام تعداد لینک و قالب در هر پیام را محدود می‌کند
USERNAME = {}


def tag(node, nid):
    """برچسب لاتین کوتاه یک بخش، مثل MSG 2 یا IF 4."""
    return f"{TAGS.get(node['type'], node['type'].upper())} {nid[1:]}"


def linker(ctx, pid):
    """لینک عمیق به تنظیمات هر بخش یا دکمه."""
    if pid and "name" not in USERNAME:
        r = ctx.bot.call("getMe")
        if r.get("ok") and r["result"].get("username"):
            USERNAME["name"] = r["result"]["username"]

    def link(text, *target):
        if not pid or "name" not in USERNAME:
            return text
        return text
    return link


def render(nodes, old=None, status="", done=False, link=lambda text, *t: text):
    old, seen, lines, count = old or {}, set(), [], {"b": 0}
    tag_ = lambda i: tag(nodes[i], i)

    def kids(i):
        n, out = nodes[i], []
        for r, row in enumerate(n.get("buttons", [])):
            for j, b in enumerate(row):
                count["b"] += 1
                label = link(f"[B{count['b']}]", i, r, j)
                out.append((label + " ", b.get("go"), "URL" if b.get("url") else "..."))
        for port, t in n.get("next", {}).items():
            for x in (t if isinstance(t, list) else [t]):
                if x:
                    out.append(("" if port == "next" else PORTS.get(port, port.upper()) + ": ", x, "..."))
        return out

    def walk(i, prefix, edge, label, pending="..."):
        stem = f"<code>{prefix}{edge}</code> " + label
        if i not in nodes:
            return lines.append(stem + pending)
        if i in seen:
            return lines.append(stem + "&gt; " + link(f"#{i[1:]}", i))
        seen.add(i)
        mark = "" if not old else "  *NEW" if i not in old else "  *EDIT" if old[i] != nodes[i] else ""
        lines.append(stem + link(tag_(i), i) + mark)
        below = prefix + {"├─": "│  ", "└─": "   "}[edge]
        children = kids(i)
        for k, (lab, t, pend) in enumerate(children):
            walk(t, below, "└─" if k == len(children) - 1 else "├─", lab, pend)

    for i in sorted(nodes, key=lambda x: int(x[1:])):
        n = nodes[i]
        if n["type"] in registry.TRIGGERS:
            c = n.get("cfg", {})
            seen.add(i)
            cmd = str(c.get("command", ""))
            title = "/" + cmd if n["type"] == "command" and cmd.isascii() else "TEXT"
            lines.append(f"\n<code>{esc(title)}</code>  " + link(f"#{i[1:]}", i))
            t0 = n.get("next", {}).get("next")
            for x in (t0 if isinstance(t0, list) else [t0]):
                if x:
                    walk(x, "", "└─", "")

    loose = [i for i in nodes if i not in seen]
    buttons = sum(len(r) for n in nodes.values() for r in n.get("buttons", []))
    errors = sum(1 for x in validate.check(nodes) if x[0] == "error") if done else 0
    status = status or (f"ERR {errors}" if errors else "OK")
    out = [f"<b>BOT</b> · <code>{len(nodes)}N {buttons}BTN · {status}</code>"] + lines[:MAX_LINES]
    if len(lines) > MAX_LINES:
        out.append(f"<code>+{len(lines) - MAX_LINES} MORE</code>")
    foot = []
    for key, head in (("coll", "DB"), ("var", "VAR")):
        found = sorted({str(n["cfg"][key]) for n in nodes.values() if n.get("cfg", {}).get(key)})
        if found:
            foot.append(f"{head}: {esc(', '.join(found)[:80])}")
    if done and loose:
        foot.append(f"UNLINKED: {len(loose)}")
    if done and old and set(old) - set(nodes):
        foot.append(f"REMOVED: {len(set(old) - set(nodes))}")
    out += [""] * bool(foot) + foot
    return "\n".join(LRM + x for x in "\n".join(out).split("\n"))


def compose(tree, answer):
    """درخت بالا و پاسخ هوش مصنوعی زیر آن، در یک پیام."""
    return tree + "\n────────────\n" + answer if tree else answer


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


def live(ctx, nodes, status):
    """تابعی که با رسیدن هر تکه از پاسخ مدل، درخت را ویرایش می‌کند."""
    last = {"at": 0, "count": 0}

    def on_part(text):
        new = partial(text)
        if len(new) > last["count"] and time.time() - last["at"] >= 1.5:
            last.update(at=time.time(), count=len(new))
            try:
                ctx.view(compose(render({**nodes, **new}, nodes, "BUILDING..."), status))
            except Exception:
                pass
    return on_part
