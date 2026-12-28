"""ورودی برنامه: وب‌هوک‌ها فقط در صف می‌گذارند و فوری پاسخ می‌دهند.   اجرا: gunicorn app:app"""
import os, hmac, logging, threading
from flask import Flask, request
import config, runtime, studio, webapp
import db as store

logging.basicConfig(level=logging.INFO)


def studio_handler(update):
    studio.handle(runtime.studio_bot, update)


def create_app(database=None, start=True):
    if database is None:
        config.require()
    store.init(database)
    app = Flask(__name__)
    app.config["MAX_CONTENT_LENGTH"] = 20 * 1024 * 1024
    owner, started, guard = os.getpid(), set(), threading.Lock()

    @app.before_request
    def ensure_workers():
        # Render برنامه را قبل از fork لود می‌کند و تردها به پروسه‌ی فرزند نمی‌روند،
        # پس تردها با اولین درخواست در همان پروسه‌ای ساخته می‌شوند که جواب می‌دهد.
        pid = os.getpid()
        if not start or pid in started:
            return
        with guard:
            if pid not in started:
                if database is None and config.MONGO_URI and pid != owner:
                    store.init()                      # اتصال Mongo باید بعد از fork تازه ساخته شود
                runtime.start_workers(studio_handler)
                started.add(pid)
                logging.getLogger("studio").info("workers started (pid %s)", pid)

    def accept(source, secret):
        given = request.headers.get("X-Telegram-Bot-Api-Secret-Token", "")
        if not hmac.compare_digest(given.encode(), secret.encode()):
            return "", 403
        up = request.get_json(silent=True)
        if not isinstance(up, dict) or "update_id" not in up:
            return "", 400
        logging.getLogger("studio").info("update %s received (%s)", up["update_id"], source)
        runtime.enqueue(source, up)
        return "ok"

    webapp.register(app)

    @app.post("/studio")
    def studio_hook():
        return accept("studio", config.studio_secret())

    @app.post("/bot/<hid>")
    def bot_hook(hid):
        rec = store.db.bots.find_one({"hid": hid})
        return accept(rec["pid"], rec["secret"]) if rec else ("", 404)

    @app.get("/")
    def health():
        return "ok"

    if start:
        r = runtime.studio_bot.call("setWebhook", url=f"{config.BASE_URL}/studio", secret_token=config.studio_secret(),
                                    allowed_updates=["message", "callback_query"])
        if not r.get("ok"):
            raise RuntimeError("setWebhook استودیو ناموفق بود: " + str(r.get("description")))
        runtime.studio_bot.call("setMyCommands", commands=[{"command": "start", "description": "خانه"},
                                    {"command": "app", "description": "استودیوی تصویری"}])
        runtime.studio_bot.call("setChatMenuButton", menu_button={"type": "web_app", "text": "استودیو",
                                "web_app": {"url": f"{config.BASE_URL}/app"}})
        info = runtime.studio_bot.call("getMe").get("result", {})
        logging.getLogger("studio").info("studio ready: @%s  webhook: %s/studio", info.get("username"), config.BASE_URL)
    return app


def __getattr__(name):              # gunicorn app:app
    if name == "app":
        globals()["app"] = create_app()
        return globals()["app"]
    raise AttributeError(name)
