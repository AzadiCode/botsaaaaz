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
    "message": dict(title="💬 پیام", what="یک پیام (متن یا رسانه) با دکمه‌ها می‌فرستد.",
                    input="متغیرها برای جایگذاری در متن", output="پیام؛ با دکمه منتظر انتخاب می‌ماند",
                    ports={"next": "بعدی (فوری)", "error": "هنگام خطا"},
                    fields=[("text", "متن", "html", False, False), ("media", "عکس/ویدئو/فایل/صدا", "media", False, False),
                            ("kb", "نوع کیبورد", "choice:inline=زیر پیام,reply=پایین صفحه", True, False)]),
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
                        ("op", "عملیات", "choice:set=قراردادن,add=جمع,sub=تفریق,mul=ضرب,append=چسباندن متن", False, False),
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
