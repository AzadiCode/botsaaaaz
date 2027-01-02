"""فهرست انواع بخش (Node) و توضیح و تنظیمات هر کدام. موتور، ویرایشگر و اعتبارسنج از همین می‌خوانند.

field = (key, برچسب, نوع, فقط‌حرفه‌ای, اجباری)
"""
NODES = {
    "command": dict(title="▶️ شروع با دستور", what="وقتی کاربر دستور را بفرستد، مسیر آغاز می‌شود.",
                    input="دستور کاربر", output="رفتن به بخش بعد", ports={"next": "بعدی"},
                    fields=[("command", "دستور", "command", False, True), ("desc", "توضیح در منوی دستورها", "line", False, False)]),
    "text": dict(title="🔤 شروع با متن", what="وقتی کاربر دقیقاً این متن را بفرستد اجرا می‌شود. «*» یعنی هر متن دیگر.",
                 input="متن کاربر", output="رفتن به بخش بعد", ports={"next": "بعدی"},
                 fields=[("match", "متن", "line", False, True)]),
    "message": dict(title="💬 پیام", what="یک پیام (متن یا رسانه) با دکمه‌ها می‌فرستد. edit=yes: با کلیک دکمه، همان پیام ویرایش می‌شود (فقط متن و دکمه‌ی شیشه‌ای).",
                    input="متغیرها برای جایگذاری در متن", output="پیام؛ با دکمه منتظر انتخاب می‌ماند",
                    ports={"next": "بعدی (فوری)", "error": "هنگام خطا"},
                    fields=[("text", "متن", "html", False, False), ("media", "عکس/ویدئو/فایل/صدا", "media", False, False),
                            ("kb", "نوع کیبورد", "choice:inline=زیر پیام,reply=پایین صفحه", True, False),
                            ("edit", "هنگام کلیک دکمه", "choice:no=پیام تازه,yes=ویرایش همان پیام", False, False)]),
    "ask": dict(title="📝 دریافت ورودی", what="سؤال می‌پرسد و پاسخ کاربر را در متغیر ذخیره می‌کند.",
                input="پاسخ کاربر", output="متغیر", ports={"next": "بعدی"},
                fields=[("text", "متن سؤال", "html", False, True), ("var", "نام متغیر", "var", False, True),
                        ("kind", "نوع پاسخ", "choice:text=متن,number=عدد,phone=شماره موبایل,email=ایمیل,photo=عکس", False, False),
                        ("retry", "پیام پاسخ نادرست", "line", True, False)]),
    "condition": dict(title="🔀 شرط", what="شرط‌ها را بررسی و مسیر «بله» یا «خیر» را انتخاب می‌کند.",
                      input="متغیرها", output="بله / خیر", ports={"yes": "بله", "no": "خیر", "error": "هنگام خطا"},
                      fields=[("rules", "شرط‌ها (هر خط یکی، مثل: age >= 18)", "rules", False, True),
                              ("mode", "ترکیب", "choice:all=همه برقرار,any=یکی کافی", True, False)]),
    "set": dict(title="🧮 متغیر", what="مقدار یک متغیر را تغییر می‌دهد. متغیر سراسری با g. شروع می‌شود.",
                input="مقدار یا متغیر", output="متغیر جدید", ports={"next": "بعدی", "error": "هنگام خطا"},
                fields=[("var", "نام متغیر", "var", False, True),
                        ("op", "عملیات", "choice:set=قراردادن,add=جمع,sub=تفریق,mul=ضرب,div=تقسیم,mod=باقیمانده,random=تصادفی,append=چسباندن متن", False, False),
                        ("value", "مقدار", "line", False, True)]),
    "save": dict(title="💾 ذخیره‌ی داده", what="یک رکورد در یک مجموعه‌ی داده می‌سازد.",
                 input="متغیرها", output="رکورد", ports={"next": "بعدی", "error": "هنگام خطا"},
                 fields=[("coll", "نام مجموعه", "var", False, True),
                         ("fields", "فیلدها (هر خط: نام=مقدار)", "pairs", False, True)]),
    "load": dict(title="📂 خواندن داده", what="رکوردها را می‌خواند و متن فهرست را در متغیر می‌گذارد.",
                 input="نام مجموعه", output="متغیر متنی", ports={"next": "پیدا شد", "empty": "خالی بود", "error": "هنگام خطا"},
                 fields=[("coll", "نام مجموعه", "var", False, True), ("var", "متغیر خروجی", "var", False, True),
                         ("scope", "کدام رکوردها", "choice:mine=فقط همین کاربر,all=همه‌ی کاربران", False, False)]),
    "erase": dict(title="🗑 حذف داده", what="رکوردهای همین کاربر را از مجموعه پاک می‌کند.",
                  input="نام مجموعه", output="—", ports={"next": "بعدی", "error": "هنگام خطا"},
                  fields=[("coll", "نام مجموعه", "var", False, True)]),
    "api": dict(title="🌐 درخواست API", what="به یک آدرس https درخواست می‌فرستد و پاسخ را در متغیر می‌گذارد.",
                input="آدرس و بدنه", output="متغیر پاسخ", ports={"next": "موفق", "error": "ناموفق"},
                fields=[("url", "آدرس https", "line", False, True), ("method", "روش", "choice:GET=GET,POST=POST", False, False),
                        ("body", "بدنه‌ی JSON", "line", True, False), ("headers", "سرآیندها (هر خط: نام=مقدار)", "pairs", True, False),
                        ("path", "مسیر در JSON (مثل data.price)", "line", True, False), ("var", "متغیر پاسخ", "var", False, True)]),
    "delay": dict(title="⏳ مکث", what="اجرای ادامه‌ی مسیر را عقب می‌اندازد.",
                  input="ثانیه", output="ادامه پس از مکث", ports={"next": "بعدی"},
                  fields=[("seconds", "مدت (ثانیه، ۱ تا ۸۶۴۰۰)", "int", False, True)]),
    "notify": dict(title="🔔 خبر به مدیر", what="یک پیام به سازنده‌ی ربات می‌فرستد (سازنده باید ربات را استارت کرده باشد).",
                   input="متغیرها", output="پیام به مدیر", ports={"next": "بعدی", "error": "هنگام خطا"},
                   fields=[("text", "متن", "html", False, True)]),
    "pay": dict(title="⭐ پرداخت Stars", what="فاکتور Telegram Stars می‌فرستد (فقط کالا و خدمات دیجیتال)؛ بعد از پرداخت موفق ادامه می‌دهد و کد تراکنش در {trx} است.",
                input="عنوان و مبلغ", output="فاکتور", ports={"next": "پرداخت شد", "error": "هنگام خطا"},
                fields=[("title", "عنوان کالا", "html", False, True),
                        ("amount", "مبلغ به Stars (عدد یا {متغیر})", "html", False, True)]),
    "sub": dict(title="🧩 زیرمسیر", what="یک مسیر دیگر را اجرا می‌کند و بعد برمی‌گردد. (اگر زیرمسیر منتظر کاربر بماند، بازگشت بعد از پاسخ است.)",
                input="—", output="ادامه پس از پایان زیرمسیر", ports={"call": "زیرمسیر", "next": "بعد از آن"}, fields=[]),
    "branch": dict(title="🔀 انشعاب (چند خروجی)", what="مقدار یک متغیر را با چند حالت مقایسه می‌کند. هر حالت خروجی خودش را دارد و اگر هیچ‌کدام نخورد به خروجی «بقیه» می‌رود.",
                   input="مقدار متغیر", output="یکی از خروجی‌های حالت‌دار یا «بقیه»",
                   ports={**{f"c{i}": f"حالت {i + 1}" for i in range(8)}, "next": "بقیه"},
                   fields=[("var", "نام متغیر", "var", False, True), ("cases", "حالت‌ها (هر خط یکی)", "lines", False, True)]),
    "join": dict(title="🔒 عضویت اجباری", what="بررسی می‌کند کاربر در کانال یا گروه عضو باشد. اگر نباشد، پیام عضویت با دکمه‌ی «عضو شدم» می‌فرستد و بعد از عضویت ادامه می‌دهد.",
                 input="@کانال یا شناسه‌ی عددی", output="بعد از عضویت", ports={"next": "بعدی"},
                 fields=[("target", "کانال یا گروه (@ یا شناسه)", "line", False, True),
                         ("text", "پیام هنگام عدم عضویت (اختیاری)", "html", True, False)]),
}
TRIGGERS = ("command", "text")


