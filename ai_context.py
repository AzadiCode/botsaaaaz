"""چه مقدار از ربات برای مدل فرستاده شود: بخش‌های مرتبط کامل، بقیه یک خط."""
import re
import registry

BROAD = re.compile(r"همه|کل |تمام|خراب|کار ن|نمی.?کن|مشکل|باگ|خطا|بررسی|بازسازی|از اول|طراحی")
STOP = {"برای", "اضافه", "عوض", "تغییر", "بده", "کنم", "کنید", "بشه", "باشه", "این", "اون", "یک", "بخش", "دکمه", "پیام", "متن", "ربات", "لطفا", "رو", "را", "که", "کن", "به", "از", "در", "با"}


def _norm(s):
    return str(s).replace("ي", "ی").replace("ك", "ک").translate(str.maketrans("۰۱۲۳۴۵۶۷۸۹", "0123456789")).lower()


def _text(n):
    c = n.get("cfg", {})
    return _norm(" ".join([str(v) for v in c.values() if isinstance(v, str)] +
                          [b.get("label", "") for r in n.get("buttons") or [] for b in r]))


def pick(nodes, request):
    """شناسه‌هایی که کامل فرستاده شوند؛ None یعنی همه (ربات کوچک یا درخواست کلی/نامشخص)."""
    q = _norm(request)
    if len(nodes) <= 8 or BROAD.search(q):
        return None
    words = {w for w in re.findall(r"\w{2,}", q) if w not in STOP}
    named = {"n" + x for x in re.findall(r"(?:بخش |بلوک |\bn)(\d+)", q)}
    score = {i: sum(w in _text(n) for w in words) + 5 * (i in named) for i, n in nodes.items()}
    best = max(score.values())
    if not best:
        return None
    hits = set(sorted((i for i in score if score[i] >= max(1, best - 1)), key=lambda i: -score[i])[:6])
    near = {t for i in hits for _, t in registry.edges(nodes[i])}
    near |= {i for i, n in nodes.items() if any(t in hits for _, t in registry.edges(n))}
    full = (hits | near | {i for i, n in nodes.items() if n["type"] == "command"}) & set(nodes)
    return None if len(full) > len(nodes) * 0.7 else full


def outline(nodes, skip):
    lines = []
    for i, n in nodes.items():
        if i not in skip:
            head = re.sub(r"<[^>]+>|\s+", " ", _text(n))[:28].strip()
            lines.append(f"{i} {n['type']} «{head}» -> " + ",".join(t for _, t in registry.edges(n)))
    return "\n".join(lines)
