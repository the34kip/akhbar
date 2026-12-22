# اخبار (Akhbar)

خبرخوان ساده و خودکار روی گیت‌هاب: هر ۳۰ دقیقه فیدهای RSS عمومی چند رسانه را می‌گیرد، خبر‌ها را یکدست و بدون تکرار می‌کند و در `docs/news.json` می‌نویسد و یک صفحهٔ سادهٔ فارسی (راست‌به‌چپ، سیاه‌وسفید، بدون فایل یا فونت خارجی) در `docs/index.html` می‌سازد.

هر خبر مستقیم به صفحهٔ اصلی منبع لینک می‌شود؛ متن کامل خبر در این پروژه ذخیره نمی‌شود، فقط عنوان، لینک، نام منبع، زمان انتشار و خلاصهٔ کوتاه.

## دیدن خبرها

- صفحه (GitHub Pages): https://the34kip.github.io/akhbar/
- دادهٔ خام JSON: https://raw.githubusercontent.com/the34kip/akhbar/main/docs/news.json
- وضعیت فیدها: https://raw.githubusercontent.com/the34kip/akhbar/main/docs/status.json
- صفحه از طریق Pages: https://the34kip.github.io/akhbar/news.json

## فیدها

| منبع | زبان | آدرس فید |
|---|---|---|
| BBC فارسی | fa | https://feeds.bbci.co.uk/persian/rss.xml |
| DW فارسی | fa | https://rss.dw.com/syndication/feeds/dwworld.per.xml |
| رادیو فردا | fa | https://www.radiofarda.com/api/zrrtpol-vomx-tpeoogpi |
| صدای آمریکا | fa | https://ir.voanews.com/api/zkup_empmy |
| ایران اینترنشنال | fa | https://iranintl.com/feed |
| یورونیوز فارسی | fa | https://parsi.euronews.com/rss |
| خبرگزاری مهر | fa | https://www.mehrnews.com/rss |
| تابناک | fa | https://www.tabnak.ir/fa/rss/allnews |
| ایسنا | fa | https://www.isna.ir/rss |
| BBC World | en | https://feeds.bbci.co.uk/news/world/rss.xml |
| The Guardian World | en | https://www.theguardian.com/world/rss |
| Al Jazeera | en | https://www.aljazeera.com/xml/rss/all.xml |
| DW English | en | https://rss.dw.com/rdf/rss-en-all |
| NPR World | en | https://feeds.npr.org/1004/rss.xml |

## به‌روزرسانی

- `.github/workflows/update.yml` هر ۳۰ دقیقه (`cron: "*/30 * * * *"`) اجرا می‌شود و از تب Actions دستی هم (`workflow_dispatch`) قابل اجراست.
- `scripts/fetch_news.py` فقط از کتابخانهٔ استاندارد پایتون استفاده می‌کند.
- هر فید ۲۵ ثانیه فرصت دارد؛ خطای یک فید بقیه را متوقف نمی‌کند و در `docs/status.json` ثبت می‌شود.
- برای هر منبع حداکثر ۳۰ خبر آخر و در کل حداکثر ۴۰۰ خبر نگه داشته می‌شود؛ خبرهای تکراری با لینک (بدون پارامترهای ردیابی) و عنوان حذف می‌شوند.
- خبرهای قبلی از `docs/news.json` خوانده و با خبرهای تازه ادغام می‌شوند تا اگر یک فید موقتاً قطع شد، خبرها پاک نشوند.
- برای افزودن منبع، یک سطر به `FEEDS` در `scripts/fetch_news.py` اضافه کنید.

## استفاده

فقط فیدهای عمومی و رسمی سایت‌ها خوانده می‌شود؛ چیزی پشت لاگین یا با دور زدن محدودیت‌ها خوانده نمی‌شود. لینک هر خبر به منبع اصلی باز می‌شود.
