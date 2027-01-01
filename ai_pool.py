"""استخر مدل‌ها (الگوی AIbotsaz): اولویت، جایگزینی خودکار، استراحت مدل خراب، تست و مدیریت ادمین."""
import json, re, time, threading, logging
import requests
import config, db as store
from tg import esc
from ui import B

log = logging.getLogger("studio")
HEALTH = {}   # model -> ok, fail, sec, bad_until, error  (در حافظه؛ با ری‌استارت صفر می‌شود)


TRACE = threading.local()   # تماس‌های مدل در درخواست جاری


def trace_text(total):
    calls = getattr(TRACE, "calls", [])
    return f"⏱ {round(total)}ث" + "".join(f" · {m.split('@')[-1]} {s}ث{why}" for m, s, why in calls)


def settings():
    return {"_id": "models", "added": [], "off": [], "primary": "", "providers": {}, **(store.db.meta.find_one({"_id": "models"}) or {})}


def put(s):
    if store.db.meta.find_one({"_id": "models"}):
        store.db.meta.update_one({"_id": "models"}, {"$set": {k: s[k] for k in ("added", "off", "primary", "providers")}})
    else:
        store.db.meta.insert_one(dict(s))


def provider(ref):
    """«2@model» یعنی سرویس شماره‌ی ۲؛ بدون شماره یعنی سرویس اصلی. خروجی: (url, key, model)."""
    m = re.match(r"([1-9])@(.+)", ref)
    p, model = (m[1] + "_", m[2]) if m else ("", ref)
    saved = settings()["providers"].get(m[1]) if m else None
    if saved:                                   # سرویسی که از داخل ربات اضافه شده
        return saved["url"], store.decrypt(saved["key"]), model
    return config.env(f"AI_{p}BASE_URL"), config.env(f"AI_{p}API_KEY"), model


def names():
    s = settings()
    split = lambda raw: [m.strip() for m in re.split(r"[,;\n]+", raw) if m.strip()]
    found = split(",".join(config.env(k) for k in ("AI_MODELS", "AI_MODEL", "AI_FALLBACK_MODELS")))
    for i in range(1, 10):
        found += [f"{i}@{m}" for m in split(config.env(f"AI_{i}_MODELS"))]
    for i, p in s["providers"].items():
        found += [f"{i}@{m}" for m in p["models"]]
    found = [m for m in found + s["added"] if all(provider(m)[:2])]   # فقط سرویس‌های دارای آدرس و کلید
    return sorted(dict.fromkeys(found), key=lambda m: m != s["primary"])


def order():
    on = [m for m in names() if m not in settings()["off"]]
    ready = [m for m in on if HEALTH.get(m, {}).get("bad_until", 0) <= time.time()]
    return ready or on


class AIError(Exception):
    """خطای قابل‌توضیح برای کاربر."""


def explain(e):
    """علت واقعی خطا به زبان ساده (بدون آدرس یا کلید)."""
    if isinstance(e, AIError):
        return str(e)
    code = getattr(getattr(e, "response", None), "status_code", None)
    if code:
        return {401: "کلید سرویس هوش مصنوعی پذیرفته نشد.", 403: "سرویس هوش مصنوعی دسترسی نداد.",
                404: "نام مدل یا آدرس سرویس اشتباه است.", 413: "درخواست برای این مدل بیش از حد بزرگ است.",
                429: "سهمیه‌ی سرویس هوش مصنوعی پر شده؛ کمی بعد دوباره بفرستید."}.get(
                    code, f"سرویس هوش مصنوعی خطای {code} داد.")
    if isinstance(e, requests.Timeout):
        return "مدل در زمان مقرر پاسخ نداد."
    return "ارتباط با هوش مصنوعی برقرار نشد."


