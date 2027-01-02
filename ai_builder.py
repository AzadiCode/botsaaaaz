"""مغز هوشمند: درخواست فارسی ← تغییر در نمودار موتور. فقط از قابلیت‌های registry استفاده می‌کند."""
import agent_plan
import json, re, copy, time, logging
import config, registry, validate, ai_pool

log = logging.getLogger("studio")

RULES = """تو معمار ربات تلگرام هستی و فقط با بخش‌های CATALOG می‌سازی. فقط یک JSON برگردان:
{"reply":"توضیح کوتاه و ساده","question":"","plan":"","name":"نام ربات","upsert":{"n1":{"type":"command","cfg":{"command":"start"},"next":{"next":"n2"},"buttons":[]}},"delete":[],"gaps":[{"key":"english_snake","need":"خواسته‌ی کاربر","missing":"قابلیتی که موتور ندارد"}],"next":["پیشنهاد ۱","پیشنهاد ۲"]}
- شناسه‌ها n1,n2,... ؛ در upsert هر بخش کامل نوشته شود و بخش‌های بدون تغییر نیایند.
- buttons فقط روی message: ردیف‌ها [[{"label":"..","go":"n3"}]] یا url؛ رنگ اختیاری: "style":"success" (سبز) یا "primary" (آبی) یا "danger" (قرمز).
- متغیر در متن {name} ، سراسری {g.name} ، شناسه ادمین و مقدارهای نامعلوم را از خود کاربر بپرس.
- هر بخشِ غیر شروع‌کننده باید ورودی داشته باشد (next یا دکمه‌ای که go آن به آن برسد). منو یعنی: دکمه‌ها روی پیام اصلی‌اند و هر دکمه go به بخش خودش دارد؛ دکمه‌ی بازگشتِ آن بخش go به پیام اصلی.
- پیش از ادعای «وصل شد»، مسیر هر دکمه را در CURRENT و upsert دنبال کن. اگر کاربر از خرابی گفت، PROBLEMS را رفع کن و بخش اصلاح‌شده را واقعاً در upsert بفرست.
- اگر ابهام اساسی است فقط question را پر کن و چیزی نساز.
- اگر موتور کاری را نمی‌تواند، وانمود نکن: در reply بگو و در gaps ثبت کن. برای نیاز مشابه، همان key موجود در KNOWN_GAPS را بده.
- تو نمی‌توانی عکس یا فایل بسازی یا آپلود کنی؛ برای درخواست رسانه قدم media را بده تا بلوک خالی ساخته و وصل شود.
- درخواستِ آخر را دقیقاً و فقط همان انجام بده؛ عذرخواهی و مقدمه ننویس. reply حداکثر دو جمله.
- OUTLINE فقط خلاصه‌ی بقیه‌ی بخش‌هاست. steps روی آن‌ها هم کار می‌کند؛ اگر برای upsert یا فهمیدن درخواست متن کاملشان لازم است فقط {"need":["n7"]} بده.
- MEMORY درخواست‌های قبلیِ انجام‌شده روی همین ربات است.
- برای عیب‌یابی، PROBLEMS و LOGS را بررسی و علت را ساده بگو.
روش کار تو مثل یک ایجنت حرفه‌ای است:
- ربات تازه یا تغییر بزرگ، وقتی APPROVED=false: چیزی نساز؛ فقط "plan" بده (متن ساده و شماره‌دار: هدف، منوها و مسیرها، داده‌ها، بخش مدیر، آنچه ممکن نیست).
- وقتی plan می‌دهی: رشته‌ی "plan" را همیشه پر کن (چند خط شماره‌دار)، "upsert" را خالی بگذار و در "question" نپرس «تایید می‌کنی؟» مگر اینکه plan نوشته شده باشد. reply کوتاه: «این طرح را تایید کن.»
- تغییر کوچک و رفع خطا را مستقیم انجام بده. وقتی APPROVED=true کامل بساز.
- کیفیت: متن‌های گرم و روشن فارسی با ایموجی کم، دکمه‌ی بازگشت، تأیید پیش از ثبت، پیام خالی/خطا، هیچ مسیر نیمه‌کاره.
- reply: چه ساختی یا عوض کردی، در چند خط. "next": حداکثر ۳ پیشنهاد کوتاه برای قدم بعد که با CATALOG ممکن است.
- «یک پیام» یا «هم‌زمان» (متن+رسانه+دکمه): دو بلوک جدا که هر دو از همان یک خروجی وصل‌اند، مثلاً n1.next = {"next":["n2","n3"]}؛ n2 بلوک رسانه (media و text خالی، بدون buttons)، n3 منو (text و buttons). هرگز رسانه را با next به منو زنجیر نکن (دو پیام جدا می‌شود). دکمه‌ی بازگشت go به منو (n3)؛ رسانه خودکار همراهش می‌آید.
- بلوک رسانه‌ی موجود را نگه دار و دوباره استفاده کن.
- تغییرها همان لحظه اعمال می‌شوند؛ وقتی upsert می‌دهی هرگز تأیید نخواه.
- همیشه با موتور و ویرایشگر هماهنگ باش (ساده و سریع): فقط از CATALOG استفاده کن؛ هر قابلیت تازه‌ی موتور خودکار در CATALOG می‌آید، پس خود را با آن وفق بده. شناسه‌ها n1..n9999، انواع همان registry.NODES.""" + agent_plan.GUIDE + registry.guide() + """"""
def catalog():
    # از registry ساخته می‌شود؛ هر قابلیت تازه‌ی موتور خودکار به هوش مصنوعی می‌رسد
    return {t: {"what": s["what"], "cfg": {f[0]: f"{f[1]} [{f[2]}]" + ("*" if f[4] else "") for f in s["fields"]},
                "ports": list(s["ports"])} for t, s in registry.NODES.items()}