def title(node):
    return NODES[node["type"]]["title"]


def summary(node):
    c = node.get("cfg", {})
    for k in ("command", "match", "text", "var", "coll", "url", "seconds", "rules", "target"):
        v = c.get(k)
        if v not in (None, ""):
            import re
            s = re.sub(r"<[^>]+>", "", str(v)).replace("\n", " ")
            return s[:24] + ("…" if len(s) > 24 else "")
    return "تنظیم‌نشده"


def edges(node):
    """(برچسب, مقصد) همه‌ی اتصال‌ها، شامل دکمه‌ها."""
    ports = NODES[node["type"]]["ports"]
    out = [(ports[p], x) for p, t in node.get("next", {}).items() if p in ports
           for x in (t if isinstance(t, list) else [t]) if x]
    for row in node.get("buttons", []):
        out += [("🔘 " + b["label"], b["go"]) for b in row if b.get("go")]
    return out


# ───────── تنها مرجع قالب‌ها و الگوها: ایجنت، اصلاح خودکار و تست‌ها همه از این‌جا می‌خوانند ─────────
FORMATS = {
    "rules": "هر خط «متغیر عملگر مقدار»؛ عملگرها: = != > < >= <= contains empty filled",
    "pairs": "هر خط «نام=مقدار» در یک رشته",
    "تصادفی": "set با op=random و value مثل «1-100» یا «سنگ|کاغذ|قیچی». هرگز عدد مخفی یا انتخاب ربات را ثابت ننویس",
    "دکمه": "متن دکمه‌ی زده‌شده در {button} است (برای branch و بازی‌ها)",
    "مقایسه": "دو متغیر: «guess > {secret}»",
    "lines": "هر خط یک حالت در یک رشته؛ خروجی‌ها به ترتیب c0..c7 و بقیه next",
    "var": "نام متغیر بدون آکولاد و فاصله",
    "html": "متن؛ متغیر به شکل {name}",
    "line": "متن یک‌خطی",
    "int": "عدد صحیح",
    "command": "نام دستور لاتین بدون /",
    "media": '{"kind":"photo","url":"https://..."} فقط با لینک واقعی کاربر',
}


