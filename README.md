# 🤖 مراقب البوتات

لوحة تحكم بتشتغل على الـ VPS بتاعك وبتوريك:

- **كل بوت شغال ولا واقف**، وشغال من إمتى.
- **كل بوت كسب قد إيه**: الإجمالي، النهارده، آخر 7 أيام، وآخر 30 يوم.
- **عدد الصفقات** و**نسبة الصفقات الكسبانة**.
- **رسم بياني** للربح والخسارة يوم بيوم في آخر 30 يوم.
- البوتات **مترتبة من الأكتر ربحًا للأقل**، وفوق خالص إجمالي الأرباح وأحسن بوت.

اللوحة بالعربي، وبتحدّث نفسها لوحدها، وبتشتغل على الموبايل والكمبيوتر.

---

## التشغيل على الـ VPS (خطوة بخطوة)

```bash
# 1) نزّل المشروع
git clone https://github.com/mohkhamis/mohamed-hassan.git
cd mohamed-hassan

# 2) ثبّت المتطلبات
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt

# 3) جهّز الإعدادات
cp config.example.yaml config.yaml
nano config.yaml        # ضيف بوتاتك وغيّر الباسورد

# 4) شغّل
.venv/bin/python -m botmonitor --config config.yaml --port 8800
```

افتح في المتصفح: `http://IP-السيرفر:8800`، وادخل باسم المستخدم والباسورد اللي حطيتهم في `config.yaml`.

> ⚠️ لو البورت مقفول، افتحه: `sudo ufw allow 8800`

### علشان يفضل شغال على طول (حتى بعد الريستارت)

```bash
nano deploy/botmonitor.service      # عدّل المسار واسم المستخدم
sudo cp deploy/botmonitor.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now botmonitor
```

---

## إزاي أضيف بوت؟

كل بوت في `config.yaml` محتاج ثلاث حاجات:

```yaml
bots:
  - name: اسم البوت
    status:   # إزاي أعرف إنه شغال
      ...
    profit:   # منين أقرا الأرباح
      ...
```

### 1) `status`: إزاي أعرف إن البوت شغال

| البوت شغال بـ | الإعداد |
|---|---|
| `python bot.py` أو أي أمر عادي | `{type: process, match: "bot.py"}` |
| خدمة systemd | `{type: systemd, service: اسم-الخدمة}` |
| Docker | `{type: docker, container: اسم-الكونتينر}` |
| pm2 | `{type: pm2, name: اسم-العملية}` |
| بيرد على رابط (زي Freqtrade) | `{type: http, url: "http://127.0.0.1:8080/api/v1/ping"}` |

> لو مش عارف البوت شغال بإيه، شغّل `ps aux | grep python` وخد جزء مميز من أمر التشغيل وحطه في `match`.

### 2) `profit`: منين أقرا الأرباح

| مصدر الأرباح | الإعداد |
|---|---|
| **Freqtrade** عن طريق الـ API | `{type: freqtrade_api, url: "http://127.0.0.1:8080", username: ..., password: ...}` |
| **Freqtrade** من قاعدة البيانات مباشرة | `{type: freqtrade_db, path: ".../user_data/tradesv3.sqlite"}` |
| ملف **CSV** | `{type: csv, path: trades.csv, time_column: time, profit_column: profit}` |
| ملف **JSON** | `{type: json, path: trades.json, time_key: time, profit_key: profit}` |

**لو البوت بتاعك (مش Freqtrade)**: خليه يكتب سطر في ملف CSV مع كل صفقة بتتقفل:

```csv
time,profit
2026-11-26 10:15:00,3.25
2026-11-26 11:40:00,-1.10
```

الوقت ممكن يكون بالشكل ده أو ISO أو timestamp، والربح بيكون بعملة الحساب (USDT مثلًا)، والخسارة بالسالب.

مثال بـ Python تضيفه في البوت:

```python
import csv, datetime, os

def log_trade(profit: float, path="trades.csv"):
    new = not os.path.exists(path)
    with open(path, "a", newline="") as f:
        w = csv.writer(f)
        if new:
            w.writerow(["time", "profit"])
        w.writerow([datetime.datetime.now(datetime.timezone.utc).isoformat(), profit])
```

---

## الأمان

- **حط باسورد دايمًا** في `auth.password` (أو متغير البيئة `BOTMONITOR_PASSWORD`).
- البرنامج **بيقرا بس**: مش بيوقّف ولا بيشغّل البوتات، ولا بيعدّل أي حاجة. قاعدة بيانات Freqtrade بتتفتح للقراءة فقط.
- ملف `config.yaml` فيه باسوردات، ومتضاف في `.gitignore` علشان ميترفعش على GitHub بالغلط.
- للحماية الأكتر: شغّله على `--host 127.0.0.1` وادخل عليه بـ SSH tunnel:
  `ssh -L 8800:127.0.0.1:8800 user@IP-السيرفر` وبعدين افتح `http://localhost:8800`.

## للمطورين

```bash
pip install -r requirements-dev.txt
python -m pytest
```

- `botmonitor/status.py`: فحص حالة البوت
- `botmonitor/sources.py`: قراية الصفقات من كل مصدر
- `botmonitor/metrics.py`: حساب الأرباح
- `botmonitor/app.py`: السيرفر والـ API (`/api/bots`)
- `botmonitor/static/index.html`: اللوحة
