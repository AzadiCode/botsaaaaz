# Azadi Native Bot Studio — AI GUIDE (هر دور اول این را بخوان)

ربات‌ساز تلگرام کاملاً داخل چت (+ مینی‌اپ در /app). Python + Flask + MongoDB، وب‌هوک روی Render (`gunicorn app:app --workers 1 --threads 8`). فایل‌ها فلت، بدون پوشه، با import صریح.

**FAST START:** (۱) این راهنما را تا `## Changelog` بخوان → (۲) درخواست را با *Quick routing* دسته‌بندی کن → (۳) فقط همان فایل‌ها را باز کن (`grep -n "نام" *.py`) → (۴) مستقیم پیاده کن → (۵) تست و تحویل.

## Working rules (الزامی)
1. فقط فایل‌های لازم را باز کن.
2. بعد از تغییر: `python3 -m py_compile` روی فایل‌های تغییرکرده و `python3 test_all.py` (تلگرام و دیتابیس شبیه‌سازی‌شده‌اند).
3. تحویل: یک زیپ `studio-changed.zip` فقط با فایل‌های تغییرکرده + همین راهنما. کاربر با گوشی دستی روی GitHub آپلود می‌کند؛ همیشه لیست فایل‌های تغییرکرده را بنویس.
4. هر دور یک خط به Changelog اضافه کن و اگر لازم شد File map و Quick routing را به‌روز کن.
5. کاربر فارسی‌زبان است؛ ویژگی‌ها ساده بماند. گزینه‌ی بدون عملکرد نساز و چیز تست‌نشده را آماده اعلام نکن.
6. فایل تازه فقط برای سیستم مستقل؛ بقیه در فایل موجود.

## File map
| فایل | کار | نام‌های مهم |
|---|---|---|
| `webapp.py`, `index.html` | مینی‌اپ و API آن | `compile_graph`, `editable` |
| `app.py` | وب‌هوک‌ها، راه‌اندازی | `create_app` |
| `config.py` | env و سقف‌ها | `MAX_*`, `require` |
| `db.py` | Mongo، ایندکس، رمز توکن، گزارش | `init`, `encrypt`, `log_event` |
| `tg.py` | Bot API، entities → HTML | `Bot`, `to_html`, `esc` |
| `registry.py` | انواع بخش: توضیح، فیلدها، خروجی‌ها | `NODES`, `edges` |
| `engine.py` | اجرای منطق (ربات و شبیه‌ساز مشترک) | `step`, `run`, `handle` |
| `validate.py` | اعتبارسنجی قبل از انتشار | `check` |
| `runtime.py` | صف، ربات‌های کاربران، API امن | `enqueue`, `process_bot`, `LiveIO` |
| `publish.py` | توکن، Webhook، نسخه‌ها | `connect`, `publish`, `rollback` |
| `studio.py` | صفحه‌ها و روتر استودیو، `/admin` | `on_callback`, `on_message` |
| `ui.py` | ابزار مشترک رابط | `Ctx`, `B`, `project`, `save` |
| `sim.py` | تست داخل چت | `SimIO`, `feed` |
| `templates.py` | قالب‌های آماده | `TEMPLATES` |
| `test_all.py`, `memory_db.py` | تست | |

## Quick routing
| درخواست | باز کن | شاید هم |
|---|---|---|
| متن و دکمه‌ی صفحه‌های استودیو | `studio.py` | نقشه، ویرایش بخش، دکمه‌ها | نوع بخش تازه | `registry.py`, `engine.py` (`step`) | `editor.py` (`NEW_TYPES`)، `validate.py`، `sim.py` و `runtime.py` (اگر io تازه خواست) |
| رفتار ربات ساخته‌شده | `engine.py`, `runtime.py` | |
| گروه/کانال | `runtime.py` (`process_bot`)، `publish.py` (`allowed_updates`) | `registry.py` |
| انتشار و نسخه | `publish.py` | `studio.py` |
| داده‌ها | `runtime.py` (`LiveIO`)، `studio.py` (`data_view`) | |
| قالب تازه | `templates.py` | |

