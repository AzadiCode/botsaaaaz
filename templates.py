"""قالب‌های آماده."""


def _n(nid, type_, cfg=None, next_=None, buttons=None):
    return {"id": nid, "type": type_, "cfg": cfg or {}, "next": next_ or {}, "buttons": buttons or []}


def _start(to):
    return _n("n1", "command", {"command": "start", "desc": "شروع"}, {"next": to})


def blank():
    return [_start("n2"), _n("n2", "message", {"text": "سلام {first_name} 👋"})]


def support():
    return [_start("n2"),
            _n("n2", "message", {"text": "سلام {first_name}! چطور کمک کنیم؟"},
               buttons=[[{"label": "📨 ثبت درخواست", "go": "n3"}], [{"label": "🗂 درخواست‌های من", "go": "n7"}]]),
            _n("n3", "ask", {"text": "درخواست خود را بنویسید:", "var": "request"}, {"next": "n4"}),
            _n("n4", "save", {"coll": "tickets", "fields": "متن={request}"}, {"next": "n5"}),
            _n("n5", "notify", {"text": "درخواست تازه از {first_name} ({user_id}):\n{request}"}, {"next": "n6", "error": "n6"}),
            _n("n6", "message", {"text": "ثبت شد ✅"}),
            _n("n7", "load", {"coll": "tickets", "var": "list", "scope": "mine"}, {"next": "n8", "empty": "n9"}),
            _n("n8", "message", {"text": "{list}"}),
            _n("n9", "message", {"text": "هنوز درخواستی ندارید."})]


def signup():
    return [_start("n2"),
            _n("n2", "message", {"text": "قوانین: محترمانه رفتار کنید."}, buttons=[[{"label": "✅ می‌پذیرم", "go": "n3"}]]),
            _n("n3", "ask", {"text": "شماره موبایل خود را بفرستید:", "var": "phone", "kind": "phone"}, {"next": "n4"}),
            _n("n4", "save", {"coll": "members", "fields": "نام={first_name}\nشماره={phone}"}, {"next": "n5"}),
            _n("n5", "message", {"text": "ثبت‌نام شدید 🎉"}, buttons=[[{"label": "ℹ️ درباره ما", "go": "n6"}]]),
            _n("n6", "message", {"text": "متن معرفی خود را اینجا بنویسید."})]


TEMPLATES = {"blank": ("📄 ربات خالی", blank), "support": ("🎧 پشتیبانی", support), "signup": ("📋 ثبت‌نام", signup)}


def build(key):
    return {n["id"]: n for n in TEMPLATES[key][1]()}
