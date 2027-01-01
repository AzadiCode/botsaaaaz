"""استخر مدل‌ها (الگوی AIbotsaz): اولویت، جایگزینی خودکار، استراحت مدل خراب، تست و مدیریت ادمین."""
import json, re, time, threading, logging
import hashlib
from concurrent.futures import ThreadPoolExecutor, as_completed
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


PRESETS = {"Gemini": "https://generativelanguage.googleapis.com/v1beta/openai",
           "Groq": "https://api.groq.com/openai/v1", "OpenRouter": "https://openrouter.ai/api/v1",
           "OpenAI": "https://api.openai.com/v1"}
HOME = [B("بازگشت", "models:show")]


def mid(m):
    """شناسه‌ی ثابت دکمه؛ با جابه‌جا شدن ترتیب، دکمه‌ی قدیمی روی مدل دیگری عمل نمی‌کند."""
    return hashlib.md5(m.encode()).hexdigest()[:10]


def split_names(text):
    return list(dict.fromkeys(x.strip() for x in re.split(r"[,،\n]+", text) if x.strip()))


def status(m, s):
    h = HEALTH.get(m, {})
    if m in s["off"]:
        return "○", "خاموش"
    if h.get("error"):
        return "✕", f"خطا {h['error']}"
    return ("●", f"{h.get('sec', 0)}ث") if h.get("ok") else ("●", "تست‌نشده")


def host(url):
    return url.split("//")[-1].split("/")[0]


def panel(ctx, note=""):
    s, rows = settings(), []
    found = names()
    for m in found:
        mark, info = status(m, s)
        star = "★ " if m == s["primary"] else ""
        rows.append([B(f"{mark} {star}{m.split('@', 1)[-1][-30:]}  ({info})", f"models:v:{mid(m)}")])
    rows = rows[:30] + [[B("تست همه", "models:t"), B("سرویس‌ها", "models:srv"), B("افزودن", "models:new")], [B("خانه", "h")]]
    ctx.view(note + ("<b>مدل‌ها</b>\n★ اصلی · ● روشن · ✕ خطادار · ○ خاموش" if found else
                     "هنوز مدلی نیست؛ «افزودن» را بزنید."), rows)


def detail(ctx, m, note=""):
    s, h = settings(), HEALTH.get(m, {})
    url = provider(m)[0]
    stored = m in s["added"] or any(m == f"{i}@{x}" for i, p in s["providers"].items() for x in p["models"])
    k = mid(m)
    rows = [[B("اصلی شود", f"models:p:{k}"), B("روشن کن" if m in s["off"] else "خاموش کن", f"models:x:{k}")],
            [B("تست", f"models:one:{k}")] + ([B("حذف مدل", f"models:rm:{k}")] if stored else []), HOME]
    ctx.view(note + f"<code>{esc(m.split('@', 1)[-1])}</code>\nسرویس: {esc(host(url))}\nوضعیت: {esc(status(m, s)[1])}"
             f"\nموفق {h.get('ok', 0)} · خطا {h.get('fail', 0)}" + ("" if stored else "\nاز متغیرهای سرور آمده است."), rows)


def services(ctx, note=""):
    rows = [[B(f"{i}. {host(p['url'])}  ({len(p['models'])} مدل)", f"models:sv:{i}")] for i, p in settings()["providers"].items()]
    ctx.view(note + "<b>سرویس‌ها</b>" + ("" if rows else "\nسرویسی از داخل ربات اضافه نشده."),
             rows + [[B("سرویس تازه", "models:new")], HOME])


def probe(m):
    """مدل باید یک ربات کوچک بسازد که موتور قبولش کند: (قبول؟, توضیح)."""
    import ai_builder
    messages = [{"role": "system", "content": ai_builder.RULES},
                {"role": "user", "content": json.dumps({"CATALOG": ai_builder.catalog(), "APPROVED": True}, ensure_ascii=False)
                 + "\nREQUEST: رباتی که با /start نام کاربر را بپرسد و به او سلام کند."}]
    try:
        nodes, errors = ai_builder.apply({}, call(m, messages, 60))
        if errors or "ask" not in {n["type"] for n in nodes.values()}:
            return False, "پاسخ داد ولی ربات درست نساخت"
        return True, f"{HEALTH[m]['sec']}ث"
    except Exception as e:
        return False, explain(e)


