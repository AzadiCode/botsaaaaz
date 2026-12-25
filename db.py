"""دسترسی به دیتابیس، ایندکس‌ها، رمزنگاری و ثبت خطا."""
import time, uuid, logging
from cryptography.fernet import Fernet
import config

try:
    from pymongo.errors import DuplicateKeyError
except ImportError:                                   # فقط محیط تست
    class DuplicateKeyError(Exception):
        pass

log = logging.getLogger("studio")
db = None
SCHEMA = 1


def init(database=None):
    global db
    if database is None and config.MONGO_URI:
        from pymongo import MongoClient
        client = MongoClient(config.MONGO_URI, serverSelectionTimeoutMS=8000)
        client.admin.command("ping")
        database = client[config.DB_NAME]
    elif database is None:
        import mongomock
        database = mongomock.MongoClient()[config.DB_NAME]
        log.warning("MONGO_URI تنظیم نشده: دیتابیس موقت است و با ری‌استارت همه‌چیز پاک می‌شود")
    db = database
    db.projects.create_index([("owner", 1), ("updated", -1)])
    db.bots.create_index([("pid", 1)], unique=True)
    db.bots.create_index([("hid", 1)], unique=True)
    db.versions.create_index([("pid", 1), ("no", -1)], unique=True)
    db.end_users.create_index([("pid", 1)])
    db.records.create_index([("pid", 1), ("coll", 1), ("uid", 1), ("t", -1)])
    db.queue.create_index([("status", 1), ("run_at", 1)])
    db.queue.create_index("expire", expireAfterSeconds=0)
    db.logs.create_index([("pid", 1), ("t", -1)])
    db.logs.create_index("expire", expireAfterSeconds=0)
    # مهاجرت نسخه‌ای: تغییرات آینده‌ی ساختار این‌جا اضافه می‌شوند
    db.meta.update_one({"_id": "schema"}, {"$set": {"v": SCHEMA}}, upsert=True)


def new_id():
    return uuid.uuid4().hex[:10]


def encrypt(s):
    return Fernet(config.fernet_key()).encrypt(s.encode()).decode()


def decrypt(s):
    return Fernet(config.fernet_key()).decrypt(s.encode()).decode()


def log_event(pid, level, msg):
    import datetime
    try:
        db.logs.insert_one({"_id": uuid.uuid4().hex, "pid": pid, "level": level, "msg": str(msg)[:300],
                            "t": time.time(),
                            "expire": datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(days=14)})
    except Exception:
        log.warning("log write failed")
