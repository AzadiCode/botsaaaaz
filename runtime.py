"""صف Updateها و اجرای ربات‌های منتشرشده."""
import re, time, json, socket, ipaddress, threading, datetime, logging, uuid, traceback
from urllib.parse import urlsplit
import requests
import config, engine, tg
import db as store
from db import DuplicateKeyError

log = logging.getLogger("studio")
studio_bot = tg.Bot(config.BOT_TOKEN)
make_bot = tg.Bot                       # در تست جایگزین می‌شود
_bots, _rate = {}, {}
_locks = [threading.Lock() for _ in range(64)]
_claim = threading.Lock()


def bot_for(rec):
    token = store.decrypt(rec["token"])
    b = _bots.get(rec["pid"])
    if not b or b.token != token:
        b = _bots[rec["pid"]] = make_bot(token)
    return b


def enqueue(source, update, run_at=0, job=None, key=None):
    """source = 'studio' یا شناسه‌ی پروژه. کلید یکتا از اجرای دوباره‌ی Update جلوگیری می‌کند."""
    key = key or f"{source}:{update['update_id']}"
    try:
        store.db.queue.insert_one({
            "_id": key, "source": source, "update": update, "job": job, "status": "queued",
            "run_at": run_at or time.time(), "tries": 0,
            "expire": datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(days=3)})
        return True
    except DuplicateKeyError:
        return False


def public_host(url):
    """جلوگیری از SSRF: فقط https به نشانی‌های عمومی."""
    u = urlsplit(url)
    if u.scheme != "https" or not u.hostname or (u.port or 443) != 443 or u.username:
        return False
    try:
        infos = socket.getaddrinfo(u.hostname, 443)
    except OSError:
        return False
    return all(ipaddress.ip_address(i[4][0]).is_global for i in infos)


def call_api(method, url, body, headers):
    # محدودیت باقی‌مانده: DNS rebinding (بین بررسی و اتصال) کاملاً بسته نیست
    if not public_host(url):
        raise engine.FlowError("آدرس API مجاز نیست")
    try:
        if body:
            headers = {"Content-Type": "application/json", **headers}
        with requests.request(method, url, data=body.encode() if body else None, headers=headers,
                              timeout=8, allow_redirects=False, stream=True) as r:
            raw = r.raw.read(100_001, decode_content=True)
            if not 200 <= r.status_code < 300:
                raise engine.FlowError(f"API کد {r.status_code} برگرداند")
    except engine.FlowError:
        raise
    except Exception as e:
        raise engine.FlowError("خطای اتصال API: " + type(e).__name__)
    if len(raw) > 100_000:
        raise engine.FlowError("پاسخ API بیش از حد بزرگ است")
    text = raw.decode("utf-8", "replace")
    try:
        return json.loads(text)
    except ValueError:
        return text