def read_stream(r, on_part, deadline):
    """خروجی: (متن، finish_reason)."""
    text, raw, finish = "", [], None
    for line in r.iter_lines():
        if time.time() > deadline:
            raise AIError("پاسخ مدل بیش از حد طول کشید.")
        line = line.decode("utf-8", "replace")
        raw.append(line)
        if line.startswith("data:") and "[DONE]" not in line:
            for c in json.loads(line[5:]).get("choices") or []:
                text += (c.get("delta") or {}).get("content") or ""
                finish = c.get("finish_reason") or finish
            on_part(text)
    if text:
        return text, finish
    # سرویسی که استریم ندارد، پاسخ کامل معمولی می‌دهد
    try:
        c = json.loads("\n".join(raw))["choices"][0]
        return c["message"]["content"], c.get("finish_reason")
    except (ValueError, KeyError, IndexError):
        return "\n".join(raw), finish


def join_parts(head, tail):
    """ادامه‌ی پاسخ را می‌چسباند؛ قاب کد و تکرارِ انتهای قبلی حذف می‌شود."""
    tail = re.sub(r"^\s*```(?:json)?[ \t]*\n?", "", tail)
    for n in range(min(len(head), len(tail), 200), 15, -1):
        if head.endswith(tail[:n]):
            return head + tail[n:]
    return head + tail


def parse(content):
    text = re.sub(r"<think>.*?</think>", "", content or "", flags=re.S)
    try:
        out = json.loads(text[text.index("{"):text.rindex("}") + 1])
    except ValueError:
        raise AIError("پاسخ مدل ناقص یا خراب بود.")
    if not isinstance(out, dict):
        raise AIError("پاسخ مدل ساختار درستی نداشت.")
    return out


def call(model, messages, timeout=90, on_part=None):
    h = HEALTH.setdefault(model, {"ok": 0, "fail": 0, "sec": 0, "bad_until": 0, "error": ""})
    url, key, name = provider(model)
    url = url.rstrip("/").removesuffix("/chat/completions")
    started = time.time()
    deadline = started + timeout
    try:
        full, sent = "", messages
        for _ in range(3):                      # پاسخ قطع‌شده تا دو بار ادامه داده می‌شود
            left = deadline - time.time()
            if left < 3:
                raise AIError("مدل در زمان مقرر پاسخ را کامل نکرد.")
            extra = {"stream": True} if on_part else {}
            r = requests.post(url + "/chat/completions", timeout=min(left, int(config.env("AI_IDLE_SECONDS", "60"))) if on_part else left, stream=bool(on_part),
                              headers={"Authorization": "Bearer " + key},
                              json={"model": name, "messages": sent, "temperature": 0.2,
                                    "max_tokens": int(config.env("AI_MAX_TOKENS", "8000")), **extra})
            r.raise_for_status()
            if on_part:
                content, finish = read_stream(r, lambda t, head=full: on_part(join_parts(head, t) if head else t), deadline)
            else:
                c = r.json()["choices"][0]
                content, finish = c["message"]["content"], c.get("finish_reason")
            full = join_parts(full, content or "") if full else (content or "")
            if finish != "length":
                break
            if not full.strip():
                raise AIError("سقف توکن مدل پر شد و پاسخی نداد؛ AI_MAX_TOKENS را بیشتر کنید.")
            sent = messages + [{"role": "assistant", "content": full},
                               {"role": "user", "content": "پاسخ قطع شد. فقط ادامه را دقیقاً از همان نویسه بنویس؛ بدون تکرار و توضیح."}]
        else:
            raise AIError("پاسخ مدل بزرگ‌تر از سقف بود؛ درخواست را مرحله‌ای بفرستید.")
        out = parse(full)
    except Exception as e:
        code = getattr(getattr(e, "response", None), "status_code", None)
        rest = {404: 21600, 401: 1800, 403: 1800, 429: 300}.get(code, 600 if code and code >= 500 else 120)
        if isinstance(e, AIError):
            rest = 30
        h.update(fail=h["fail"] + 1, bad_until=time.time() + rest, error=str(code or type(e).__name__))
        raise
    h.update(ok=h["ok"] + 1, sec=round(time.time() - started, 1), bad_until=0, error="")
    return out