def test(ctx, models):
    """هم‌زمان تست می‌کند و نتیجه را روی همان یک پیام نشان می‌دهد."""
    done = {}

    def show(rows=None):
        lines = [(("✓" if done[m][0] else "✕") + f" {esc(m.split('@', 1)[-1])}: {esc(done[m][1])}") if m in done
                 else f"… {esc(m.split('@', 1)[-1])}" for m in models]
        ctx.view(f"<b>تست مدل‌ها</b> {len(done)}/{len(models)}\n" + "\n".join(lines), rows)

    show()
    with ThreadPoolExecutor(4) as pool:
        jobs = {pool.submit(probe, m): m for m in models}
        for job in as_completed(jobs):
            done[jobs[job]] = job.result()
            if len(done) < len(models):
                show()
    good = [m for m in models if done[m][0]]
    best = min(good, key=lambda m: HEALTH[m]["sec"], default=None)
    rows = [[B("سریع‌ترینِ سالم اصلی شود", f"models:p:{mid(best)}")]] if best and len(models) > 1 else []
    show(rows + [HOME])


def run_test(ctx, models):
    threading.Thread(target=test, args=(ctx, models), daemon=True).start()


def picker(ctx, st, note=""):
    found, picked = st["found"], st.get("picked", [])
    rows = [[B(("✓ " if x in picked else "") + x[-40:], f"models:pick:{i}")] for i, x in enumerate(found)]
    if picked:
        rows.append([B(f"ذخیره ({len(picked)})", "models:save")])
    ctx.view(note + "مدل‌ها را انتخاب کنید، یا نام مدل را بنویسید.", rows + [[B("لغو", "models:show")]])


def save_models(ctx, st, models):
    s = settings()
    i = st.get("add")
    if i:
        if i not in s["providers"]:
            return services(ctx, "سرویس پیدا نشد.\n")
        s["providers"][i]["models"] = list(dict.fromkeys(s["providers"][i]["models"] + models))[:20]
    else:
        i = next((str(n) for n in range(1, 10) if str(n) not in s["providers"] and not config.env(f"AI_{n}_BASE_URL")), None)
        if not i:
            return ctx.view("سقف سرویس‌ها پر است.", [HOME])
        s["providers"][i] = {"url": st["url"], "key": st["key"], "models": models[:20]}
    put(s)
    ctx.state(None)
    ctx.view("ذخیره شد؛ در حال تست…")
    run_test(ctx, [f"{i}@{m}" for m in models[:20]])


def fetch_models(url, key):
    """(فهرست مدل‌ها, کلید رد شد؟)"""
    try:
        r = requests.get(url + "/models", timeout=20, headers={"Authorization": "Bearer " + key})
        if r.status_code in (401, 403):
            return [], True
        r.raise_for_status()
        return [str(x["id"]).removeprefix("models/") for x in r.json()["data"]][:40], False
    except Exception:
        return [], False