class LiveIO:
    clicked = None                              # شناسه‌ی پیامی که دکمه‌اش زده شده
    def __init__(self, rec, bot, chat, uid, version):
        self.rec, self.bot, self.chat, self.uid, self.version = rec, bot, chat, uid, version
        self.pid = rec["pid"]

    def note(self, text):
        pass

    def error(self, nid, msg):
        store.log_event(self.pid, "error", f"{nid}: {msg}")

    def send(self, node, text, kb):
        cfg = node["cfg"] if node else {}
        data = {"chat_id": self.chat, "parse_mode": "HTML"}
        if kb:
            data["reply_markup"] = kb
        media = cfg.get("media") if node and node["type"] == "message" else None
        if media:
            r = self.send_media(media, text, data)
        else:
            r = self.bot.call("sendMessage", text=text or "…", **data)
        if not r.get("ok"):
            raise engine.FlowError("ارسال پیام: " + str(r.get("description")))

    def edit(self, node, text, kb):
        """همان پیامِ دکمه‌دارِ کلیک‌شده را ویرایش می‌کند؛ False یعنی پیام تازه فرستاده شود."""
        mid, self.clicked = self.clicked, None           # فقط یک بار؛ پیام‌های بعدیِ مسیر تازه‌اند
        if not mid or node["cfg"].get("media") or (kb and "inline_keyboard" not in kb):
            return False
        data = {"chat_id": self.chat, "message_id": mid, "text": text or "…", "parse_mode": "HTML"}
        if kb:
            data["reply_markup"] = kb
        r = self.bot.call("editMessageText", **data)
        return bool(r.get("ok")) or "not modified" in str(r.get("description"))

    def send_media(self, media, caption, data):
        """file_id هر ربات مخصوص خودش است؛ فایل یک بار از استودیو منتقل و کش می‌شود."""
        kind = media["kind"]
        method = "send" + kind.capitalize()
        fid = media.get("file_id") or media.get("url")
        cap_kw = {} if kind == "sticker" else {"caption": caption}
        if isinstance(fid, str) and fid.startswith("http"):
            return self.bot.call(method, **cap_kw, **{kind: fid}, **data)
        key = f"{self.pid}:{self.rec['bot_id']}:{fid}"
        cached = store.db.media.find_one({"_id": key})
        if cached:
            return self.bot.call(method, **cap_kw, **{kind: cached["file_id"]}, **data)
        got = studio_bot.download(fid)
        if not got:
            return {"ok": False, "description": "دریافت فایل ممکن نشد (سقف ۲۰ مگابایت)"}
        form = {k: (json.dumps(v) if isinstance(v, dict) else v) for k, v in data.items()}
        r = self.bot.call(method, files={kind: got}, **cap_kw, **form)
        if r.get("ok"):
            obj = r["result"].get(kind)
            obj = obj[-1] if isinstance(obj, list) else obj
            if obj:
                store.db.media.update_one({"_id": key}, {"$set": {"file_id": obj["file_id"]}}, upsert=True)
        return r

    def member(self, target):
        target = str(target or "").strip()
        if not target:
            return False
        try:
            r = self.bot.call("getChatMember", chat_id=target, user_id=self.uid)
        except Exception:
            return False
        if not r.get("ok"):
            return False
        status = (r.get("result") or {}).get("status")
        return status not in ("left", "kicked")

    def invoice(self, node, title, amount, payload):
        r = self.bot.call("sendInvoice", chat_id=self.chat, title=title, description=title, payload=payload,
                          currency="XTR", prices=[{"label": title, "amount": amount}], provider_token="")
        if not r.get("ok"):
            raise engine.FlowError("فاکتور ارسال نشد")

    def notify(self, text):
        r = self.bot.call("sendMessage", chat_id=self.rec["owner"], text=text or "…", parse_mode="HTML")
        if not r.get("ok"):
            raise engine.FlowError("خبر به مدیر نرسید؛ مدیر باید ربات را استارت کند")

    def save(self, coll, data):
        if store.db.records.count_documents({"pid": self.pid}) >= config.MAX_RECORDS:
            raise engine.FlowError("سقف رکوردهای ربات پر است")
        store.db.records.insert_one({"_id": uuid.uuid4().hex, "pid": self.pid, "coll": coll, "uid": self.uid,
                                     "data": list(data.items()), "t": time.time()})

    def load(self, coll, scope):
        q = {"pid": self.pid, "coll": coll}
        if scope != "all":
            q["uid"] = self.uid
        return [dict(d["data"]) for d in store.db.records.find(q).sort("t", -1).limit(10)]

    def erase(self, coll):
        store.db.records.delete_many({"pid": self.pid, "coll": coll, "uid": self.uid})

    def api(self, method, url, body, headers):
        return call_api(method, url, body, headers)

    def delay(self, seconds, nid, stack):
        job = {"chat": self.chat, "uid": self.uid, "node": nid, "stack": stack, "version": self.version}
        enqueue(self.pid, {}, run_at=time.time() + seconds, job=job, key="d:" + uuid.uuid4().hex)


def limited(key):
    now = time.time()
    if len(_rate) > 20000:
        _rate.clear()
    start, n = _rate.get(key, (now, 0))
    if now - start > 60:
        start, n = now, 0
    _rate[key] = (start, n + 1)
    return n >= config.RATE_PER_MIN


