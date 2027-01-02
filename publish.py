"""اتصال توکن، انتشار، نسخه‌ها و بازگشت."""
import re, json, time, secrets
import config, validate, runtime
import db as store
from db import DuplicateKeyError

TOKEN = re.compile(r"^\d{6,12}:[A-Za-z0-9_-]{30,60}$")


def connect(project, token):
    token = token.strip()
    if not TOKEN.match(token):
        return False, "قالب توکن درست نیست."
    if token.split(":")[0] == config.BOT_TOKEN.split(":")[0]:
        return False, "توکن خود استودیو را نمی‌شود وصل کرد."
    me = runtime.make_bot(token).call("getMe")
    if not me.get("ok"):
        return False, "تلگرام این توکن را نپذیرفت."
    bot_id, uname = me["result"]["id"], me["result"].get("username", "")
    old = store.db.bots.find_one({"pid": project["_id"]})
    if old and old["bot_id"] != bot_id:
        disconnect(project)
        old = None
    try:
        if old:
            store.db.bots.update_one({"pid": project["_id"]}, {"$set": {"token": store.encrypt(token), "username": uname}})
        else:
            # _id = شناسه‌ی ربات؛ هر ربات فقط به یک پروژه وصل می‌شود
            store.db.bots.insert_one({"_id": bot_id, "bot_id": bot_id, "pid": project["_id"], "owner": project["owner"],
                                      "username": uname, "token": store.encrypt(token), "live": 0,
                                      "hid": secrets.token_urlsafe(18), "secret": secrets.token_urlsafe(32)})
    except DuplicateKeyError:
        return False, "این ربات به پروژه‌ی دیگری وصل است."
    return True, f"ربات @{uname} وصل شد."


def set_webhook(rec, project, nodes):
    bot = runtime.bot_for(rec)
    r = bot.call("setWebhook", url=f"{config.BASE_URL}/bot/{rec['hid']}", secret_token=rec["secret"],
                 allowed_updates=["message", "callback_query", "pre_checkout_query"], max_connections=20)
    if not r.get("ok"):
        return False, str(r.get("description"))
    cmds = [{"command": n["cfg"]["command"], "description": (n["cfg"].get("desc") or n["cfg"]["command"])[:256]}
            for n in nodes.values() if n["type"] == "command"][:100]
    bot.call("setMyCommands", commands=cmds)
    if project.get("about"):
        bot.call("setMyDescription", description=project["about"][:512])
    return True, ""


def publish(project):
    pid, nodes = project["_id"], project["nodes"]
    problems = [p for p in validate.check(nodes) if p[0] == "error"]
    if problems:
        return False, f"{len(problems)} خطا در اعتبارسنجی هست."
    rec = store.db.bots.find_one({"pid": pid})
    if not rec:
        return False, "اول توکن ربات را وصل کنید."
    last = list(store.db.versions.find({"pid": pid}).sort("no", -1).limit(1))
    no = last[0]["no"] + 1 if last else 1
    try:
        store.db.versions.insert_one({"_id": f"{pid}:{no}", "pid": pid, "no": no, "t": time.time(),
                                      "nodes": json.dumps(nodes, ensure_ascii=False)})
    except DuplicateKeyError:
        return False, "انتشار هم‌زمان؛ دوباره بزنید."
    ok, why = set_webhook(rec, project, nodes)
    if not ok:
        store.db.versions.delete_one({"_id": f"{pid}:{no}"})
        return False, "Webhook تنظیم نشد: " + why
    store.db.bots.update_one({"pid": pid}, {"$set": {"live": no}})
    store.db.versions.delete_many({"pid": pid, "no": {"$lte": no - config.MAX_VERSIONS}})
    store.log_event(pid, "info", f"انتشار نسخه {no}")
    return True, f"نسخه‌ی {no} منتشر شد. @{rec['username']}"


def rollback(project, no):
    pid = project["_id"]
    ver = store.db.versions.find_one({"pid": pid, "no": no})
    rec = store.db.bots.find_one({"pid": pid})
    if not ver or not rec:
        return False, "نسخه یا ربات پیدا نشد."
    ok, why = set_webhook(rec, project, json.loads(ver["nodes"]))
    if not ok:
        return False, why
    store.db.bots.update_one({"pid": pid}, {"$set": {"live": no}})
    store.log_event(pid, "info", f"بازگشت به نسخه {no}")
    return True, f"نسخه‌ی {no} اکنون فعال است."


def stop(project):
    rec = store.db.bots.find_one({"pid": project["_id"]})
    if rec:
        try:
            runtime.bot_for(rec).call("deleteWebhook", drop_pending_updates=True)
        except Exception:
            pass
        store.db.bots.update_one({"pid": project["_id"]}, {"$set": {"live": 0}})


def disconnect(project):
    stop(project)
    store.db.bots.delete_one({"pid": project["_id"]})
