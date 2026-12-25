"""مغز هوشمند: درخواست فارسی ← تغییر در نمودار موتور. فقط از قابلیت‌های registry استفاده می‌کند."""
import json, re, copy, time, threading, logging
import requests
import config, registry, validate, db as store
from tg import esc
from ui import B, project

log = logging.getLogger("studio")
BUSY = set()

RULES = """تو معمار ربات تلگرام هستی و فقط با بخش‌های CATALOG می‌سازی. فقط یک JSON برگردان:
{"reply":"توضیح کوتاه و ساده","question":"","name":"نام ربات","upsert":{"n1":{"type":"command","cfg":{"command":"start"},"next":{"next":"n2"},"buttons":[]}},"delete":[],"gaps":[{"key":"english_snake","need":"خواسته‌ی کاربر","missing":"قابلیتی که موتور ندارد"}]}
- شناسه‌ها n1,n2,... ؛ در upsert هر بخش کامل نوشته شود و بخش‌های بدون تغییر نیایند.
- buttons فقط روی message: ردیف‌ها [[{"label":"..","go":"n3"}]] یا url.
- متغیر در متن {name} ، سراسری {g.name} ، شناسه ادمین و مقدارهای نامعلوم را از خود کاربر بپرس.
- اگر ابهام اساسی است فقط question را پر کن و چیزی نساز.
- اگر موتور کاری را نمی‌تواند، وانمود نکن: در reply بگو و در gaps ثبت کن. برای نیاز مشابه، همان key موجود در KNOWN_GAPS را بده.
- برای عیب‌یابی، PROBLEMS و LOGS را بررسی و علت را ساده بگو."""


def catalog():
    # از registry ساخته می‌شود؛ هر قابلیت تازه‌ی موتور خودکار به هوش مصنوعی می‌رسد
    return {t: {"what": s["what"], "cfg": {f[0]: f[2] + ("*" if f[4] else "") for f in s["fields"]},
                "ports": list(s["ports"])} for t, s in registry.NODES.items()}


def ask_model(messages):
    url = config.env("AI_BASE_URL").rstrip("/").removesuffix("/chat/completions")
    r = requests.post(url + "/chat/completions", timeout=120,
                      headers={"Authorization": "Bearer " + config.env("AI_API_KEY")},
                      json={"model": config.env("AI_MODEL"), "messages": messages,
                            "temperature": 0.2, "max_tokens": int(config.env("AI_MAX_TOKENS", "8000"))})
    r.raise_for_status()
    text = r.json()["choices"][0]["message"]["content"]
    text = re.sub(r"<think>.*?</think>", "", text, flags=re.S)
    return json.loads(text[text.index("{"):text.rindex("}") + 1])


def apply(nodes, out):
    """تغییرات را روی کپی اعمال و سخت‌گیرانه بررسی می‌کند: (nodes, errors)."""
    new, errors = copy.deepcopy(nodes), []
    for nid in out.get("delete") or []:
        new.pop(nid, None)
    for nid, n in (out.get("upsert") or {}).items():
        spec = registry.NODES.get(n.get("type")) if isinstance(n, dict) else None
        if not re.fullmatch(r"n\d{1,4}", nid) or not spec:
            errors.append(f"{nid}: شناسه یا نوع نامعتبر")
            continue
        cfg, nxt, rows = n.get("cfg") or {}, n.get("next") or {}, n.get("buttons") or []
        bad = set(cfg) - {f[0] for f in spec["fields"]} - {"kb"} | set(nxt) - set(spec["ports"])
        if bad:
            errors.append(f"{nid}: کلید ناشناخته {sorted(bad)}")
        if any(not isinstance(b, dict) or not b.get("label") for row in rows for b in row):
            errors.append(f"{nid}: دکمه‌ی نامعتبر")
            continue
        new[nid] = {"id": nid, "type": n["type"], "cfg": cfg, "next": nxt, "buttons": rows}
    if len(new) > config.MAX_NODES:
        errors.append("تعداد بخش‌ها بیش از سقف است")
    if not errors:
        try:
            errors = [f"{n}: {m}" for level, n, m in validate.check(new) if level == "error"]
        except Exception as e:
            errors = ["ساختار نامعتبر: " + type(e).__name__]
    return new, errors


def report_gap(ctx, key, need, missing):
    key = re.sub(r"\W+", "_", str(key).lower())[:40] or "unknown"
    g = store.db.gaps.find_one({"_id": key})
    users = sorted(set((g or {}).get("users", [])) | {ctx.uid})
    rec = {"count": (g or {}).get("count", 0) + 1, "users": users, "need": str(need)[:500],
           "missing": str(missing)[:500], "at": time.time()}
    if g:
        store.db.gaps.update_one({"_id": key}, {"$set": rec})
    else:
        store.db.gaps.insert_one({"_id": key, **rec})
    if not g or rec["count"] in (3, 10, 30):
        for admin in config.ADMIN_IDS:
            ctx.bot.call("sendMessage", chat_id=admin, parse_mode="HTML",
                         text=f"🧩 <b>نیاز موتور</b> <code>{key}</code> (بار {rec['count']})\n"
                              f"خواسته: {esc(rec['need'])}\nکمبود: {esc(rec['missing'])}")


