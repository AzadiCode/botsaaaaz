"""تنظیمات محیطی و محدودیت‌ها."""
import os, hashlib, base64


def env(name, default=""):
    return os.environ.get(name, "").strip() or default


BOT_TOKEN = env("BOT_TOKEN")
SECRET_KEY = env("SECRET_KEY")
MONGO_URI = env("MONGO_URI")
DB_NAME = env("DB_NAME", "native_studio")
BASE_URL = (env("BASE_URL") or env("RENDER_EXTERNAL_URL")).rstrip("/")
ADMIN_IDS = {int(x) for x in env("ADMIN_IDS").replace(",", " ").split() if x.isdigit()}
WORKERS = int(env("WORKERS", "4"))

MAX_PROJECTS = int(env("MAX_PROJECTS", "10"))
MAX_NODES = 100
MAX_STEPS = 40           # سقف گام در هر اجرا (ضد حلقه)
MAX_RECORDS = 5000       # سقف رکورد داده برای هر ربات
MAX_VERSIONS = 20
RATE_PER_MIN = 40        # پیام هر کاربر در دقیقه


def require():
    """در اجرای واقعی، تنظیمات ضروری باید باشند."""
    missing = [n for n, v in (("BOT_TOKEN", BOT_TOKEN), ("SECRET_KEY", SECRET_KEY),
                              ("MONGO_URI", MONGO_URI), ("BASE_URL", BASE_URL)) if not v]
    if missing:
        raise RuntimeError("متغیرهای محیطی تنظیم نشده‌اند: " + ", ".join(missing))
    if len(SECRET_KEY) < 24:
        raise RuntimeError("SECRET_KEY باید دست‌کم ۲۴ نویسه باشد")


def studio_secret():
    return hashlib.sha256(("studio" + SECRET_KEY + BOT_TOKEN).encode()).hexdigest()[:40]


def fernet_key():
    return base64.urlsafe_b64encode(hashlib.sha256(SECRET_KEY.encode()).digest())