## نکته‌های کلیدی
- متن‌های استودیو فعلاً داخل `studio.py`، `editor.py`، `registry.py` هستند (فایل متن جدا ندارد).
- `callback_data` حداکثر ۶۴ بایت؛ قالب `cmd:pid:arg`. نام فارسی داخل callback نگذار (ایندکس بگذار).
- هر دسترسی به پروژه فقط با `ui.project` (بررسی مالک).
- گفتگوی چندمرحله‌ای: `users.state = {"s": ...}`؛ هر callback آن را پاک می‌کند (جز دکمه‌ی شبیه‌ساز).
- بخش‌ها و اتصال‌ها داخل `projects.nodes`؛ انتشار یک کپی ثابت در `versions` می‌سازد.
- `file_id` هر ربات جداست؛ انتقال و کش در `LiveIO.send_media`.
- توکن هرگز در لاگ یا پیام نیاید.
- صف و قفل‌ها به `--workers 1` وابسته‌اند.

## Tunables / env
`BOT_TOKEN`, `SECRET_KEY` (عوض نشود), `MONGO_URI` (اختیاری؛ خالی = `memory_db.py` موقت), `BASE_URL`, `DB_NAME`, `ADMIN_IDS`, `WORKERS`, `MAX_PROJECTS`.

## وضعیت
تلگرام و MongoDB واقعی هنوز تست نشده‌اند. نداریم: گروه/کانال، پیام همگانی، خروجی داده، Undo، پنل مدیر کامل. جزئیات در `README.md`.

## Changelog
- R11 (مینی‌اپ): درخشش و هاله‌ی بلوک در حال اجرا در تست بیشتر شد (`halo` در index.html)؛ در پنل تست، دکمه‌های ریز دستورهای `/start` بالای کادر چت نشان داده می‌شوند و با کلیک همان دستور ارسال می‌شود (`cmds`, `quick`).
- R7: رنگ دکمه (`style`: success/primary/danger) در ویرایشگر و موتور (Bot API 9.4)؛ نقشه‌ی استودیو با `preview.render` لاتین و درختی شد (برچسب‌ها لینک به بخش‌اند).
- R8: در ساخت هوش مصنوعی، طرح پیشنهادی همیشه نمایش داده می‌شود؛ اگر مدل همراه طرح پیش‌نویس بخش‌ها را هم بفرستد، پیش‌نویس فقط به‌صورت نقشه نشان داده می‌شود و تا تایید کاربر ذخیره نمی‌شود.
- R1: نسخه‌ی اول استودیو.
- R2: افزودن راهنمای AI.
- R6: نتیجه‌ی ساخت هوش مصنوعی فوری نشان داده می‌شود؛ بازبینی در پس‌زمینه (`ai_builder.late_review`).
- R5: رفع بی‌پاسخی روی Render (preload): تردها در `app.py` با اولین درخواست ساخته می‌شوند؛ هنگام لود ترد نساز.
- R4: دیتابیس موقت داخلی `memory_db.py` به‌جای mongomock؛ لاگ دریافت Update و خطای کامل.
- R3: `MONGO_URI` اختیاری شد (مثل نمونه).

- ai_builder.py: ساخت/تغییر/عیب‌یابی با هوش مصنوعی + /gaps برای ادمین. env: AI_BASE_URL, AI_API_KEY, AI_MODEL, ADMIN_IDS
- مینی‌اپ تصویری بر پایه‌ی robobuf-studio-v7 اضافه شد (/app)؛ پروژه‌ی تغییرکرده در چت در مینی‌اپ قفل است.
- ویرایش دستی چت خاموش شد (MANUAL_EDITOR)، پنل ادمین اضافه شد، مینی‌اپ همه‌ی پروژه‌ها را باز می‌کند (decompile) و نوار پایین/پنل‌ها مرتب شد.
- ساخت دستی در چت کامل حذف شد (editor.py و templates.py)؛ ساخت فقط با هوش مصنوعی و مینی‌اپ. MANUAL_EDITOR دیگر وجود ندارد.
- R9 (مینی‌اپ): نوار بالا بازطراحی شد؛ ستون ابزار چپ زیر دکمه‌ی سفید بلوک‌ها؛ رها کردن سیم خروجی روی فضای خالی منوی فلوهای پیشنهادی می‌دهد (`suggest`, `build`, آرایه‌ی `F` در index.html).
- R10 (مینی‌اپ): منوی رها کردن سیم ساده شد؛ فقط نوار کوچک بلوک‌های موجود بر اساس بلوک مبدأ (`NEXT`, `suggest`, `build`)؛ فلوهای آماده و تب‌ها حذف شدند.