def budget():
    """سقف زمان کل یک درخواست کاربر (ثانیه)."""
    return int(config.env("AI_TOTAL_SECONDS", "240"))


def ask(messages, on_part=None, timeout=90, deadline=None):
    deadline = deadline or time.time() + budget()
    last = AIError("هیچ مدل فعالی نیست.")
    for model in order()[:int(config.env("AI_MAX_MODEL_TRIES", "4"))]:
        left = deadline - time.time()
        if left < 5:
            break
        started, calls = time.time(), getattr(TRACE, "calls", [])
        try:
            out = call(model, messages, timeout=min(timeout, left), on_part=on_part)
            calls.append((model, round(time.time() - started), ""))
            return out
        except Exception as e:
            calls.append((model, round(time.time() - started), " ✖ " + explain(e)))
            log.warning("ai model %s: %s", model, HEALTH[model]["error"])
            last = e
    raise last


def panel(ctx, note=""):
    off, rows, lines = settings()["off"], [], []
    for i, m in enumerate(names()):
        h = HEALTH.get(m, {})
        icon = "⏸" if m in off else "🔴" if h.get("error") else "🟢" if h.get("ok") else "⚪️"
        lines.append(f"{icon} {i + 1}. <code>{esc(m)}</code>\nموفق {h.get('ok', 0)} | خطا {h.get('fail', 0)} | "
                     f"{h.get('sec', 0)}ث {esc(h.get('error', ''))}")
        rows.append([B(f"⭐️ اصلی {i + 1}", f"models:p:{i}"), B(("▶️ فعال " if m in off else "⏸ توقف ") + str(i + 1), f"models:x:{i}")])
    extra = [[B("➕ افزودن سرویس", "models:new"), B("🧪 تست همه", "models:t")]]
    for i, p in settings()["providers"].items():
        extra.append([B(f"➕ مدل به سرویس {i}", f"models:m:{i}"), B(f"🗑 حذف سرویس {i} ({p['url'].split('/')[2]})", f"models:d:{i}")])
    rows = rows[-20:] + extra
    ctx.say(note + "\n".join(lines or ["مدلی تنظیم نشده."]) + "", rows)


def test(ctx):
    """هر مدل باید یک ربات کوچک واقعی بسازد که از اعتبارسنج موتور رد شود."""
    import ai_builder
    request = "REQUEST: رباتی که با /start نام کاربر را بپرسد و به او سلام کند."
    messages = [{"role": "system", "content": ai_builder.RULES},
                {"role": "user", "content": json.dumps({"CATALOG": ai_builder.catalog()}, ensure_ascii=False) + request}]
    for m in names():
        try:
            out = call(m, messages, 60)
            nodes, errors = ai_builder.apply({}, out)
            kinds = {n["type"] for n in nodes.values()}
            if errors or "ask" not in kinds:
                result = "⚠️ پاسخ داد ولی ربات درست نساخت: " + esc("; ".join(errors[:2]) or "بدون دریافت ورودی")
            else:
                result = f"✅ قبول ({HEALTH[m]['sec']}ث)"
        except Exception:
            result = "❌ خطا: " + esc(HEALTH[m]["error"])
        ctx.say(f"<code>{esc(m)}</code>\n{result}")
    panel(ctx, "تست تمام شد.\n")