def _n(t, cfg, next=None, buttons=None):
    return {"type": t, "cfg": cfg, "next": next or {}, "buttons": buttons or []}


PATTERNS = {
    "بازی حدس عدد": {
        "n1": _n("command", {"command": "start"}, {"next": "n2"}),
        "n2": _n("set", {"var": "secret", "op": "random", "value": "1-100"}, {"next": "n3"}),
        "n3": _n("ask", {"text": "عدد بین ۱ تا ۱۰۰ را حدس بزن", "var": "guess", "kind": "number"}, {"next": "n4"}),
        "n4": _n("condition", {"rules": "guess = {secret}"}, {"yes": "n5", "no": "n6"}),
        "n5": _n("message", {"text": "درست بود 🎉"}, buttons=[[{"label": "دوباره", "go": "n2"}]]),
        "n6": _n("condition", {"rules": "guess > {secret}"}, {"yes": "n7", "no": "n8"}),
        "n7": _n("message", {"text": "کوچک‌تر است ⬇️"}, {"next": "n3"}),
        "n8": _n("message", {"text": "بزرگ‌تر است ⬆️"}, {"next": "n3"})},
    "منو با بازگشت": {
        "n1": _n("command", {"command": "start"}, {"next": "n2"}),
        "n2": _n("message", {"text": "سلام {first_name}! یک گزینه را انتخاب کنید."},
                 buttons=[[{"label": "ℹ️ درباره ما", "go": "n3"}]]),
        "n3": _n("message", {"text": "متن درباره ما"}, buttons=[[{"label": "⬅️ بازگشت", "go": "n2"}]])},
    "فرم با ثبت و خبر به مدیر": {
        "n1": _n("command", {"command": "start"}, {"next": "n2"}),
        "n2": _n("ask", {"text": "نام شما؟", "var": "name"}, {"next": "n3"}),
        "n3": _n("ask", {"text": "شماره موبایل؟", "var": "phone", "kind": "phone"}, {"next": "n4"}),
        "n4": _n("save", {"coll": "orders", "fields": "name={name}\nphone={phone}"}, {"next": "n5"}),
        "n5": _n("notify", {"text": "درخواست تازه: {name} - {phone}"}, {"next": "n6"}),
        "n6": _n("message", {"text": "ثبت شد ✅"})},
}


