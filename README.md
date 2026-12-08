# KASHAD (كاشاد)

منصة تربط المبرمجين المبتدئين بمشاريع حقيقية. هذا المستودع يحتوي:

| المجلد | المحتوى |
|---|---|
| `backend/` | Django 5 + Django Ninja + PostgreSQL + Redis + Celery + Channels |
| `frontend/` | Next.js (App Router, TypeScript, Tailwind) يُنشر على Cloudflare Workers عبر OpenNext |
| `infra/` | Docker Compose للتطوير والإنتاج + Cloudflare Tunnel |
| `docs/` | خطوات النشر (التقرير ووثيقة التصميم محفوظة محلياً بـ `docs/private/` وما تنرفع) |

## التشغيل المحلي

**المتطلبات:** Python 3.13 + [uv](https://docs.astral.sh/uv/)، Node 22، Docker (لـ Postgres و Redis).

```bash
# 1) Postgres + Redis
docker compose -f infra/docker-compose.dev.yml up -d

# 2) الباك إند  → http://localhost:8000/api/v1/docs
cd backend
cp .env.example .env
uv sync
uv run python manage.py migrate
uv run python manage.py createsuperuser      # حساب الإدارة (email + full name)
uv run python manage.py seed_assessment_tasks  # تحديات التقييم الأولية
uv run uvicorn config.asgi:application --reload --port 8000

# (اختياري) Celery
uv run celery -A config worker -l info
uv run celery -A config beat -l info

# 3) الفرونت → http://localhost:3000
cd ../frontend
cp .env.example .env.local
npm install
npm run dev
```

## الاختبارات والفحص

```bash
cd backend && uv run pytest && uv run ruff check . && uv run ruff format --check .
cd frontend && npm run lint && npm run typecheck && npm run build
```

نفس الفحوصات تشتغل تلقائياً على GitHub Actions (`.github/workflows/ci.yml`).

## الـ API

كل المسارات تحت `/api/v1/`. الأخطاء بشكل موحد: `{"code", "message", "details"}`.

| Method | Path | الصلاحية |
|---|---|---|
| GET | `/health` | عام |
| GET | `/auth/csrf` | عام: يرجع توكن CSRF |
| POST | `/auth/register` | عام (مبرمج أو صاحب مشروع) |
| POST | `/auth/login` · `/auth/logout` | عام · مسجل |
| GET/PATCH | `/me` | مسجل |
| POST | `/me/password` | مسجل |
| POST | `/me/roles` | مسجل: إضافة دور مبرمج أو صاحب مشروع |
| GET | `/admin/users` | إدارة |
| PATCH | `/admin/users/{id}` | إدارة: تفعيل المراجع أو تعطيل الحساب |
| GET | `/technologies?category=` | عام: كتالوج التقنيات |
| GET/PATCH | `/me/programmer-profile` | مبرمج |
| PUT | `/me/skills` | مبرمج: المهارات المعلنة (حد أقصى 15) |
| GET | `/programmers/{slug}` | عام: الملف العام (بدون إيميل، والمخفي ما يظهر) |
| GET | `/me/assessments/{entry\|git}` | مبرمج: حالة التقييم وسجل المحاولات |
| POST | `/me/assessments` · `/me/assessments/{id}/submit` | مبرمج: بدء وتسليم |
| GET | `/review/assessments?status=` · `/review/assessments/{id}` | مراجع أو إدارة |
| POST | `/review/assessments/{id}/grade` | مراجع أو إدارة (ما يصحح محاولته) |
| GET | `/me/organizations` | مسجل |
| POST · GET/PATCH | `/organizations` · `/organizations/{id}` | صاحب مشروع · عضو/مالك |
| GET/POST · DELETE | `/organizations/{id}/members` · `…/members/{user_id}` | عضو · مالك (أو مغادرة ذاتية) |
| GET · PATCH | `/admin/organizations` · `/admin/organizations/{id}/verification` | إدارة |

**التقييم:** النجاح من 60/100 (`ASSESSMENT_PASS_MARK`)، والإعادة بعد 14 يوم من الرسوب أو انتهاء الوقت (`ASSESSMENT_RETRY_DAYS`). اجتياز تقييم التسجيل يحوّل الحساب إلى نشط، واجتياز Git يفتح المشاريع الجماعية.

**الأدوار:** مبرمج، صاحب مشروع، مراجع (تفعيل من الإدارة فقط)، إدارة (`is_staff`). الحساب الواحد يكدر يحمل أكثر من دور.

## النشر

شوف [`docs/deploy.md`](docs/deploy.md).