def split_media(nodes):
    """پیامِ «رسانه+دکمه» به دو بلوک هم‌زمان از همان خروجی تبدیل می‌شود؛ موتور آن‌ها را یک پیام می‌فرستد."""
    new = copy.deepcopy(nodes)
    last = max([int(i[1:]) for i in new] or [0])
    for nid, n in list(new.items()):
        if n["type"] != "message" or not n.get("cfg", {}).get("media") or not n.get("buttons"):
            continue
        last += 1
        menu = f"n{last}"
        cfg = dict(n["cfg"])
        media = cfg.pop("media")
        cfg["text"] = cfg.get("text") or "👇"
        new[menu] = {"id": menu, "type": "message", "cfg": cfg, "next": dict(n.get("next", {})), "buttons": n["buttons"]}
        new[nid] = {"id": nid, "type": "message", "cfg": {"text": "", "media": media}, "next": {}, "buttons": []}
        for other in new.values():
            for port, v in other.get("next", {}).items():
                targets = v if isinstance(v, list) else [v]
                if nid in targets:                     # همان خروجی، هر دو بلوک
                    other["next"][port] = [y for x in targets for y in ([x, menu] if x == nid else [x])]
            for row in other.get("buttons", []):
                for b in row:
                    if b.get("go") == nid:
                        b["go"] = menu                 # موتور رسانه‌ی همراه را هم می‌فرستد
    return new


def problems(nodes):
    """ایرادهایی که خروجی ایجنت با آن‌ها پذیرفته نمی‌شود: خطاها، بلوک بی‌ورودی و متغیر بی‌مقدار."""
    return [(n, m) for level, n, m in validate.check(nodes)
            if level == "error" or "هیچ مسیری" in m or "مقداردهی نمی‌شود" in m]


def report(nodes):
    """گزارش واقعی از روی خود گراف؛ به ادعای مدل تکیه نمی‌شود."""
    bad = problems(nodes)
    if not bad:
        return f"🔎 بررسی خودکار اتصال‌ها: هر {len(nodes)} بخش از شروع قابل دسترسی است."
    return "⚠️ بررسی خودکار هنوز ایراد می‌بیند:\n" + "\n".join(
        (f"بخش {n[1:]}: " if n else "") + m for n, m in bad[:5])


