"""موتور نقشه‌ی کار: قدم‌های کوتاهِ هوش مصنوعی را با کد به بلوک‌های کامل تبدیل می‌کند."""
import copy

GUIDE = """
- برای کارهای رایج به‌جای upsert فقط "steps" بده (موتور خودش بلوک و اتصال می‌سازد):
 {"op":"command","id":"n1","command":"start","to":"n2"}
 {"op":"menu","id":"n2","text":"..","items":[["برچسب","n3"]]}
 {"op":"page","id":"n3","text":"..","back":"n2"}
 {"op":"form","id":"n4","questions":[["name","نامت؟"]],"done":"ثبت شد {name}","back":"n2"}  (داده را فقط می‌پرسد، ذخیره نمی‌کند)
 {"op":"text","id":"n3","text":"متن تازه"}  {"op":"button","id":"n2","label":"..","to":"n5"}  {"op":"delete","id":"n5"}
 برای هر چیز دیگر (ذخیره، شرط، مدیر و ...) همان upsert را بده."""


def _msg(nid, text, rows=()):
    return {"id": nid, "type": "message", "cfg": {"text": text}, "next": {}, "buttons": list(rows)}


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
            else:
                errors.append(f"قدم {k}: op ناشناخته")
        except (KeyError, TypeError, ValueError, AttributeError):
            errors.append(f"قدم {k}: ناقص یا اشاره به بخش ناموجود")
    out["upsert"] = {**explicit, **up}
    out["delete"] = sorted(drop)
    return errors
