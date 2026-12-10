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
| GET | `/projects?category=&difficulty=&mode=&tech=&q=` | عام: المشاريع المفتوحة |
| GET | `/projects/{id}` | عام للمنشور، والمسودات لأصحابها والإدارة فقط |
| GET · POST | `/client/projects` · `/projects` | صاحب مشروع (التدريبي للإدارة فقط) |
| PATCH · DELETE | `/projects/{id}` | عضو المنظمة: تعديل بالمسودة أو "يحتاج تعديل"، والحذف للمسودة |
| POST | `/projects/{id}/submit` | عضو المنظمة: إرسال لمراجعة الإدارة |
| POST · DELETE | `/seats/{id}/applications` · `/applications/{id}` | مبرمج: تقديم (حسب قواعد التقديم) وسحب |
| GET | `/me/applications` · `/me/assignments` | مبرمج |
| GET | `/review/projects` · `/review/projects/{id}/applications` | المراجع المعيّن أو الإدارة: المتقدمين مرتبين |
| POST | `/review/applications/{id}/select` · `…/reject` | المراجع المعيّن أو الإدارة |
| GET · PUT · POST | `/admin/projects?status=` · `/admin/projects/{id}/seats` · `/admin/projects/{id}/decision` | إدارة |
| GET | `/admin/reviewers` | إدارة |
| GET | `/projects/{id}/workspace` · `/projects/{id}/activity` | فريق المشروع والمشرف والعميل (العميل ما يشوف النشاط) |
| POST | `/projects/{id}/milestones` · `/projects/{id}/tasks` | المشرف المعيّن أو الإدارة |
| GET · PATCH | `/tasks/{id}` | الفريق (المبرمج يعدّل الفرع فقط) |
| POST | `/tasks/{id}/start` · `/tasks/{id}/submit` · `/tasks/{id}/comments` | المبرمج المكلّف (التعليقات للفريق والمشرف) |
| GET | `/review/queue` | المشرف: التاسكات والمراحل بانتظار المراجعة |
| POST | `/review/tasks/{id}` · `/review/milestones/{id}` · `/review/projects/{id}/deliver` | المشرف المعيّن أو الإدارة |
| PUT | `/review/projects/{id}/repo` | إدارة: ربط ريبو يدوياً |
| POST | `/github/webhook` | GitHub فقط (توقيع HMAC إلزامي) |
| GET | `/projects/{id}/closing` | الفريق والمشرف والعميل: حالة الاستلام والضمان والشهادة |
| POST | `/projects/{id}/accept` | العميل: استلام المشروع وتقييم الفريق (الجودة + الالتزام) |
| POST | `/projects/{id}/rate-client` | المبرمج: تقييم العميل مرة وحدة |
| GET | `/me/progress` | المبرمج: المستوى، شروط المستوى الجاي، سجل النقاط مع تفصيل الحساب، الشهادات |
| GET | `/verify/{code}` | عام: التحقق من شهادة (`KSH-XXXX-XXXX`) |
| POST | `/auth/verify-email/send` · `/auth/verify-email` | تأكيد الإيميل برابط موقّع (48 ساعة) |
| POST | `/auth/password-reset` · `/auth/password-reset/confirm` | استعادة كلمة المرور (نفس الرد لأي إيميل، ورابط لمرة وحدة) |
| GET · POST | `/notifications` · `/notifications/read` | تنبيهات المستخدم |
| GET · POST | `/projects/{id}/chat` · `/projects/{id}/chat/{team\|client}` | محادثة المشروع (العميل يشوف غرفة «ويا العميل» بس) |
| POST | `/review/projects/{id}/resume` | المشرف: إرجاع مشروع متعثر للتنفيذ |
| POST | `/projects/{id}/disputes` | أطراف المشروع: فتح نزاع (الشغل يتوقف لحد الحكم) |
| GET · POST | `/disputes` · `/disputes/{id}` · `/disputes/{id}/messages` · `/disputes/{id}/decide` | الأطراف تشوف وترد، والحكم للمشرف أو الإدارة |
| GET · POST | `/admin/audits` · `/admin/audits/{id}` | إدارة: طابور تدقيق الاعتمادات بالعينة والحكم عليها |
| GET | `/admin/reviewers/quality` · `/admin/metrics` | إدارة: جودة المراجعين ومقاييس المنصة (من السجلات فقط) |
| GET | `/me/reviewer-stats` | المراجع: درجة جودتي ونتائج التدقيق |
| GET | `/projects/{id}/team` | الفريق: المقاعد، حصة كل عضو من الشغل المنجز مقابل وزن مقعده |
| POST | `/tasks/{id}/claim` · `/projects/{id}/withdraw` | عضو الفريق: ياخذ تاسك بلا مكلّف من اللوحة، أو ينسحب |
| POST | `/review/assignments/{id}/remove` · `/review/assignments/{id}/excuse` | المشرف: إبعاد عضو من مقعده، أو قبول عذر المنسحب |
| GET · POST | `/review/seats/{id}/backups` · `/review/seats/{id}/reopen` | المشرف: الاحتياط لمقعد شاغر، أو فتحه للتقديم |
| GET · POST | `/tasks/{id}/ai-reviews` · `/tasks/{id}/ai-reviews/retry` | المراجعة الآلية المسبقة للـ PR (للمبرمج والمشرف) |
| POST | `/projects/{id}/tasks/ai-draft` | المشرف أو القائد: مسودة تاسكات لمرحلة (ما تنحفظ إلا تختار منها) |
| POST · GET | `/skill-requests` · `/me/skill-requests` | الشركة: طلب مهارة ومتابعته |
| GET · POST | `/tracks` · `/tracks/{id}` · `/tracks/{id}/enroll` · `/drop` | المسارات والتسجيل (أو قائمة الانتظار) |
| GET | `/tracks/{id}/candidates` · `/candidates?tech=&level=` | الشركة: مرشحين بدون أسماء |
| POST · GET | `/engagements` · `/me/engagements` · `/engagements/{id}/accept` · `/decline` · `/withdraw` | طلبات التواصل ويا المبرمجين |
| POST · GET | `/hires` · `/me/hires` · `/hires/{id}/confirm` · `/dispute` · `/replacement` | تسجيل التوظيف ورسمه والضمان |
| · | `/admin/skill-requests` · `/admin/tracks` · `/admin/hires` | الإدارة: قبول الطلبات، بناء المسارات، متابعة الرسوم |
| GET · POST | `/tasks/{id}/assistant` | المكلّف: المساعد التعليمي (الجواب يوصل stream) |
| WS | `/ws/notifications/` · `/ws/projects/{id}/chat/{room}/` | تحديثات لحظية (الإرسال عبر REST) |