def callback(ctx, args):
    if ctx.uid not in config.ADMIN_IDS:
        return
    act, arg = args[0], args[1] if len(args) > 1 else ""
    st = ctx.user.get("state") or {}
    if st.get("s") == "prov" and act not in ("pick", "save"):
        ctx.state(None)                      # هر دکمه‌ی دیگر یعنی انصراف از افزودن
    s = settings()
    if act == "show":
        return panel(ctx)
    if act == "gaps":
        import ai_builder
        return ctx.view(ai_builder.gaps_text(), [[B("خانه", "h")]])
    if act == "t":
        return run_test(ctx, [m for m in names() if m not in s["off"]]) if order() else panel(ctx)
    if act == "srv":
        return services(ctx)
    if act == "new":
        return ctx.view("کدام سرویس؟", [[B(k, f"models:s:{k}") for k in PRESETS], [B("سرویس دیگر", "models:s:other")], HOME])
    if act == "s":
        url = PRESETS.get(arg, "")
        ctx.state({"s": "prov", "url": url})
        return ctx.view("کلید API را بفرستید (پیام بلافاصله پاک می‌شود)." if url else
                        "آدرس پایه (Base URL) سازگار با OpenAI را بفرستید.", [[B("لغو", "models:show")]])
    if act in ("pick", "save"):
        if st.get("s") != "prov" or not st.get("found"):
            return panel(ctx, "این فهرست قدیمی است.\n")
        if act == "save":
            return save_models(ctx, st, st["picked"]) if st.get("picked") else picker(ctx, st)
        x = st["found"][int(arg)]
        picked = st.get("picked", [])
        st = {**st, "picked": [y for y in picked if y != x] if x in picked else picked + [x]}
        ctx.state(st)
        return picker(ctx, st)
    if act in ("sv", "m", "key", "del", "delok"):
        p = s["providers"].get(arg)
        if not p:
            return services(ctx, "سرویس پیدا نشد.\n")
        if act == "sv":
            return ctx.view(f"<b>{esc(host(p['url']))}</b>\n" + "\n".join(f"<code>{esc(x)}</code>" for x in p["models"]),
                            [[B("افزودن مدل", f"models:m:{arg}"), B("تغییر کلید", f"models:key:{arg}")],
                             [B("حذف سرویس", f"models:del:{arg}")], [B("بازگشت", "models:srv")]])
        if act == "del":
            return ctx.view(f"سرویس {esc(host(p['url']))} با همه‌ی مدل‌هایش حذف شود؟",
                            [[B("بله، حذف شود", f"models:delok:{arg}"), B("نه", f"models:sv:{arg}")]])
        if act == "key":
            ctx.state({"s": "prov", "rekey": arg, "url": p["url"]})
            return ctx.view("کلید تازه را بفرستید (پیام بلافاصله پاک می‌شود).", [[B("لغو", "models:show")]])
        if act == "m":
            found, _ = fetch_models(p["url"], store.decrypt(p["key"]))
            st = {"s": "prov", "add": arg, "url": p["url"], "key": p["key"], "picked": [],
                  "found": [x for x in found if x not in p["models"]]}
            ctx.state(st)
            return picker(ctx, st)
        s["providers"].pop(arg)
        for k in ("added", "off"):
            s[k] = [x for x in s[k] if not x.startswith(arg + "@")]
        if s["primary"].startswith(arg + "@"):
            s["primary"] = ""
        put(s)
        return services(ctx, "حذف شد.\n")
    m = next((x for x in names() if mid(x) == arg), None)
    if not m:
        return panel(ctx, "این مدل دیگر وجود ندارد.\n")
    if act == "v":
        return detail(ctx, m)
    if act == "one":
        return run_test(ctx, [m])
    if act == "p":
        s["primary"] = m
        s["off"] = [x for x in s["off"] if x != m]
    elif act == "x":
        s["off"] = [x for x in s["off"] if x != m] if m in s["off"] else s["off"] + [m]
    elif act == "rm":
        s["added"] = [x for x in s["added"] if x != m]
        for i, p in s["providers"].items():
            p["models"] = [x for x in p["models"] if f"{i}@{x}" != m]
        s["off"] = [x for x in s["off"] if x != m]
        s["primary"] = "" if s["primary"] == m else s["primary"]
        put(s)
        return panel(ctx, "مدل حذف شد.\n")
    else:
        return panel(ctx)
    put(s)
    detail(ctx, m)


def wizard(ctx, st, msg):
    """آدرس ← کلید ← انتخاب مدل؛ فقط ادمین."""
    if ctx.uid not in config.ADMIN_IDS:
        return ctx.state(None)
    text = (msg.get("text") or "").strip()
    cancel = [[B("لغو", "models:show")]]
    if not st.get("url"):
        if not re.match(r"https://[^/\s]+", text):
            return ctx.say("آدرس باید با https:// شروع شود.", cancel)
        ctx.state({**st, "url": text.rstrip("/").removesuffix("/chat/completions")})
        return ctx.say("حالا کلید API را بفرستید (پیام بلافاصله پاک می‌شود).", cancel)
    if not st.get("key"):
        ctx.bot.call("deleteMessage", chat_id=ctx.chat, message_id=msg["message_id"])
        if len(text) < 8 or " " in text:
            return ctx.say("این کلید معتبر به نظر نمی‌رسد؛ دوباره بفرستید.", cancel)
        found, refused = fetch_models(st["url"], text)
        if refused:
            return ctx.say("سرویس این کلید را نپذیرفت؛ دوباره بفرستید.", cancel)
        if st.get("rekey"):
            s = settings()
            if st["rekey"] in s["providers"]:
                s["providers"][st["rekey"]]["key"] = store.encrypt(text)
                put(s)
            ctx.state(None)
            return services(ctx, "کلید عوض شد.\n")
        st = {**st, "key": store.encrypt(text), "found": found, "picked": []}
        ctx.state(st)
        return picker(ctx, st) if found else ctx.say("فهرست مدل‌ها دریافت نشد؛ نام مدل را بنویسید.", cancel)
    models = split_names(text)[:10]
    if not models:
        return ctx.say("نام مدل را بفرستید.", cancel)
    save_models(ctx, st, list(dict.fromkeys(st.get("picked", []) + models)))
