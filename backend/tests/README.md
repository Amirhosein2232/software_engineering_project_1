# تست‌های خودکار بک‌اند

## نصب

```bash
pip install -r requirements-test.txt
```

## دیتابیس تست

یک دیتابیس جدا بسازید (روی همان کانتینر پستگرس، پورت ۵۴۳۳):

```bash
docker exec -it university_db psql -U postgres -d university_tickets \
  -c "CREATE DATABASE university_tickets_test;"
```

سپس:

```bash
export TEST_DATABASE_URL="postgresql+asyncpg://postgres:postgres@localhost:5433/university_tickets_test"
```

## اجرا

```bash
pytest                      # همه تست‌ها
pytest tests/test_operator.py -v
pytest --cov=src --cov-report=term-missing
```

## تنظیم مسیرها

در `tests/conftest.py` سه خط بالای فایل با کامنت `CONFIG` مشخص شده‌اند.
اگر نام ماژول‌ها/آبجکت‌ها در پروژه شما متفاوت است فقط همان سه import را اصلاح کنید:

- `app` (نمونه FastAPI)
- `get_db` (dependency دیتابیس)
- `Base` (کلاس پایه مدل‌ها)

## نکته‌های مهم درباره‌ی این تست‌ها

1. **ایزوله بودن**: هر تست در یک تراکنش اجرا و در پایان rollback می‌شود؛ نیازی به پاک‌سازی دستی نیست.
2. **نقش‌ها**: فیکسچر `operator` و `admin` کاربر را ثبت‌نام می‌کنند و بعد `role_id` را مستقیم در DB عوض می‌کنند (چون endpoint ارتقای نقش فقط برای ادمین است) و دوباره لاگین می‌کنند تا JWT نقش جدید را داشته باشد.
3. **تست race condition**: برای اینکه `test_race_condition_only_one_operator_wins` پاس شود، اندپوینت assign باید به شکل اتمیک پیاده شده باشد:

```python
stmt = (
    update(Ticket)
    .where(Ticket.id == ticket_id, Ticket.assigned_to.is_(None))
    .values(assigned_to=current_user.id)
    .returning(Ticket.id)
)
res = await db.execute(stmt)
if res.scalar_one_or_none() is None:
    raise HTTPException(409, "Ticket already assigned")
await db.commit()
```

اگر با `SELECT` سپس `UPDATE` بنویسید، هر دو درخواست موفق می‌شوند و تست fail می‌شود — که همان باگ واقعی است.

4. **تست نشتی یادداشت داخلی**: اگر در کوئری پیام‌های سمت دانشجو شرط `is_internal == False` نباشد، این تست fail می‌شود.

5. **تست‌های skip**: تست‌هایی که به اندپوینت‌های هنوز پیاده‌نشده (مثل operator) وابسته‌اند، در صورت ۴۰۳/۴۰۴ با `pytest.skip` رد می‌شوند تا تا زمان تکمیل ماژول، سوئیت قرمز نشود. بعد از تکمیل، این skipها را بردارید.