**التنبيهات والإيميل:** كل حدث مهم (القبول، تاسك جديد، طلب مراجعة، التسليم، الشهادة، التعثر) يوصل تنبيه لحظي بالجرس. الأحداث المهمة توصل إيميل فوراً، والباقي يجي بملخص يومي. الإيميل عبر Resend (`RESEND_API_KEY`)، وبدونه ينطبع بالكونسول. فحص يومي يذكّر قبل الموعد بيومين، وينبه على أول يوم تأخير، ويحوّل المشروع لـ«متعثر» بعد 3 أيام تأخير أو 5 أيام بلا نشاط.

**رقابة المراجعين:** أول 5 اعتمادات لكل مراجع تتدقق كلها، بعدها 20% عشوائياً، والنسبة ما تنزل تحت 10%. درجة الجودة (0–100) تنحسب من موافقة التدقيق (60%)، وتقييم العملاء (25%)، والنزاعات اللي خسرها (15%). إذا نزلت تحت `REVIEWER_QUALITY_MIN` (70) بعد 5 تدقيقات، المراجع يصير تحت تدقيق كامل وما ينسند إله مشروع جديد، ويرجع طبيعي عند 75. المشرف ما يختار نفسه ولا زميل اشتغل وياه خلال آخر 3 أشهر.

**النزاعات:** أي طرف يفتح نزاع، والشغل يتوقف. الحكم للمشرف، وإذا الخلاف عليه أو هو فاتحه، الحكم للإدارة. الحكم ملزم: يرجّع المشروع للتنفيذ، أو يقبل التسليم (يبدأ الضمان)، أو يرجّعه للضمان (والوقت المتوقف ينضاف)، أو يلغيه. النزاع اللي يخسره الفريق يمنع مستوى «موثوق».

**المشاريع التعاونية:** قائد الفريق ينشئ التاسكات ويوزعها مثل المشرف، بس وزن التاسك (اللي يحدد حصة النقاط) يحدده المشرف وحده. لوحة التاسكات بأربع أعمدة، وأي عضو ياخذ تاسك ما عنده مكلّف. لوحة الفريق تبين حصة كل عضو من الشغل المنجز مقابل وزن مقعده، وتنبه المشرف إذا ابتعدت أكثر من 25 نقطة. الانسحاب عليه خصم 30 نقطة وانتظار 7 أيام (المشرف يكدر يقبل العذر ويرجعهن)، والإبعاد للانقطاع عليه خصم 50 وانتظار 30 يوم. بالحالتين المقعد يصير شاغر، والتاسكات غير المنجزة ترجع للوحة، والشغل المنجز يبقى محسوب لصاحبه، والوصول للريبو ينسحب. المشرف يختار احتياط من متقدمي الجولة الأولى، أو يفتح المقعد للتقديم فيرجع المشروع يظهر بالتصفح. الاحتياط يورث موعد المشروع الأصلي، واللي طلع من مشروع ما يرجع إله.

