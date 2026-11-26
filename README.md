# 🤖 مراقب البوتات

لوحة تحكم بتشتغل على الـ VPS بتاعك وبتوريك:

- **كل بوت شغال ولا واقف**، وشغال من إمتى.
- **كل بوت كسب قد إيه**: الإجمالي، النهارده، آخر 7 أيام، وآخر 30 يوم.
- **عدد الصفقات** و**نسبة الصفقات الكسبانة**.
- **رسم بياني** للربح والخسارة يوم بيوم في آخر 30 يوم.
- البوتات **مترتبة من الأكتر ربحًا للأقل**، وفوق خالص إجمالي الأرباح وأحسن بوت.

اللوحة بالعربي، وبتحدّث نفسها لوحدها، وبتشتغل على الموبايل والكمبيوتر.

وكمان **بيحميك لو حاجة وقعت**:

- 📲 **تنبيه على Telegram** لو بوت وقف أو رجع، أو السيرفر عمل ريستارت.
- 🔄 **يشغّل البوت تاني لوحده** لو وقف (بحد أقصى عدد مرات في الساعة).
- 💾 **يحفظ الصفقات المفتوحة** كل دقيقة، علشان لو السيرفر وقع تعرف كان فيه إيه مفتوح.
- 🛡 **ينبهك على أي صفقة مفتوحة من غير ستوب لوس على المنصة**، لأنها هي اللي ممكن تخسرك لو السيرفر وقع.
- 💓 **يبعت نبضة لخدمة خارجية**، فلو السيرفر كله وقع، الخدمة دي تبعتلك.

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

## 🛡 حماية الصفقات لو السيرفر وقع (مهم جدًا)

**الحقيقة الأول:** لو السيرفر وقع، أي برنامج شغال عليه (البوت ومراقب البوتات) بيقع معاه. الحاجة الوحيدة
اللي بتحمي صفقتك ساعتها هي **أمر ستوب لوس متسجّل على المنصة نفسها** (Binance مثلًا)، لأن المنصة
بتنفذه حتى لو السيرفر بتاعك مطفي.

علشان كده الحماية على 5 طبقات:

| الطبقة | بتعمل إيه | إزاي تفعّلها |
|---|---|---|
| 1. ستوب لوس على المنصة | يقفل الصفقة لو السعر نزل، **حتى لو السيرفر واقع** | في Freqtrade: `"stoploss_on_exchange": true` في `order_types`. البوت بتاعك: خليه يبعت أمر Stop للمنصة أول ما يفتح الصفقة |
| 2. تنبيه الصفقات المش محمية | لو صفقة اتفتحت من غير ستوب على المنصة، يبعتلك فورًا | تلقائي (محتاج Telegram) |
| 3. إعادة التشغيل التلقائي | لو البوت وقع، يشغّله تاني | `restart: true` للبوت |
| 4. تنبيه وقوع البوت/السيرفر | يبعتلك رسالة فيها الصفقات اللي كانت مفتوحة | إعدادات Telegram |
| 5. مراقب خارجي | لو السيرفر **كله** وقع، خدمة برة السيرفر تبعتلك | `heartbeat_url` (تحت) |

### إعداد Telegram (5 دقايق)

1. افتح Telegram وكلّم **@BotFather**، واكتب `/newbot` وكمّل الخطوات. هيديك **token** شبه `123456:ABC-DEF...`.
2. ابعت أي رسالة للبوت الجديد بتاعك.
3. افتح في المتصفح: `https://api.telegram.org/bot<TOKEN>/getUpdates`، ودوّر على `"chat":{"id":` والرقم اللي بعده هو الـ **chat_id**.
4. حطهم في `config.yaml`:
   ```yaml
   alerts:
     telegram:
       bot_token: "123456:ABC-DEF..."
       chat_id: "123456789"
   ```
5. جرّب: `.venv/bin/python -m botmonitor --config config.yaml --test-alert`

### مراقب خارجي لو السيرفر كله وقع (ببلاش)