def apply(nodes, out):
    """تغییرات را روی کپی اعمال و سخت‌گیرانه بررسی می‌کند: (nodes, errors)."""
    new, errors = copy.deepcopy(nodes), []
    errors += agent_plan.compile(nodes, out)
    for nid in out.get("delete") or []:
        new.pop(nid, None)
    for nid, n in (out.get("upsert") or {}).items():
        n, wrong = registry.normalize(n)
        errors += [f"{nid}: {m}" for m in wrong]
        spec = registry.NODES.get(n.get("type")) if isinstance(n, dict) else None
        if not re.fullmatch(r"n\d{1,4}", nid) or not spec:
            errors.append(f"{nid}: شناسه یا نوع نامعتبر")
            continue
        cfg, nxt, rows = dict(n.get("cfg") or {}), n.get("next") or {}, n.get("buttons") or []
        media = cfg.get("media")
        if media and not (isinstance(media, dict) and media.get("kind") and (media.get("url") or media.get("file_id") or media.get("pick"))):
            cfg.pop("media")                   # رسانه‌ی خیالیِ بدون فایل
            out["no_file"] = True              # تا به کاربر دروغ «اضافه شد» نگوییم
        bad = set(cfg) - {f[0] for f in spec["fields"]} - {"kb"} | set(nxt) - set(spec["ports"])
        if bad:
            errors.append(f"{nid}: کلید ناشناخته {sorted(bad)}")
        if any(not isinstance(b, dict) or not b.get("label") for row in rows for b in row):
            errors.append(f"{nid}: دکمه‌ی نامعتبر")
            continue
        new[nid] = {"id": nid, "type": n["type"], "cfg": cfg, "next": nxt, "buttons": rows}
        if nodes.get(nid, {}).get("grp"):
            new[nid]["grp"] = nodes[nid]["grp"]
    if out.get("upsert"):
        new = split_media(new)
    if len(new) > config.MAX_NODES:
        errors.append("تعداد بخش‌ها بیش از سقف است")
    if not errors:
        try:
            # ایرادهایی که از قبل در ربات بوده، مانع یک تغییر دیگر نمی‌شوند
            before = set(problems(nodes)) if nodes else set()
            errors = [f"{n}: {m}" for n, m in problems(new) if (n, m) not in before]
        except Exception as e:
            errors = ["ساختار نامعتبر: " + type(e).__name__]
    return new, errors


def generate(nodes, messages, on_part=None, status=None, tries=3):
    """ساخت و اصلاح با یک سقف زمانی مشترک؛ دورهای اصلاح فقط بخش‌های خراب را می‌خواهند."""
    deadline = time.time() + ai_pool.budget()
    out = ai_pool.ask(messages, on_part, 180, deadline=deadline)
    new, errors = apply(nodes, out)
    for attempt in range(2, tries + 1):
        if not errors or not (out.get("upsert") or out.get("delete")):
            break
        if status:
            status(f"🔧 در حال اصلاح {len(errors)} خطا (دور {attempt} از {tries})…")
        follow = messages + [
            {"role": "assistant", "content": json.dumps(out, ensure_ascii=False)},
            {"role": "user", "content": "این خطاها را اصلاح کن. فقط JSON با بخش‌های خراب یا تازه در upsert (هر بخش کامل) "
                                        "و در صورت نیاز delete بده؛ بخش‌های سالم را تکرار نکن: " + json.dumps(errors, ensure_ascii=False)}]
        try:
            fix = ai_pool.ask(follow, None, 90, deadline=deadline)
            upsert = {**(out.get("upsert") or {}), **(fix.get("upsert") or {})}
            drop = set(out.get("delete") or []) - set(fix.get("upsert") or {}) | set(fix.get("delete") or [])
            upsert = {k: v for k, v in upsert.items() if k not in set(fix.get("delete") or [])}
            out = {**out, "upsert": upsert, "delete": sorted(drop)}
            new, errors = apply(nodes, out)
        except Exception as e:
            log.warning("ai repair: %s", type(e).__name__)
            break
    return out, new, errors