def guide():
    """بخش قالب‌ها و الگوهای دستور ایجنت."""
    import json
    lines = [f"- {k}: {v}" for k, v in FORMATS.items()]
    lines += [f"الگوی درست «{name}»: " + json.dumps(p, ensure_ascii=False) for name, p in PATTERNS.items()]
    return "\nقالب مقدارها:\n" + "\n".join(lines)


def normalize(node):
    """اشتباه‌های رایج مدل را بدون دور اصلاح درست می‌کند؛ خروجی: (بخش، ایرادهای قالب)."""
    import re
    spec = NODES.get(node.get("type")) if isinstance(node, dict) else None
    if not spec:
        return node, []
    name_re = re.compile(r"(?:g\.)?[^\W\d]\w{0,30}")
    cfg, errors = dict(node.get("cfg") or {}), []
    for key, label, kind, _, _ in spec["fields"]:
        v = cfg.get(key)
        if v is None or v == "":
            continue
        if kind == "pairs" and isinstance(v, dict):
            v = "\n".join(f"{a}={b}" for a, b in v.items())
        if kind in ("pairs", "lines", "rules") and isinstance(v, list):
            v = "\n".join(str(x) for x in v)
        if kind == "rules":
            v = str(v).replace("==", "=")
        elif kind == "var":
            v = str(v).strip().strip("{}").strip().replace(" ", "_")
            if not name_re.fullmatch(v):
                errors.append(f"«{label}» نام معتبر نیست: {v[:30]}")
        elif kind == "command":
            v = str(v).strip().lstrip("/").lower()
            if not re.fullmatch(r"[a-z0-9_]{1,32}", v):
                errors.append(f"«{label}» باید لاتین باشد: {v[:30]}")
        elif kind.startswith("choice:"):
            options = dict(x.split("=", 1) for x in kind[7:].split(","))
            v = {label_: k for k, label_ in options.items()}.get(v, v)
            if v not in options:
                errors.append(f"«{label}» باید یکی از {', '.join(options)} باشد")
        elif kind == "pairs" and any("=" not in x for x in str(v).splitlines() if x.strip()):
            errors.append(f"«{label}»: هر خط باید نام=مقدار باشد")
        cfg[key] = v
    rows = []
    for row in node.get("buttons") or []:
        row = [row] if isinstance(row, dict) else row
        if isinstance(row, list):
            fixed = []
            for b in row:
                if isinstance(b, dict):
                    b = dict(b)
                    for alias in ("goto", "to", "next", "target"):
                        if alias in b and not b.get("go"):
                            b["go"] = b.pop(alias)
                fixed.append(b)
            rows.append(fixed)
    return {**node, "cfg": cfg, "buttons": rows}, errors