1. اعمل حساب على [healthchecks.io](https://healthchecks.io) واعمل Check جديد (Period: 5 دقايق، Grace: 5 دقايق).
2. انسخ رابط الـ ping وحطه في `config.yaml`:
   ```yaml
   heartbeat_url: https://hc-ping.com/xxxxxxxx-xxxx-...
   ```
3. من Integrations في healthchecks.io وصّله بـ Telegram أو الإيميل.

كده لو السيرفر وقع أو النت قطع عنه، النبضات هتقف وهتوصلك رسالة خلال دقايق.

### لما السيرفر يرجع بعد ما يقع

- البرنامج بيكتشف إن السيرفر عمل ريستارت، وبيبعتلك تقرير فيه: كان واقف قد إيه، وحالة كل بوت دلوقتي،
  و**الصفقات اللي كانت مفتوحة قبل ما يقع** (من آخر نسخة محفوظة في `state/positions.json`).
- Freqtrade بيرجع يكمّل صفقاته المفتوحة لوحده من قاعدة البيانات. لو بوتك خاص، اتأكد إنه بيحفظ صفقاته
  المفتوحة في ملف ويقراها لما يشتغل تاني.
- علشان كل حاجة تقوم لوحدها بعد الريستارت: شغّل البوتات ومراقب البوتات كخدمات systemd مع `enable`،
  أو Docker بـ `restart: unless-stopped`، أو `pm2 startup` و `pm2 save`.

### إعادة تشغيل خدمات systemd من غير root

`systemctl restart` محتاج صلاحيات. لو مراقب البوتات شغال بمستخدم عادي، اسمح له يعيد تشغيل البوتات بس:

```bash
sudo visudo -f /etc/sudoers.d/botmonitor
# واكتب السطر ده (غيّر ubuntu واسم الخدمة):
ubuntu ALL=(root) NOPASSWD: /usr/bin/systemctl restart freqtrade-btc
```

وفي الإعدادات: `restart_command: "sudo systemctl restart freqtrade-btc"`.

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

### 3) `positions`: الصفقات المفتوحة

- **Freqtrade:** مش محتاج تعمل حاجة، الصفقات المفتوحة بتتقري من نفس مصدر الأرباح.
- **بوتك الخاص:** خليه يكتب الصفقات المفتوحة في ملف JSON كل ما تتغير:

```python
import json, os

def save_open_positions(positions, path="open_positions.json"):
    # positions = [{"symbol": "BTC/USDT", "amount": 0.01, "entry_price": 65000,
    #               "stop_loss": 63000, "stop_on_exchange": True, "id": 123}]
    tmp = path + ".tmp"
    with open(tmp, "w") as f:
        json.dump(positions, f)
    os.replace(tmp, path)   # علشان الملف ميبوظش لو الكهربا قطعت
```

وفي الإعدادات:

```yaml
    positions:
      type: json
      path: /home/ubuntu/my-bot/open_positions.json
```

`stop_on_exchange: true` معناها إن فيه أمر ستوب لوس على المنصة نفسها. لو `false`، هيوصلك تنبيه.

### 4) `restart`: إعادة التشغيل لو وقف

```yaml
    restart: true
    # اختياري: لازم تكتبه لو البوت من نوع process
    restart_command: "/home/ubuntu/bot/venv/bin/python /home/ubuntu/bot/bot.py"
```

مع systemd و Docker و pm2 مش محتاج `restart_command`. البرنامج بيعرف الأمر لوحده.

---

## الأمان

- **حط باسورد دايمًا** في `auth.password` (أو متغير البيئة `BOTMONITOR_PASSWORD`).
- البرنامج **مش بيفتح ولا بيقفل صفقات**، ومش محتاج مفاتيح API بتاعة المنصة. الحاجة الوحيدة اللي بيعملها هي إعادة تشغيل البوت
  لو إنت فعّلت `restart`. قاعدة بيانات Freqtrade بتتفتح للقراءة فقط.
- `/api/health` مفتوح من غير باسورد (علشان المراقبة الخارجية) ومبيظهرش غير عدد البوتات الشغالة.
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
- `botmonitor/monitor.py`: المراقبة المستمرة، والتنبيهات، وإعادة التشغيل، وحفظ الصفقات
- `botmonitor/alerts.py`: Telegram
- `botmonitor/actions.py`: أوامر إعادة التشغيل
- `botmonitor/app.py`: السيرفر والـ API (`/api/bots` و `/api/health`)
- `botmonitor/static/index.html`: اللوحة