**المسارات والتوظيف:**
1. الشركة تطلب مهارة، والإدارة تقبلها وتبني مسار (مشاريع تدريبية أو مجانية). مقاعد المسار = عدد التوظيفات × 3، والزايد يروح لقائمة انتظار.
2. مشاريع المسار للمسجلين بيه بس، واللي يكمل كل مشاريعه يكمل المسار.
3. الشركات اللي طلبت المسار تشوف خريجيه أول 30 يوم قبل غيرها. تشوفهم بدون أسماء (رمز مختلف لكل شركة)، وكل عرض يتسجل.
4. طلب التواصل يحتاج منظمة موثّقة وينتهي بعد 7 أيام. بيانات المبرمج ما تنكشف إلا إذا قبل.
5. رسم التوظيف حسب التصميم (8.7)، وأساسه `hiring_fee_base` بإعدادات التسعير لكل عملة. يستحق بعد 30 يوم، والضمان 60 يوم.
6. تحصيل الرسم نفسه يجي ويا سبرنت المال؛ هسه الإدارة تأشره مدفوع يدوياً.

**الذكاء الاصطناعي (اختياري):** يشتغل بس إذا انحط `ANTHROPIC_API_KEY` بملف `.env` على السيرفر، وبدونه كل شي يشتغل عادي والأزرار ما تطلع. ثلاث استخدامات، وكلها استشارية والقرار يبقى للبشر:
- **المراجعة المسبقة** (`claude-sonnet-5-5`): لما ينسلّم تاسك، Celery يجيب الـ diff من ريبو المشروع بس، ويشيل منه ملفات الأسرار (`.env` والمفاتيح) والقيم اللي تشبه الأسرار، ويرجع ملخص وملاحظات مرتبة حسب الخطورة.
- **مسودة التاسكات:** للمشرف والقائد.
- **المساعد التعليمي** (`claude-haiku-5-5`): يشرح ويعطي تلميحات وما يكتب الحل، وإله حد يومي `AI_ASSISTANT_DAILY_LIMIT` (30).

كل طلب تنسجل كلفته، وتطلع بصفحة المقاييس. للتطوير المحلي بدون مفتاح: `AI_FAKE=1` ويا `DEBUG` يشغّل ردود وهمية.

**بعد التسليم:** العميل يستلم ويقيّم، وإذا ما رد خلال `ACCEPT_DAYS` (7 أيام) يُعتبر مستلَم. بعدها فترة ضمان `WARRANTY_DAYS` (14 يوم) يبقى بيها وصول الفريق للريبو حتى يصلّحون الأخطاء. عند الإغلاق تنحسب النقاط (الأساس × الوقت × الجودة × الحصة × مكافأة الفريق × مكافأة أول مرة)، وتطلع شهادة لكل مبرمج برمز تحقق وQR، ويترقى المستوى إذا تحققت الشروط (ما ينزل أبداً). بعدها ينسحب وصول الفريق وتنتقل ملكية الريبو لحساب GitHub مال العميل (أو يتأرشف للمشاريع التدريبية). المشاريع التدريبية تنغلق مباشرة بعد التسليم. المهمتين تشتغلن كل ساعة عبر Celery beat. الشهادة صفحة ويب تنطبع PDF من المتصفح، وتكدر الإدارة تلغيها من لوحة Django.

**التقييم:** النجاح من 60/100 (`ASSESSMENT_PASS_MARK`)، والإعادة بعد 14 يوم من الرسوب أو انتهاء الوقت (`ASSESSMENT_RETRY_DAYS`). اجتياز تقييم التسجيل يحوّل الحساب إلى نشط، واجتياز Git يفتح المشاريع الجماعية.

**الأدوار:** مبرمج، صاحب مشروع، مراجع (تفعيل من الإدارة فقط)، إدارة (`is_staff`). الحساب الواحد يكدر يحمل أكثر من دور.

## النشر

شوف [`docs/deploy.md`](docs/deploy.md).

**المشاريع:** العميل يكتب مسودة ← يرسلها للمراجعة ← الإدارة تحدد المقاعد وأوزانها وتعيّن مراجع وتوافق (أو تطلب تعديل أو ترفض) ← المشروع ينشر ← المبرمجين يقدمون ← المراجع يشوفهم مرتبين ويختار واحد لكل مقعد ← لما تكتمل المقاعد يصير المشروع قيد التنفيذ.
السعر يتقسم 70% للمبرمجين (حسب وزن كل مقعد) و10% للمراجع و20% للمنصة، بقسمة صحيحة وبواقي التقريب ما تروح للمنصة. المشروع المدفوع يوقف عند "بانتظار الإيداع" لحد ما تنفتح مرحلة المال. الحد الأدنى للسعر (لكل عملة وصعوبة) يتحدد من لوحة Django Admin بـ `PricingConfig`.

**التنفيذ:** لما يكتمل الفريق، المشرف يقسم المشروع لمراحل وتاسكات. المبرمج يبدأ التاسك، يشتغل على فرع `task/<رقم>-...`، يفتح PR ويسلّمه. المشرف يعتمد (مع تقييم 1–5) أو يطلب تعديل. لما تخلص تاسكات المرحلة، المشرف يعتمد المرحلة، وبعد كل المراحل يسلّم المشروع. ربط GitHub موضح بـ [docs/github-app.md](docs/github-app.md).