def callback(ctx, args):
    if ctx.uid not in config.ADMIN_IDS:
        return
    if args[0] == "t":
        ctx.say("⏳ تست مدل‌ها…")
        return threading.Thread(target=test, args=(ctx,), daemon=True).start()
    if args[0] == "show":
        return panel(ctx)
    if args[0] == "gaps":
        import ai_builder
        return ctx.say(ai_builder.gaps_text(), [[B("🏠 خانه", "h")]])
    if args[0] == "m":
        ctx.state({"s": "prov", "add": args[1]})
        return ctx.say("نام مدل تازه را بفرستید (چند تا با کاما).")
    if args[0] == "new":
        return ctx.say("کدام سرویس؟", [[B(k, f"models:s:{k}") for k in PRESETS], [B("سرویس دیگر", "models:s:other")]])
    if args[0] == "s":
        url = PRESETS.get(args[1], "")
        ctx.state({"s": "prov", "url": url})
        return ctx.say("کلید API را بفرستید (پیام بلافاصله پاک می‌شود)." if url else
                       "آدرس پایه (Base URL) سازگار با OpenAI را بفرستید.")
    if args[0] == "d":
        s = settings()
        s["providers"].pop(args[1], None)
        s["added"] = [x for x in s["added"] if not x.startswith(args[1] + "@")]
        s["off"] = [x for x in s["off"] if not x.startswith(args[1] + "@")]
        put(s)
        return panel(ctx, "حذف شد.\n")
    s, m = settings(), names()[int(args[1])]
    if args[0] == "p":
        s["primary"] = m
        s["off"] = [x for x in s["off"] if x != m]
    else:
        s["off"] = [x for x in s["off"] if x != m] if m in s["off"] else s["off"] + [m]
    put(s)
    panel(ctx)


PRESETS = {"Gemini": "https://generativelanguage.googleapis.com/v1beta/openai",
           "Groq": "https://api.groq.com/openai/v1", "OpenRouter": "https://openrouter.ai/api/v1",
           "OpenAI": "https://api.openai.com/v1"}


def wizard(ctx, st, msg):
    """آدرس ← کلید ← مدل‌ها؛ فقط ادمین."""
    if ctx.uid not in config.ADMIN_IDS:
        return ctx.state(None)
    text = (msg.get("text") or "").strip()
    if st.get("add"):
        s, new = settings(), [m.strip() for m in re.split(r"[,،\n]+", text) if m.strip()]
        p = s["providers"].get(st["add"])
        if p and new:
            p["models"] = list(dict.fromkeys(p["models"] + new))[:20]
            put(s)
        ctx.state(None)
        return panel(ctx)
    if not st.get("url"):
        if not re.match(r"https://[^/\s]+", text):
            return ctx.say("آدرس باید با https:// شروع شود.")
        ctx.state({**st, "url": text.rstrip("/").removesuffix("/chat/completions")})
        return ctx.say("حالا کلید API را بفرستید (پیام بلافاصله پاک می‌شود).")
    if not st.get("key"):
        ctx.bot.call("deleteMessage", chat_id=ctx.chat, message_id=msg["message_id"])
        if len(text) < 8 or " " in text:
            return ctx.say("این کلید معتبر به نظر نمی‌رسد؛ دوباره بفرستید.")
        ctx.state({**st, "key": store.encrypt(text)})
        try:
            r = requests.get(st["url"] + "/models", timeout=20, headers={"Authorization": "Bearer " + text})
            r.raise_for_status()
            found = [str(x["id"]).removeprefix("models/") for x in r.json()["data"]][:40]
        except Exception:
            found = []
        listing = "\n".join(f"<code>{esc(x)}</code>" for x in found)
        return ctx.say("نام یک یا چند مدل را با کاما بفرستید." + ("\nمدل‌های این سرویس:\n" + listing if found else
                       "\n⚠️ فهرست مدل‌ها دریافت نشد؛ اگر آدرس یا کلید اشتباه باشد تست رد می‌شود."))
    models = [m.strip() for m in re.split(r"[,،\n]+", text) if m.strip()][:10]
    if not models:
        return ctx.say("نام مدل را بفرستید.")
    s = settings()
    free = [str(i) for i in range(1, 10) if str(i) not in s["providers"] and not config.env(f"AI_{i}_BASE_URL")]
    if not free:
        return ctx.say("سقف سرویس‌ها پر است.")
    s["providers"][free[0]] = {"url": st["url"], "key": st["key"], "models": models}
    put(s)
    ctx.state(None)
    panel(ctx, f"✅ سرویس {free[0]} ذخیره شد. «تست همه» را بزنید.\n")