def gaps_text():
    top = sorted(store.db.gaps.find({}), key=lambda g: -g["count"])[:15]
    return "\n\n".join(f"<code>{g['_id']}</code> ×{g['count']} ({len(g['users'])} کاربر)\n{esc(g['missing'][:150])}"
                       for g in top) or "نیاز ثبت‌شده‌ای نیست."


def build(ctx, p, request):
    nodes = p["nodes"] if p else {}
    info = {"CATALOG": catalog(), "CURRENT": nodes, "HISTORY": (p or {}).get("chat", []),
            "PROBLEMS": validate.check(nodes) if nodes else [],
            "LOGS": [str(x.get("msg"))[:200] for x in store.db.logs.find({"pid": p["_id"]})][-8:] if p else [],
            "KNOWN_GAPS": [g["_id"] for g in store.db.gaps.find({})][:60]}
    messages = [{"role": "system", "content": RULES},
                {"role": "user", "content": json.dumps(info, ensure_ascii=False, default=str) + "\nREQUEST: " + request}]
    for _ in range(3):
        out = ask_model(messages)
        new, errors = apply(nodes, out)
        changed = bool(out.get("upsert") or out.get("delete"))
        if not changed or not errors:
            break
        messages += [{"role": "assistant", "content": json.dumps(out, ensure_ascii=False)},
                     {"role": "user", "content": "خطاها را اصلاح و JSON کامل را دوباره بده: " + json.dumps(errors, ensure_ascii=False)}]
    for g in (out.get("gaps") or [])[:3]:
        report_gap(ctx, g.get("key"), g.get("need") or request, g.get("missing"))
    if changed and errors:
        report_gap(ctx, "ai_build_failed", request, "; ".join(errors[:4]))
        return ctx.say("نتوانستم نسخه‌ی سالمی بسازم؛ چیزی تغییر نکرد. درخواست را ساده‌تر یا مرحله‌ای بفرستید.")
    answer = str(out.get("question") or out.get("reply") or "انجام شد.")[:3000]
    if not changed and not p:
        ctx.state({"s": "ai", "pid": "", "asked": request[-1500:]})
        return ctx.say(esc(answer))
    if not p:
        if store.db.projects.count_documents({"owner": ctx.uid}) >= config.MAX_PROJECTS:
            return ctx.say("سقف پروژه‌ها پر است.")
        p = {"_id": store.new_id(), "owner": ctx.uid, "name": str(out.get("name") or "ربات من")[:40],
             "about": "", "nodes": {}, "seq": 0, "updated": time.time()}
        store.db.projects.insert_one(dict(p))
    change = {"chat": (p.get("chat", []) + [request[:500], answer[:500]])[-8:], "updated": time.time()}
    if changed:
        change.update(prev=nodes, nodes=new, seq=max([p["seq"]] + [int(x[1:]) for x in new]))
    store.db.projects.update_one({"_id": p["_id"]}, {"$set": change})
    pid = p["_id"]
    ctx.state({"s": "ai", "pid": pid})
    rows = [[B("🧪 تست", f"sim:{pid}"), B("🚀 انتشار", f"pub:{pid}")],
            [B("🔌 اتصال توکن", f"conn:{pid}"), B("📂 پروژه", f"p:{pid}")]]
    if changed and nodes:
        rows.append([B("↩️ برگرداندن تغییر", f"undo:{pid}")])
    ctx.say(esc(answer), rows)


def submit(ctx, pid, text):
    if not config.env("AI_API_KEY"):
        return ctx.say("هوش مصنوعی هنوز تنظیم نشده است.")
    if not text or ctx.uid in BUSY:
        return ctx.say("درخواست قبلی در حال ساخت است…" if text else "درخواست را به‌صورت متن بنویسید.")
    asked = (ctx.user.get("state") or {}).get("asked")
    if asked:
        text = asked + "\n" + text
    BUSY.add(ctx.uid)
    ctx.say("⏳ در حال بررسی و ساخت…")

    def work():
        try:
            build(ctx, project(ctx, pid) if pid else None, text[:3000])
        except Exception as e:
            log.warning("ai: %s %s", type(e).__name__, getattr(getattr(e, "response", None), "status_code", ""))
            ctx.say("خطا در ارتباط با هوش مصنوعی؛ دوباره بفرستید.")
        finally:
            BUSY.discard(ctx.uid)
    threading.Thread(target=work, daemon=True).start()


def start(ctx, pid=""):
    ctx.state({"s": "ai", "pid": pid})
    ctx.say("🤖 ساده بنویسید چه می‌خواهید، یا چه چیزی درست کار نمی‌کند.", [[B("✖️ خروج", f"p:{pid}" if pid else "h")]])


def undo(ctx, pid):
    p = project(ctx, pid)
    if not p or not p.get("prev"):
        return ctx.say("تغییری برای برگرداندن نیست.")
    store.db.projects.update_one({"_id": pid}, {"$set": {"nodes": p["prev"], "prev": None}})
    ctx.say("↩️ برگشت.", [[B("📂 پروژه", f"p:{pid}")]])