def process_bot(pid, update, job=None):
    rec = store.db.bots.find_one({"pid": pid})
    if not rec or not rec.get("live"):
        return
    pre = update.get("pre_checkout_query")
    if pre:                                     # تلگرام حداکثر ۱۰ ثانیه منتظر می‌ماند
        d = store.db.end_users.find_one({"_id": f"{pid}:{pre['from']['id']}"})
        inv = (json.loads(d["state"]) if d else {}).get("inv", {}).get(pre.get("invoice_payload"))
        ok = bool(inv) and pre.get("currency") == "XTR" and pre.get("total_amount") == inv["amount"]
        extra = {} if ok else {"error_message": "این فاکتور منقضی شده؛ دوباره سفارش دهید."}
        bot_for(rec).call("answerPreCheckoutQuery", pre_checkout_query_id=pre["id"], ok=ok, **extra)
        return
    cq = update.get("callback_query")
    msg = (cq or {}).get("message") if cq else update.get("message")
    if job:
        chat, uid, user = job["chat"], job["uid"], None
    else:
        if not msg or msg["chat"]["type"] != "private":
            return
        user = (cq or msg)["from"]
        chat, uid = msg["chat"]["id"], user["id"]
    ver = store.db.versions.find_one({"pid": pid, "no": job["version"] if job else rec["live"]})
    if not ver:
        return
    nodes = json.loads(ver["nodes"])
    bot = bot_for(rec)
    if cq:
        bot.call("answerCallbackQuery", callback_query_id=cq["id"])
    payment = None if job or cq else msg.get("successful_payment")
    if not job and not payment and limited(f"{pid}:{uid}"):
        return
    key = f"{pid}:{uid}"
    doc = store.db.end_users.find_one({"_id": key})
    state = json.loads(doc["state"]) if doc else engine.fresh_state()
    if user:
        state["vars"].update(first_name=user.get("first_name", "")[:60], user_id=uid,
                             username=user.get("username", ""))
    gdoc = store.db.globals.find_one({"_id": pid})
    gvars = json.loads(gdoc["vars"]) if gdoc else {}
    before = dict(gvars)
    io = LiveIO(rec, bot, chat, uid, ver["no"])
    if cq:
        io.clicked = msg.get("message_id")
    if payment:
        charge = payment.get("telegram_payment_charge_id", "")
        # اول رسید ثبت و به مدیر خبر داده می‌شود تا پول هیچ‌وقت بی‌رد نماند
        store.db.records.insert_one({"_id": "pay:" + charge, "pid": pid, "coll": "payments", "uid": uid,
                                     "data": {"amount": payment.get("total_amount"), "charge": charge}, "at": time.time()})
        bot.call("sendMessage", chat_id=rec["owner"],
                 text=f"⭐ پرداخت {payment.get('total_amount')} Stars از کاربر {uid}\nتراکنش: {charge}")
        if not engine.paid(nodes, payment.get("invoice_payload", ""), charge, state, gvars, io):
            bot.call("sendMessage", chat_id=chat, text="پرداخت ثبت شد؛ برای تکمیل با پشتیبانی تماس بگیرید.")
    elif job:
        engine.run(nodes, job["node"], state, gvars, io, job["stack"])
    elif cq:
        parts = (cq.get("data") or "").split(":")
        if len(parts) != 4 or not (parts[2].isdigit() and parts[3].isdigit()) or \
                not engine.handle(nodes, {"button": (parts[1], int(parts[2]), int(parts[3]))}, state, gvars, io):
            bot.call("sendMessage", chat_id=chat, text="این دکمه قدیمی است؛ /start را بزنید.")
    else:
        photo = msg.get("photo")
        contact = msg.get("contact") or {}
        engine.handle(nodes, {"text": msg.get("text"), "photo": photo[-1]["file_id"] if photo else None,
                              "phone": contact.get("phone_number") if contact.get("user_id") == uid else None},
                      state, gvars, io)
    # متغیرها به‌صورت رشته‌ی JSON ذخیره می‌شوند تا نام‌ها محدودیت کلید MongoDB نداشته باشند
    store.db.end_users.update_one({"_id": key}, {"$set": {"pid": pid, "state": json.dumps(state), "seen": time.time()}}, upsert=True)
    if gvars != before:
        # ادغام فقط کلیدهای تغییرکرده تا کاربران هم‌زمان مقدار هم را پاک نکنند
        with _locks[hash(pid) % 64]:
            cur = store.db.globals.find_one({"_id": pid})
            cur = json.loads(cur["vars"]) if cur else {}
            cur.update({k: v for k, v in gvars.items() if before.get(k) != v})
            store.db.globals.update_one({"_id": pid}, {"$set": {"vars": json.dumps(cur)}}, upsert=True)


def work_one(studio_handler):
    now = time.time()
    with _claim:
        item = store.db.queue.find_one_and_update(
            {"status": "queued", "run_at": {"$lte": now}},
            {"$set": {"status": "run", "started": now}, "$inc": {"tries": 1}},
            sort=[("run_at", 1)], return_document=True)
    if not item:
        return False
    src, up = item["source"], item["update"]
    sender = (up.get("message") or up.get("callback_query") or up.get("pre_checkout_query") or {}).get("from", {})
    uid = item["job"]["uid"] if item.get("job") else sender.get("id")
    try:
        with _user_lock(src, uid):
            if src == "studio":
                studio_handler(up)
            else:
                process_bot(src, up, item.get("job"))
        status = "done"
    except Exception as e:                      # خرابی یک ربات به بقیه سرایت نمی‌کند
        log.error("job failed:\n%s", re.sub(r"\d{6,12}:[A-Za-z0-9_-]{30,}", "<token>", traceback.format_exc()))
        store.log_event(src, "error", "اجرای ناموفق: " + type(e).__name__)
        import reports                      # دیرهنگام، تا import حلقوی نشود
        reports.crash(e, "استودیو" if src == "studio" else "ربات کاربر", uid)
        status = "failed"
    store.db.queue.update_one({"_id": item["_id"]}, {"$set": {"status": status}})
    return True


_user_locks = [threading.Lock() for _ in range(128)]


def _user_lock(src, uid):
    return _user_locks[hash(f"{src}:{uid}") % 128]


def recover():
    """کارهای نیمه‌تمام بعد از ری‌استارت: یک بار دوباره، بعد رها."""
    now = datetime.datetime.now(datetime.timezone.utc)
    store.db.queue.delete_many({"expire": {"$lt": now}})
    store.db.logs.delete_many({"expire": {"$lt": now}})
    old = time.time() - 180
    for d in list(store.db.queue.find({"status": "run", "started": {"$lt": old}})):
        store.db.queue.update_one({"_id": d["_id"]}, {"$set": {"status": "queued" if d["tries"] < 2 else "failed"}})


def start_workers(studio_handler):
    def loop(i):
        last = 0
        while True:
            try:
                if i == 0 and time.time() - last > 60:
                    recover()
                    last = time.time()
                if not work_one(studio_handler):
                    time.sleep(0.4)
            except Exception as e:
                log.error("worker: %s", type(e).__name__)
                time.sleep(2)

    for i in range(config.WORKERS):
        threading.Thread(target=loop, args=(i,), daemon=True).start()
