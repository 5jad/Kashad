# KASHAD — وثيقة التصميم التقني (النسخة 1)

مبنية على التقرير الكامل (النسخة 2). تغطي: البنية، موديلات قاعدة البيانات، الـ API، المهام الخلفية، تطبيق الخوارزميات، الفرونت، النشر، الكلفة، وخطة البناء.

---

## 0. القرارات المحسومة بهالوثيقة

| القرار | الاختيار | السبب |
|---|---|---|
| الفرونت | **Next.js (App Router) + TypeScript** | Django Ninja اختيار API-first أصلاً، والهوية البصرية مبنية على مكتبات React (shadcn و Aceternity و Magic UI)، وينرفع على Cloudflare مباشرة |
| العملة | **دينار عراقي + دولار** | كل مبلغ يتخزن ويه عملته، وماكو تحويل داخل نفس المشروع (قسم 4) |
| الاستضافة | **أرخص إعداد يكفي للمرحلة 1 و2**: VPS واحد + Cloudflare | تقدير الكلفة بقسم 12 |
| اللغة | **عربي أولاً، والبنية جاهزة للإنكليزي** | i18n من البداية أرخص من إضافته بعدين |
| التشات | **Django Channels** من المرحلة التقنية الأولى، و**تيليجرام بالاختبار اليدوي** | |

---

## 1. البنية العامة

```
                       ┌──────────────── Cloudflare ────────────────┐
  المستخدم ──HTTPS──▶  │ DNS · WAF · CDN · Turnstile                │
                       │                                            │
                       │  kashad.xxx  ──▶ Workers (Next.js/OpenNext)│
                       │  api.kashad.xxx ─▶ Tunnel ──┐              │
                       │  files.kashad.xxx ─▶ R2     │              │
                       └─────────────────────────────┼──────────────┘
                                                     │
                       ┌──────────── VPS (Docker Compose) ──────────┐
                       │ cloudflared                                │
                       │ api      : Django + Ninja (ASGI/uvicorn)   │
                       │            + Channels (WebSockets)         │
                       │ worker   : Celery                          │
                       │ beat     : Celery beat                     │
                       │ postgres : PostgreSQL 17                   │
                       │ redis    : Redis 7                         │
                       └────────────────────────────────────────────┘
   خدمات خارجية: GitHub App · Anthropic API · Resend · بوابة دفع (المرحلة 2)
```

- **الكوكيز:** session cookie على `.kashad.xxx` (SameSite=Lax, Secure, HttpOnly) حتى الفرونت والـ API يتشاركونها.
- **CSRF:** Django CSRF مفعّل، والفرونت يرسل `X-CSRFToken`.
- **WebSockets:** `wss://api.kashad.xxx/ws/...` عبر نفس الـ Tunnel (Cloudflare يدعم WebSockets).

---

## 2. هيكل المستودع

```
kashad/
├── backend/
│   ├── config/                 # settings (base/dev/prod), asgi, urls, celery
│   ├── apps/
│   │   ├── core/               # موديلات أساسية، Money، audit log، state machine helper
│   │   ├── accounts/           # User، الأدوار، المصادقة
│   │   ├── profiles/           # بروفايل المبرمج والعميل والشركة، المهارات
│   │   ├── assessments/        # تحدي التسجيل وتقييم Git
│   │   ├── catalog/            # Technology، مؤشر الطلب، نسب التشبع، قوائم الانتظار
│   │   ├── projects/           # Project، Application، Assignment
│   │   ├── execution/          # Milestone، Task، Activity (GitHub)
│   │   ├── reviews/            # المراجعة الآلية والبشرية، تدقيق المراجعين
│   │   ├── ratings/            # التقييمات المتبادلة
│   │   ├── progression/        # النقاط، المستويات، الشارات، التخرج
│   │   ├── certificates/       # الشهادات PDF + التحقق
│   │   ├── tracks/             # طلبات المهارات، المسارات، المرشحين
│   │   ├── hiring/             # الطلبات على المبرمجين، التوظيفات، رسوم التوظيف
│   │   ├── payments/           # Escrow، Ledger، المحافظ، الدفعات
│   │   ├── disputes/           # النزاعات
│   │   ├── chat/               # Channels: غرف المشاريع
│   │   ├── notifications/      # داخل المنصة + إيميل
│   │   ├── integrations/       # github، anthropic، email، payment gateways
│   │   └── backoffice/         # endpoints خاصة بالإدارة
│   └── api.py                  # NinjaAPI + تسجيل الـ routers
├── frontend/                   # Next.js
├── infra/
│   ├── docker-compose.yml
│   ├── cloudflared/
│   └── backup/
└── docs/
```

---

## 3. أساسيات مشتركة (core)

### 3.1 الموديل الأساسي
```python
class BaseModel(models.Model):
    id = UUIDField(primary_key=True, default=uuid7)
    created_at = DateTimeField(auto_now_add=True)
    updated_at = DateTimeField(auto_now=True)
    class Meta: abstract = True
```
UUID بدل أرقام متسلسلة حتى ما ينعرف عدد المستخدمين والمشاريع من الروابط.

### 3.2 آلة الحالات (State Machine)
مساعد بسيط بلا مكتبة خارجية:
```python
class StateMachineMixin:
    TRANSITIONS: dict[str, set[str]]       # الحالة → الحالات المسموحة
    def transition(self, to: str, actor, reason: str = ""):
        if to not in self.TRANSITIONS.get(self.status, set()):
            raise InvalidTransition(self.status, to)
        StatusChange.objects.create(obj=self, from_=self.status, to=to,
                                    actor=actor, reason=reason)
        self.status = to
        self.save(update_fields=["status", "updated_at"])
        signals.status_changed.send(...)   # تنبيهات، نقاط، Escrow...
```

### 3.3 سجل التدقيق
`AuditLog`: كل عملية حساسة (مال، اعتماد، تغيير مستوى، كشف بيانات مرشح) تتسجل بالفاعل والوقت والتفاصيل. هذا يخدم قيد صدق الأرقام (قيد 2): كل رقم ينشر يكدر ينرجع لسجلاته.

---

## 4. العملات والمال

### 4.1 القواعد
- **كل مبلغ = (amount: BigInteger بأصغر وحدة) + (currency)**. ماكو Float أبداً.
  - `IQD`: الوحدة = دينار (exponent 0).
  - `USD`: الوحدة = سنت (exponent 2).
- **المشروع الواحد بعملة وحدة** يختارها العميل، وكل تقسيماته بنفس العملة.
- **المحافظ منفصلة لكل عملة.** المبرمج ممكن عنده رصيد دينار ورصيد دولار.
- **ماكو تحويل تلقائي بين العملات.** سعر الصرف يتخزن بس للتقارير والإحصائيات.
- **الإعدادات لكل عملة:** الحد الأدنى لسعر المشروع (لكل صعوبة) و`H` (رسم التوظيف) تتحدد بكل عملة بشكل مستقل.
- **سعر المشروع يحدده العميل**، والمنصة تتحقق بس إنه فوق الحد الأدنى.

```python
class Currency(TextChoices):
    IQD = "IQD"; USD = "USD"

class MoneyField:  # مساعد ينشئ عمودين: <name>_amount, <name>_currency
    ...

class PricingConfig(BaseModel):
    currency = CharField(choices=Currency)
    min_price_beginner = BigIntegerField()        # الحد الأدنى لمشروع مبتدئ
    min_price_intermediate = BigIntegerField()    # الحد الأدنى لمشروع متوسط
    hiring_fee_base = BigIntegerField()           # H
    effective_from = DateTimeField()
```

### 4.2 دفتر الأستاذ (Double-Entry Ledger)
كل حركة مال = مجموعة قيود مجموعها صفر. هذا يمنع ضياع أو تكرار الفلوس، ويخلي أي رصيد قابل للتدقيق.

```python
class LedgerAccount(BaseModel):
    kind = CharField(choices=[
        "client_escrow",        # مبالغ العملاء المحجوزة (لكل مشروع)
        "programmer_wallet",    # محفظة المبرمج
        "reviewer_wallet",      # محفظة المراجع
        "platform_revenue",     # إيرادات المنصة
        "quality_pool",         # صندوق مكافآت الجودة (لكل مشروع)
        "external",             # العالم الخارجي (بوابة دفع/تحويل)
    ])
    owner_user = FK(User, null=True)
    project = FK(Project, null=True)
    currency = CharField(choices=Currency)

class LedgerTransaction(BaseModel):
    kind = CharField()            # deposit, milestone_release, refund, payout, hiring_fee, sale_share...
    reference = GenericFK()       # الـ Milestone أو Hire أو Payout...
    idempotency_key = CharField(unique=True)

class LedgerEntry(BaseModel):
    transaction = FK(LedgerTransaction)
    account = FK(LedgerAccount)
    amount = BigIntegerField()    # موجب = مدين، سالب = دائن
    # قيد: مجموع entries لكل transaction = 0 (يتحقق بالكود + اختبار)
```

### 4.3 تحرير مبلغ Milestone
```
المبلغ = سعر المرحلة
  client_escrow           −المبلغ
  programmer_wallet(s)    +70% × حصة كل مبرمج × معامل جودته
  quality_pool            +(70% − مجموع حصص المبرمجين)   ← الفرق من الجودة
  reviewer_wallet         +10%
  platform_revenue        +20%
```
عند إغلاق المشروع، `quality_pool` يتوزع على مبرمجين نفس المشروع اللي معامل جودتهم ≥ 0.9. وإذا محد استحق، يتوزع على كل الفريق بالتساوي. **ما يروح للمنصة أبداً** (قيد 6).

### 4.4 الدفع الخارجي
- **المرحلة 1–2:** تحويل يدوي موثق. الإدارة تسجل الإيداع والصرف يدوياً مع رقم الوصل وصورته.
- **لاحقاً:** `PaymentGateway` interface، وكل بوابة (زين كاش، FastPay، QiCard، Stripe للدولار برّه العراق) تكون adapter مستقل.

```python
class Payout(BaseModel):          # سحب من محفظة
    user, currency, amount
    method = CharField()           # zaincash, fastpay, qicard, bank, manual
    destination = EncryptedJSONField()
    status = draft → requested → approved → paid | rejected
```

---

## 5. الموديلات الرئيسية

### 5.1 الحسابات والبروفايلات
```python
class User(AbstractUser, BaseModel):
    email = EmailField(unique=True)          # تسجيل الدخول بالإيميل
    phone = CharField(blank=True)
    preferred_language = CharField(default="ar")
    is_programmer = BooleanField(default=False)
    is_client = BooleanField(default=False)
    is_reviewer = BooleanField(default=False)   # تفعيل يدوي من الإدارة
    # is_staff = الإدارة

class ProgrammerProfile(BaseModel):
    user = OneToOne(User)
    public_slug = SlugField(unique=True)
    bio, university, graduation_year, github_username
    level = CharField(choices=["beginner", "experienced", "trusted"])
    status = CharField(choices=["assessment_pending", "active", "waitlisted",
                                "suspended", "alumni"])
    total_points = IntegerField(default=0)       # للمستوى (ما ينقص بالوقت)
    git_assessment_passed = BooleanField(default=False)
    cooldown_until = DateTimeField(null=True)    # منع التقديم بعد اختفاء
    registered_at, graduated_at

class ProgrammerSkill(BaseModel):
    programmer = FK(ProgrammerProfile)
    technology = FK(Technology)
    source = CharField(choices=["assessment", "project", "track", "self"])
    score = FloatField()                         # 0..1

class Organization(BaseModel):                   # عميل فرد أو شركة
    kind = CharField(choices=["individual", "company"])
    name, logo, website, sector
    verified = BooleanField(default=False)
    hire_conversion_rate = FloatField(null=True) # يتحدث تلقائياً
class OrganizationMember(BaseModel):
    organization = FK; user = FK; role = CharField(choices=["owner", "member"])
```

### 5.2 التقنيات والسوق (catalog)
```python
class Technology(BaseModel):
    name, slug, category    # frontend/backend/mobile/data...

class DemandSignal(BaseModel):      # مؤشر الطلب
    technology = FK
    source = CharField(choices=["job_ad", "skill_request", "project"])
    weight = IntegerField()          # عدد المقاعد/الوظائف
    observed_at = DateField()
    note, url

class SaturationSnapshot(BaseModel):  # يُحسب أسبوعياً
    technology = FK
    supply = IntegerField(); demand = IntegerField()
    ratio = FloatField()
    state = CharField(choices=["open", "warning", "waitlist"])
    computed_at

class WaitlistEntry(BaseModel):
    programmer = FK; technology = FK
    priority_score = FloatField(); joined_at
    notified_at = DateTimeField(null=True)
```

### 5.3 التقييم عند التسجيل
```python
class Assessment(BaseModel):
    programmer = FK
    kind = CharField(choices=["entry", "git"])
    provider = CharField()          # internal/hackerrank
    external_id, started_at, submitted_at
    score = FloatField(null=True)
    result_level = CharField(null=True)
    reviewed_by = FK(User, null=True)
```

### 5.4 المشاريع
```python
class Project(BaseModel, StateMachineMixin):
    category = CharField(choices=["training", "free", "paid"])
    origin = CharField(choices=["client", "platform", "track"])
    organization = FK(Organization, null=True)
    track = FK("tracks.Track", null=True)
    title, description, requirements
    technologies = M2M(Technology)
    difficulty = CharField(choices=["beginner", "intermediate"])
    required_level = CharField(choices=LEVELS)   # سقف وأرضية للمدفوع
    mode = CharField(choices=["solo", "team"])
    expected_duration_days = PositiveSmallIntegerField()
    # مال (للمدفوع)
    price_amount = BigIntegerField(null=True)    # يحدده العميل
    currency = CharField(choices=Currency, null=True)
    priority_fee_paid = BooleanField(default=False)
    priority_window_ends_at = DateTimeField(null=True)
    # ملكية وسرية
    confidential = BooleanField(default=False)
    disclaimer_text = TextField(blank=True)      # إلزامي للتدريبي
    github_repo = CharField(blank=True)
    ownership_transferred_at = DateTimeField(null=True)
    warranty_ends_at = DateTimeField(null=True)
    status = CharField(default="draft")

    TRANSITIONS = {
      "draft": {"pending_review"},
      "pending_review": {"changes_requested", "rejected", "awaiting_deposit", "open"},
      "changes_requested": {"pending_review"},
      "awaiting_deposit": {"open", "cancelled"},
      "open": {"selecting", "cancelled"},
      "selecting": {"in_progress", "open"},
      "in_progress": {"final_review", "at_risk", "disputed", "cancelled"},
      "at_risk": {"in_progress", "cancelled"},
      "final_review": {"in_progress", "delivered"},
      "delivered": {"rated", "disputed"},
      "rated": {"warranty"},
      "warranty": {"closed"},
      "disputed": {"in_progress", "delivered", "cancelled"},
    }

class ProjectAttachment(BaseModel): project = FK; file = FileField(R2); kind

class AdminReviewNote(BaseModel):   # ملاحظات "يحتاج تعديل" أو سبب الرفض
    project = FK; author = FK; decision; note

class ProjectSeat(BaseModel):       # مقعد بالمشروع (الفردي = مقعد واحد)
    project = FK
    role_title = CharField()              # "فرونت إند"، "باك إند"، "قائد الفريق"...
    is_lead = BooleanField(default=False)
    technologies = M2M(Technology)
    required_level = CharField(choices=LEVELS)
    weight_percent = PositiveSmallIntegerField()   # مجموع المقاعد = 100
    amount = BigIntegerField(null=True)   # = 70% × السعر × الوزن (للمدفوع)
    description = TextField()             # نطاق شغل المقعد
    status = CharField(choices=["open", "filled", "vacant"])
    # قيود: 1–4 مقاعد أعضاء + مقعد قائد واحد كحد أقصى؛ مجموع الأوزان = 100

class Application(BaseModel):
    project = FK; seat = FK(ProjectSeat); programmer = FK
    motivation = TextField(blank=True)
    status = CharField(choices=["submitted", "shortlisted", "accepted",
                                "rejected", "withdrawn"])
    ranking_score = FloatField(null=True)   # snapshot وقت الفرز
    ranking_breakdown = JSONField()         # للشفافية مع المشرف
    nda_accepted_at = DateTimeField()

class Assignment(BaseModel):        # المبرمج المختار فعلياً
    project = FK; seat = FK(ProjectSeat); programmer = FK
    role = CharField(choices=["member", "lead"])
    status = CharField(choices=["active", "completed", "withdrawn", "replaced"])
    is_backup = BooleanField(default=False)
    joined_at, left_at
    quality_factor = FloatField(null=True)   # يُحسب عند الإغلاق

class ProjectReviewer(BaseModel):
    project = FK; reviewer = FK(User); assigned_at
```

### 5.5 التنفيذ
```python
class Milestone(BaseModel, StateMachineMixin):
    project = FK; order = PositiveSmallIntegerField()
    title, description, due_date
    amount = BigIntegerField(null=True)      # حصة المرحلة من سعر المدفوع
    status = CharField(choices=["pending", "in_progress", "in_review",
                                "approved", "released"])
    approved_by = FK(User, null=True); approved_at

class Task(BaseModel, StateMachineMixin):
    project = FK; milestone = FK
    title, description
    status = CharField(choices=["todo", "in_progress", "in_review", "done"])
    assignees = M2M(ProgrammerProfile)
    priority = CharField(choices=["high", "medium", "low"])
    weight = PositiveSmallIntegerField(choices=[1, 2, 3])
    urgency = CharField(choices=["relaxed", "tight"])          # 7.3
    spec_style = CharField(choices=["detailed", "brief"])      # 7.3
    due_date
    github_branch = CharField(blank=True)
    approved_by = FK(User, null=True)       # إلزامي قبل done

class TaskComment(BaseModel): task = FK; author = FK; body

class GitHubActivity(BaseModel):            # من الـ webhooks
    project = FK; task = FK(null=True)
    kind = CharField(choices=["push", "pull_request", "review"])
    actor_github, title, url, sha, pr_number
    occurred_at
```

### 5.6 المراجعة ورقابة المراجعين
```python
class AIPreReview(BaseModel):
    task = FK(null=True); milestone = FK(null=True)
    pr_url, model, findings = JSONField()
    summary, severity_max
    status = CharField(choices=["pending", "done", "failed"])

class Review(BaseModel):
    target = GenericFK()                     # Task أو Milestone أو المشروع النهائي
    reviewer = FK(User)
    decision = CharField(choices=["approved", "changes_requested"])
    round = PositiveSmallIntegerField()      # رقم الجولة (للـ first-pass)
    comments = TextField()
    rating = PositiveSmallIntegerField(null=True)   # 1–5 تقييم المشرف

class ReviewAudit(BaseModel):                # تدقيق العينة
    review = OneToOne(Review)
    auditor = FK(User)
    agrees = BooleanField()
    notes
    selected_reason = CharField(choices=["new_reviewer", "random_sample"])

class ReviewerStats(BaseModel):
    reviewer = OneToOne(User)
    approvals_count, audited_count, audit_agree_rate
    warranty_misses, avg_client_rating
    quality_score = FloatField()
    audit_rate_override = FloatField(null=True)   # 1.0 للمعلَّق/الجديد
    suspended_at = DateTimeField(null=True)
```

### 5.7 التقييمات
```python
class Rating(BaseModel):
    project = FK
    rater = FK(User); ratee = FK(User)
    direction = CharField(choices=["client_to_programmer",
                                   "programmer_to_client",
                                   "reviewer_to_programmer"])
    quality = PositiveSmallIntegerField()     # 1–5
    timeliness = PositiveSmallIntegerField()  # 1–5
    comment = TextField(blank=True)
    unique_together = (project, rater, ratee, direction)
```

### 5.8 التقدم: النقاط والمستويات والشارات
```python
class PointsEntry(BaseModel):            # سجل غير قابل للتعديل
    programmer = FK
    kind = CharField(choices=["project", "task_share", "collab_bonus",
                              "first_pass_bonus", "review", "review_penalty",
                              "withdrawal_penalty", "disappearance_penalty",
                              "redemption", "manual"])
    points = IntegerField()               # موجب أو سالب
    project = FK(null=True)
    breakdown = JSONField()               # المعادلة بالأرقام (شفافية)
    # total_points على البروفايل = مجموع هذا السجل (يتحدث بإشارة)

class LevelChange(BaseModel):
    programmer = FK; from_level; to_level
    reason = JSONField()                  # الشروط وقت الترقية

class Badge(BaseModel):
    kind = CharField(choices=["track_ready", "hired_via_kashad", "first_pass",
                              "team_player", ...])
    programmer = FK; track = FK(null=True)
    public_id = CharField(unique=True)    # للتحقق العام

class RedemptionItem(BaseModel):  name, cost_points, active
class Redemption(BaseModel):      programmer, item, status
```

### 5.9 الشهادات
```python
class Certificate(BaseModel):
    programmer = FK; project = FK
    kind = CharField(choices=["full", "partial"])
    verification_code = CharField(unique=True)   # يظهر بالشهادة + QR
    public_title = CharField()                   # عام إذا المشروع سري
    technologies = JSONField(); reviewer_rating
    pdf = FileField(R2)
    issued_at; revoked_at = DateTimeField(null=True)
    revoked_reason = TextField(blank=True)
```

### 5.10 المسارات وطلبات المهارات
```python
class SkillRequest(BaseModel, StateMachineMixin):
    organization = FK
    technologies = M2M(Technology)
    role_title, target_level
    expected_hires = PositiveSmallIntegerField()
    timeframe_weeks = PositiveSmallIntegerField()
    scenarios = TextField(blank=True)
    contact_person = FK(User)
    status = CharField(choices=["submitted", "approved", "merged",
                                "rejected", "fulfilled", "closed"])
    track = FK("Track", null=True)

class Track(BaseModel, StateMachineMixin):
    title, description
    technologies = M2M(Technology)
    seats = PositiveSmallIntegerField()        # = مجموع expected_hires × 3
    status = CharField(choices=["designing", "enrolling", "running",
                                "completed", "archived"])
    first_look_until = DateTimeField(null=True)   # +30 يوم بعد الإكمال
class TrackProject(BaseModel):
    track = FK; project = FK; order
class TrackEnrollment(BaseModel):
    track = FK; programmer = FK
    status = CharField(choices=["enrolled", "waitlisted", "completed", "dropped"])
    completed_at
```

### 5.11 الطلبات والتوظيف
```python
class CandidateView(BaseModel):          # كل كشف لمرشح يتسجل
    organization = FK; programmer = FK
    context = CharField(choices=["track", "search", "direct"])
    anonymized = BooleanField()

class EngagementRequest(BaseModel, StateMachineMixin):
    organization = FK; programmer = FK; sent_by = FK(User)
    kind = CharField(choices=["interview", "paid_project", "job_offer"])
    project = FK(null=True); track = FK(null=True)
    message
    status = CharField(choices=["sent", "accepted", "declined", "expired",
                                "withdrawn"])
    expires_at                            # +7 أيام
    responded_at

class Hire(BaseModel, StateMachineMixin):
    organization = FK; programmer = FK
    source = CharField(choices=["track", "project", "direct", "self_reported"])
    track = FK(null=True); engagement = FK(null=True)
    level_at_hire = CharField(choices=LEVELS)
    start_date
    status = CharField(choices=["reported", "confirmed", "fee_due", "fee_paid",
                                "replacement_requested", "replaced", "waived",
                                "disputed"])
    # الرسم
    currency; base_fee; discount_percent; fee_amount
    fee_breakdown = JSONField()           # رقم التوظيف، الخصومات...
    fee_due_at                            # start_date + 30 يوم
    guarantee_ends_at                     # start_date + 60 يوم
    performance_report = FileField(null=True)
```

### 5.12 النزاعات والتشات والتنبيهات
```python
class Dispute(BaseModel, StateMachineMixin):
    project = FK; opened_by = FK(User)
    reason_kind = CharField(choices=["delay", "quality", "rejection",
                                     "reviewer_conflict", "payment", "other"])
    description
    held_amount = BigIntegerField(null=True)
    arbiter = FK(User)                   # المشرف، أو غيره إذا النزاع على المشرف
    status = CharField(choices=["open", "under_review", "resolved"])
    decision, decided_at
class DisputeMessage(BaseModel): dispute, author, body, attachment

class ChatRoom(BaseModel):
    project = FK; kind = CharField(choices=["team", "client", "reviewer"])
class ChatMessage(BaseModel):
    room = FK; author = FK; body; attachment; edited_at

class Notification(BaseModel):
    user = FK; kind; payload = JSONField()
    read_at; emailed_at
```

---

## 6. الـ API (Django Ninja)

**المصطلحات:**
- كل المسارات تحت `/api/v1/`.
- **الصلاحيات:** `pub` عام · `auth` مسجل · `prog` مبرمج · `client` عضو منظمة · `rev` مراجع · `admin` إدارة.
- **الترقيم:** `?page=&page_size=`، والفلاتر عبر `FilterSchema`.
- **الأخطاء:** شكل موحد `{"code": "...", "message": "...", "details": {}}`.

### 6.1 الحسابات والبروفايلات
| Method | Path | صلاحية | الوظيفة |
|---|---|---|---|
| POST | `/auth/register` | pub | إنشاء حساب + Turnstile + اختيار الدور |
| POST | `/auth/login` / `/auth/logout` | pub/auth | session |
| POST | `/auth/verify-email` · `/auth/password/*` | pub | |
| GET | `/me` | auth | المستخدم + أدواره + ملخص |
| PATCH | `/me/programmer-profile` | prog | تعديل البروفايل |
| GET | `/programmers/{slug}` | pub | البروفايل العام |
| POST | `/organizations` · PATCH `/organizations/{id}` | auth | إنشاء أو تعديل منظمة |

### 6.2 التقييم
| Method | Path | صلاحية | الوظيفة |
|---|---|---|---|
| POST | `/assessments/start` | prog | بدء تحدي التسجيل أو Git |
| POST | `/assessments/{id}/submit` | prog | تسليم |
| POST | `/admin/assessments/{id}/grade` | admin/rev | تصحيح يدوي |

### 6.3 المشاريع والتقديم
| Method | Path | صلاحية | الوظيفة |
|---|---|---|---|
| GET | `/projects` | pub | تصفح (فلاتر: tech, difficulty, category, mode) |
| GET | `/projects/{id}` | pub/auth | التفاصيل، أكثر إذا مسجل |
| POST | `/projects` | client | إنشاء مسودة |
| PATCH | `/projects/{id}` | client | تعديل (بحالة draft و changes_requested) |
| POST | `/projects/{id}/submit` | client | إرسال للمراجعة الإدارية |
| POST | `/projects/{id}/attachments` | client | رفع مرفق (presigned URL لـ R2) |
| POST | `/projects/{id}/seats` | rev/admin | تحديد المقاعد وأدوارها وأوزانها (قبل النشر) |
| POST | `/seats/{id}/applications` | prog | تقديم على مقعد + قبول NDA (يمر بالـ validators، قسم 8.2) |
| DELETE | `/applications/{id}` | prog | سحب التقديم |
| GET | `/me/applications` · `/me/projects` | prog | مشاريعي |
| GET | `/projects/{id}/applications` | rev | المتقدمين مرتبين + تفصيل الدرجة |
| POST | `/seats/{id}/select` | rev | اختيار مبرمج للمقعد |
| POST | `/projects/{id}/withdraw` | prog | انسحاب (مع العقوبة إذا بلا عذر) |

### 6.4 التنفيذ
| Method | Path | صلاحية | الوظيفة |
|---|---|---|---|
| GET/POST | `/projects/{id}/milestones` | members | المراحل |
| GET/POST | `/projects/{id}/tasks` | members/rev | التاسكات (الإنشاء للمشرف) |
| POST | `/projects/{id}/tasks/ai-draft` | rev | مسودة تقسيم بالذكاء الاصطناعي |
| PATCH | `/tasks/{id}` | assignee/rev | تحديث الحالة، الفرع، المكلفين |
| POST | `/tasks/{id}/submit` | assignee | → in_review (يطلق المراجعة الآلية) |
| GET/POST | `/tasks/{id}/comments` | members | |
| GET | `/projects/{id}/activity` | members | GitHub Activity Feed |
| POST | `/projects/{id}/deliver` | rev | تسليم للعميل بعد المراجعة النهائية |
| POST | `/tasks/{id}/assistant` | assignee | المساعد التعليمي (streaming) |

### 6.5 المراجعة
| Method | Path | صلاحية | الوظيفة |
|---|---|---|---|
| GET | `/reviews/queue` | rev | طابور المراجعة |
| GET | `/reviews/{target}/ai` | rev | نتيجة المراجعة الآلية |
| POST | `/reviews` | rev | اعتماد أو طلب تعديل + تقييم |
| GET | `/me/reviewer-stats` | rev | درجة جودتي |
| GET/POST | `/admin/audits` | admin | طابور التدقيق بالعينة + الحكم |

### 6.6 التقييم والتقدم والشهادات
| Method | Path | صلاحية | الوظيفة |
|---|---|---|---|
| POST | `/projects/{id}/ratings` | client/prog | تقييم متبادل |
| GET | `/me/points` | prog | السجل + تفصيل كل معادلة |
| GET | `/me/level-progress` | prog | الشروط المتبقية للمستوى التالي |
| GET/POST | `/redemptions` | prog | الكتالوج والصرف |
| GET | `/me/certificates` | prog | |
| GET | `/verify/{code}` | pub | التحقق من شهادة أو شارة |
| GET | `/me/cv?job_url=` | prog | سيرة ذاتية مخصصة (PDF أو JSON) |

### 6.7 المسارات والتوظيف
| Method | Path | صلاحية | الوظيفة |
|---|---|---|---|
| POST | `/skill-requests` | client | طلب مهارة |
| GET | `/me/skill-requests` | client | |
| GET | `/tracks` · `/tracks/{id}` | auth | المسارات المتاحة |
| POST | `/tracks/{id}/enroll` | prog | تسجيل أو قائمة انتظار |
| GET | `/tracks/{id}/candidates` | client (الطالبة) | المرشحين مجهولي الهوية |
| GET | `/candidates?tech=&level=` | client | بحث عام (بعد فترة النظرة الأولى) |
| POST | `/engagements` | client | طلب على مبرمج |
| GET | `/me/engagements` | prog/client | الطلبات الواردة أو الصادرة |
| POST | `/engagements/{id}/accept` · `/decline` | prog | الرد (القبول يكشف البيانات) |
| POST | `/hires` | client/prog | تسجيل توظيف (الشركة أو المبرمج طوعياً) |
| GET | `/me/hires` | client | التوظيفات والرسوم |
| POST | `/hires/{id}/replacement` | client | طلب بديل ضمن الضمان |

### 6.8 المال
| Method | Path | صلاحية | الوظيفة |
|---|---|---|---|
| GET | `/projects/{id}/price-breakdown` | pub | تفصيل السعر: حصة المبرمج/المقعد، المراجعة، المنصة |
| POST | `/projects/price-suggestion` | client | اقتراح سعر عادل بالذكاء الاصطناعي (اختياري) |
| POST | `/projects/{id}/deposit` | client | تعليمات الإيداع أو رفع وصل |
| POST | `/milestones/{id}/approve-release` | client/rev | اعتماد التحرير |
| GET | `/me/wallets` | prog/rev | الأرصدة لكل عملة + المحجوز |
| GET | `/me/ledger` | prog/rev/client | السجل |
| POST | `/me/payouts` | prog/rev | طلب سحب |
| * | `/admin/payments/*` | admin | تأكيد الإيداعات، الدفعات، التحويلات اليدوية |

### 6.9 النزاعات والتنبيهات
| Method | Path | صلاحية | الوظيفة |
|---|---|---|---|
| POST | `/disputes` | members/client | فتح نزاع |
| GET/POST | `/disputes/{id}/messages` | الأطراف + الحَكَم | |
| POST | `/disputes/{id}/decide` | arbiter | الحكم (يحرك الـ Escrow والحالة) |
| GET | `/notifications` · POST `/notifications/read` | auth | |

### 6.10 الإدارة والعامة
| Method | Path | صلاحية | الوظيفة |
|---|---|---|---|
| GET | `/admin/projects/queue` | admin | طابور المشاريع الجديدة |
| POST | `/admin/projects/{id}/decision` | admin | قبول، تعديل، رفض + التحقق من السعر |
| POST | `/admin/projects` | admin | مشروع تدريبي مقترح |
| POST | `/admin/projects/{id}/sale` | admin | تسجيل بيع + توزيع 30% |
| * | `/admin/skill-requests/*` · `/admin/tracks/*` | admin | المسارات |
| GET | `/admin/market/saturation` | admin | نسب التشبع + قوائم الانتظار |
| POST | `/admin/market/signals` | admin | إدخال إعلانات وظائف (مؤشر الطلب) |
| POST | `/admin/users/{id}/reviewer` | admin | تفعيل أو تعليق مراجع |
| GET | `/admin/metrics` | admin | مقاييس قسم 10.2 من السجلات |
| PUT | `/admin/config/pricing` | admin | الحد الأدنى للأسعار و H لكل عملة |
| GET | `/public/stats` | pub | أرقام الرئيسية (**من السجلات فقط**، قيد 2) |
| GET | `/public/sponsors` | pub | الشركاء الداعمين |

### 6.11 Webhooks و WebSockets
- `POST /webhooks/github`: تحقق HMAC، وبعدها Celery يعالج.
- `POST /webhooks/payments/{gateway}`: لاحقاً.
- `ws/projects/{id}/chat/{room}`: Channels، مع تحقق العضوية عند الاتصال.
- `ws/notifications`: تنبيهات لحظية.

---

## 7. المهام الخلفية (Celery)

| المهمة | التوقيت | الوظيفة |
|---|---|---|
| `deadlines.scan` | يومياً 08:00 | تذكير 48 ساعة، تنبيه يوم تأخير، "متعثر" بعد 3 أيام أو 5 بلا commit |
| `market.compute_saturation` | أسبوعياً | نسب التشبع + تحريك قوائم الانتظار + تنبيهات |
| `audits.sample` | عند كل اعتماد | قرار تدقيق (100% للجديد، 20% عشوائي، حد أدنى 10%) |
| `reviewers.recompute_stats` | يومياً | درجة الجودة + التعليق التلقائي |
| `engagements.expire` | كل ساعة | انتهاء الطلبات بعد 7 أيام |
| `hires.fee_due` | يومياً | تحويل لـ fee_due بعد 30 يوم + فاتورة + تذكير |
| `projects.warranty_close` | يومياً | إغلاق بعد 14 يوم ضمان → نقاط + توزيع صندوق الجودة |
| `alumni.check` | يومياً (المرحلة 3) | 18 شهر أو 15 مشروع مدفوع → خريج |
| `projects.no_applicants` | يومياً | مشروع مدفوع بلا متقدمين 7 أيام → اقتراح للعميل يرفع السعر أو يبسّط المتطلبات |
| `priority.window_close` | كل ساعة | فتح مشاريع الأولوية للكل بعد 48 ساعة |
| `github.process_event` | عند الحدث | Activity + ربط PR بالتاسك + إطلاق المراجعة الآلية |
| `ai.pre_review` | عند الحدث | جلب diff الـ PR + Claude + حفظ النتيجة |
| `certificates.render` | عند الإغلاق | PDF (WeasyPrint) → R2 + إيميل |
| `ownership.transfer_repo` | بعد اعتماد العميل | نقل الريبو + سحب صلاحيات المبرمجين |
| `repo.revoke_access` | عند الانسحاب أو الإغلاق | سحب الوصول فوراً |
| `backups.postgres` | يومياً 03:00 | `pg_dump` مشفّر → R2، والاحتفاظ 30 يوم |
| `metrics.snapshot` | يومياً | لقطة المقاييس للوحة الإدارة |

---

## 8. تطبيق الخوارزميات

### 8.1 ترتيب المتقدمين
```python
def rank_application(app) -> tuple[float, dict]:
    p = app.programmer
    window = now() - timedelta(days=180)          # الأداء الحديث فقط
    skills   = skill_match(p, app.project.technologies.all())    # 0..1
    reliable = on_time_rate(p, since=window, default=0.7)        # 0..1
    quality  = avg_reviewer_rating(p, since=window, default=3.5) / 5
    fairness = {0: 1.0, 1: 0.6}.get(completed_projects(p), 0.0)
    score = 0.40*skills + 0.25*reliable + 0.20*quality + 0.15*fairness
    return score, {"skills": skills, "reliability": reliable,
                   "quality": quality, "fairness": fairness}
```
القيم الافتراضية للجدد تمنع ظلمهم لأن ما عندهم تاريخ.

### 8.2 قواعد التقديم (validators قبل حفظ Application)
```python
def can_apply(programmer, seat) -> list[str]:  # يرجع أسباب المنع
    project = seat.project
    errors = []
    if seat.status != "open": errors.append("seat_taken")
    if programmer.status != "active": errors.append("inactive_or_waitlisted")
    if programmer.cooldown_until and programmer.cooldown_until > now():
        errors.append("cooldown")
    if active_assignments(programmer) >= MAX_ACTIVE[programmer.level]:  # 1/2/2
        errors.append("active_limit")
    if level_rank(programmer.level) < level_rank(seat.required_level):
        errors.append("level_too_low")
    if project.category == "paid":
        if programmer.level != seat.required_level:          # سقف المستوى
            errors.append("level_ceiling")
        if completed_projects(programmer) == 0:              # شرط الدخول للمدفوع
            errors.append("needs_one_completed_project")
        if last_project_was_priority(programmer) and project.priority_fee_paid:
            errors.append("consecutive_priority")
        if programmer.status == "alumni": errors.append("alumni")
    if project.seats.count() > 1 and not (programmer.git_assessment_passed
                                       or programmer.level != "beginner"):
        errors.append("git_required")
    if project_saturated_for(programmer, seat): errors.append("waitlist")
    if project.priority_window_ends_at and now() < project.priority_window_ends_at:
        if not in_top_30_percent(programmer, project): errors.append("priority_window")
    return errors
```
**قيود الاختيار** (عند `/select`):
- المشرف يختار مبرمج واحد لكل مقعد. المشروع يبدي لما كل المقاعد تتعبى.
- المشروع التعاوني المدفوع لازم بيه عضو واحد على الأقل بمستوى أقل من القائد.
- بمشاريع الأولوية التعاونية، مقعد واحد لمبرمج عنده مشروع واحد أو أقل.

**قيد على مستوى المنصة:** مشاريع الأولوية المفتوحة ≤ 30%. إذا وصلت الحد، المشروع الجديد يتأجل بطابور.

### 8.3 النقاط عند إغلاق المشروع
```python
def project_points(project, assignment) -> dict:
    base = {"beginner": 100, "intermediate": 200}[project.difficulty]
    late = days_late(assignment)
    time_f = 1.0 if late <= 0 else 0.8 if late <= 3 else 0.5
    quality_f = (0.6*reviewer_rating(assignment) + 0.4*client_rating(assignment)) / 5
    pts = base * time_f * quality_f
    if project.mode == "team":
        pts = pts * task_weight_share(assignment) * 1.10    # + مكافأة تعاون
    if first_pass(assignment): pts *= 1.20
    return {"points": round(pts), "base": base, "time": time_f,
            "quality": quality_f, ...}                       # يتخزن بـ breakdown
```
**بالمشاريع التدريبية والمجانية** (ماكو تقييم عميل)، معامل الجودة = تقييم المشرف ÷ 5.

### 8.4 فحص المستوى (بعد كل PointsEntry)
```python
LEVEL_RULES = {
  "experienced": dict(points=300, projects=2, avg=3.5),
  "trusted": dict(points=1000, projects=5, team_projects=1, avg=4.0, lost_disputes=0),
}
```
- الترقية تلقائية للمتمرس.
- للموثوق: الترقية تلقائية، بس صلاحية المراجعة تحتاج تفعيل يدوي من الإدارة.
- ماكو نزول بالمستوى.

### 8.5 نسبة التشبع
```python
supply = programmers(status="active", skill=tech, not_at_active_limit=True).count()
demand = (open_seats(tech, last_days=60)
          + track_seats(tech, last_days=60))
ratio = supply / max(demand, 1)
state = "open" if ratio <= 3 else "warning" if ratio <= 5 else "waitlist"
```
- **يُطبَّق** فقط إذا عدد المبرمجين المسجلين ≥ 50 (إعداد قابل للتغيير).
- **الطلب للحساب** يجي من المشاريع والمسارات. أما `DemandSignal` (إعلانات الوظائف)، فتأثر على **ترتيب المشاريع الجديدة واقتراح التقنيات** للمنتظرين، مو على الحساب مباشرة.

### 8.6 ترتيب المرشحين للشركة
```python
score = (0.35*tech_match + 0.25*quality + 0.20*reliability
         + 0.10*team_experience + 0.10*level_norm)
```
- النتيجة مجهولة الهوية (رمز مثل "مرشح #A7").
- كل عرض يتسجل بـ `CandidateView`.
- البيانات تنكشف فقط بعد `accept`.

### 8.7 رسم التوظيف
```python
def hiring_fee(org, level, currency, from_own_track) -> dict:
    H = pricing(currency).hiring_fee_base
    base = H * {"beginner": 1.0, "experienced": 1.5, "trusted": 2.0}[level]
    n = hires_last_12_months(org) + 1
    disc = 0 if n == 1 else 15 if n == 2 else 25 if n <= 5 else 35
    if from_own_track: disc += 10
    disc = min(disc, 40)
    return {"base": base, "discount": disc, "fee": base * (100 - disc) // 100}
```

### 8.8 تقسيم مبلغ المرحلة
```python
def split_milestone(m):
    A = m.amount
    team = A * 70 // 100
    shares = {}
    for seat in m.project.seats.all():
        seat_amount = team * seat.weight_percent // 100
        # إذا انستبدل مبرمج: يتقسم حسب التاسكات المعتمدة لكل واحد بهالمقعد
        for a, part in seat_split_by_approved_tasks(seat, m).items():
            shares[a] = seat_amount * part * a.quality_factor
    pool = team - sum(shares.values())                # → quality_pool
    reviewer = A * 10 // 100
    platform = A - team - reviewer                    # 20% + بواقي التقريب
```
**التقريب:** كل القسمة integer بأصغر وحدة، وبواقي التقريب تروح لصندوق الجودة، مو للمنصة.

---

## 9. التكاملات

### 9.1 GitHub App (على منظمة KASHAD)
| الحدث | الإجراء |
|---|---|
| قبول المشروع | إنشاء ريبو خاص من قالب + حماية الفرع الرئيسي (PR إلزامي + مراجعة) |
| اختيار المبرمج | دعوة بصلاحية `write` |
| إغلاق أو انسحاب | سحب الصلاحية فوراً |
| اعتماد العميل | نقل الملكية (`transfer`) لحساب العميل، أو أرشفة للتدريبي |

**الـ webhooks:** `push` و`pull_request` و`pull_request_review`. ربط PR بالتاسك عبر اسم الفرع (`task/<short-id>-...`) أو وسم بالعنوان.

**الصلاحيات المطلوبة للـ App:** Administration (لإنشاء الريبو ونقله)، Contents (read)، Pull requests (read/write)، Members.

### 9.2 Anthropic API
| الاستخدام | الموديل المقترح |
|---|---|
| المراجعة الآلية المسبقة، مسودة التاسكات، مخطط المسارات | `claude-sonnet-5-5` |
| تصنيف الصعوبة، اقتراح سعر عادل، مطابقة السيرة الذاتية | `claude-haiku-5-5` |
| المساعد التعليمي | `claude-haiku-5-5`، مع برومبت يمنع إعطاء الحل الكامل |

**الضوابط:**
- الـ diff ينرسل بدون ملفات `.env` أو أسرار (فلتر قبل الإرسال).
- مخرجات منظمة (JSON schema).
- حد استخدام لكل مستخدم باليوم للمساعد.
- تسجيل الكلفة لكل طلب.

### 9.3 R2 (عبر django-storages)
- Bucket خاص للمرفقات والشهادات، مع روابط موقّعة مؤقتة.
- Bucket عام (`files.kashad.xxx`) لصور البروفايل والشعارات بس.

### 9.4 الإيميل
Resend: تفعيل الحساب، استعادة كلمة المرور، ملخص يومي للتنبيهات، الشهادات، الفواتير.

---

## 10. الفرونت (Next.js)

### 10.1 الأساس
- **Next.js App Router + TypeScript + Tailwind + shadcn/ui** (RTL عبر `dir="rtl"`).
- Aceternity و Magic UI للصفحات العامة بس، والصفحات الداخلية تبقى خفيفة وسريعة.
- **i18n:** `next-intl` بمسارات `/ar/...` و`/en/...`. العربي افتراضي، والإنكليزي يتفعل لاحقاً.
- **الخطوط:** Space Grotesk و IBM Plex Sans Arabic عبر `next/font`.
- **الوضع الليلي والنهاري:** CSS variables من جدول الألوان.
- **جلب البيانات:**
  - Server Components للصفحات العامة.
  - TanStack Query للوحات التفاعلية.
  - أنواع TypeScript تتولد تلقائياً من OpenAPI مال Ninja (`openapi-typescript`).
- **النشر:** Cloudflare Workers عبر `@opennextjs/cloudflare`.

### 10.2 خريطة المسارات
```
/                                   الرئيسية
/how-it-works                       كيف تعمل (تبويبات: مبرمج/عميل/شركة)
/projects  /projects/[id]           التصفح العام + التفاصيل
/p/[slug]                           البروفايل العام للمبرمج
/verify/[code]                      التحقق من شهادة أو شارة
/sponsors  /terms  /privacy  /contact
/login  /register  /onboarding      (اختيار الدور → التقييم أو المنظمة)

/dashboard                          يتغير حسب الدور
/assessment                         تحدي التسجيل
/me/projects                        مشاريعي
/me/projects/[id]                   صفحة التنفيذ (فردي أو تعاوني بتبويبات:
                                    المراحل · التاسكات · النشاط · التشات · المساعد)
/tracks  /tracks/[id]               المسارات
/me/requests                        الطلبات الواردة
/me/wallet                          المحفظة (تبويب لكل عملة)
/me/certificates  /me/points  /me/cv  /me/settings
/disputes/[id]

/org                                لوحة المنظمة
/org/projects/new                   إضافة مشروع (معالج خطوات)
/org/projects/[id]                  المتابعة + اعتماد المراحل + التقييم
/org/skill-requests/new  /org/tracks/[id]
/org/candidates                     المرشحين
/org/requests  /org/hires

/review                             طابور المراجعة
/review/projects/[id]/applicants    فرز المتقدمين
/review/[targetType]/[id]           صفحة المراجعة
/review/me                          درجة جودتي

/admin/...                          الطوابير، المسارات، المدفوعات، التدقيق،
                                    السوق، المستخدمين، الإعدادات، المقاييس
```

**ملاحظة:** لوحة الإدارة بالبداية ممكن تكون **Django Admin** محسّن (django-unfold) بدل صفحات Next.js، وهذا يوفر أسابيع. ننقلها للفرونت لاحقاً إذا احتجنا.

---

## 11. النشر والتشغيل

### 11.1 Docker Compose (VPS)
```yaml
services:
  api:     # uvicorn config.asgi:application --workers 2
  worker:  # celery -A config worker -c 2
  beat:    # celery -A config beat
  postgres:
    image: postgres:17
    volumes: [pgdata:/var/lib/postgresql/data]
  redis:
    image: redis:7
    command: ["redis-server", "--appendonly", "yes"]
  cloudflared:  # tunnel → api:8000
```

### 11.2 البيئات
- **dev:** Docker Compose محلي.
- **staging:** نفس الـ VPS بقاعدة بيانات منفصلة، أو VPS صغير ثاني لاحقاً.
- **prod.**

### 11.3 CI/CD (GitHub Actions)
1. اختبارات (pytest) + lint (ruff) + فحص الـ migrations.
2. بناء الصورة → GHCR.
3. نشر: SSH للـ VPS → `docker compose pull && up -d` + `migrate`.
4. الفرونت: `wrangler deploy`.

### 11.4 المراقبة
- Sentry (خطة مجانية) للأخطاء.
- Uptime check عبر Cloudflare أو خدمة مجانية.
- لوحة Flower لـ Celery خلف Cloudflare Access.

### 11.5 الأمان
- Cloudflare Access على `/admin` و Flower.
- `django-axes` لمحاولات الدخول.
- تشفير حقول الدفع (`destination`).
- لا أسرار بالريبو (`.env` عبر secrets بالسيرفر).
- النسخ الاحتياطية مشفرة، مع **تجربة استرجاع شهرية**.

---

## 12. الكلفة التقديرية (المرحلة 1–2)

**الأرقام تقريبية**، والأسعار تتغير، فتأكد منها وقت الشراء.

| البند | الكلفة الشهرية التقريبية |
|---|---|
| VPS (4 vCPU / 8GB RAM)، مثل Hetzner | 8–15 دولار |
| Cloudflare Workers (خطة مدفوعة، لأن Next.js غالباً يتعدى حجم الخطة المجانية) | 5 دولار |
| Cloudflare DNS + WAF + Tunnel + Turnstile | مجاني |
| R2 (أول 10GB مجاني) | 0–2 دولار |
| Resend (الخطة المجانية تكفي البداية) | 0 |
| GitHub Organization (Free، ريبوهات خاصة) | 0 |
| Sentry (مجاني) | 0 |
| Anthropic API (حسب الاستخدام، عشرات المراجعات يومياً) | 10–40 دولار |
| الدومين | ~1–2 دولار (بالسنة 12–20) |
| **المجموع** | **~25–65 دولار شهرياً** |

- **أكبر بند متغير** هو الذكاء الاصطناعي، وممكن تأجيله أو تحديده بسقف شهري.
- **بالاختبار اليدوي الكلفة صفر تقريباً:** تيليجرام + Google Sheets.

---

## 13. خطة البناء (بعد نجاح الاختبار اليدوي)

| السبرنت (أسبوعين) | المحتوى |
|---|---|
| **0** | الهيكل، Docker، CI، Auth، الأدوار، Cloudflare Tunnel، النشر الأول |
| **1** | البروفايلات، المنظمات، التقنيات، التقييم عند التسجيل (يدوي التصحيح) |
| **2** | المشاريع: الإنشاء، الطابور الإداري، التصفح، التقديم، الترتيب، الاختيار |
| **3** | التنفيذ الفردي: المراحل، GitHub App (ريبو + صلاحيات + Activity)، المراجعة البشرية |
| **4** | التقييمات، النقاط، المستويات، الشهادات PDF + التحقق، البروفايل العام |
| **5** | التنبيهات، الإيميل، كشف التأخر، التشات (Channels)، **إطلاق MVP** |
| 6 | التدقيق بالعينة + إحصائيات المراجعين، النزاعات، المقاييس الإدارية |
| 7 | المسار التعاوني: Task Board، الأوزان، تشات الفريق، الاحتياط |
| 8 | الذكاء الاصطناعي: المراجعة المسبقة، مسودة التاسكات، المساعد |
| 9 | المسارات وطلبات المهارات، المرشحين، الطلبات على المبرمجين، التوظيف |
| 10–11 | **المرحلة 2:** المال: Ledger، Escrow، المحافظ، التسعير، رسم الأولوية، الدفعات اليدوية |
| 12+ | العرض والطلب الآلي، السيرة الذاتية المخصصة، الشارات، بوابات الدفع، الإنكليزي |

**الـ MVP (نهاية السبرنت 5، ~3 أشهر لمطور واحد):** دورة كاملة لمشروع فردي مجاني أو تدريبي، من النشر للشهادة.

---

## 14. الاختبارات الإلزامية

1. **الدفتر:** كل transaction مجموعها صفر، والأرصدة = مجموع القيود، ولا رصيد محفظة سالب.
2. **آلات الحالات:** كل انتقال غير مسموح يرفض.
3. **قواعد التقديم (8.2):** حالة اختبار لكل سبب منع.
4. **معادلات النقاط والرسوم والتقسيم:** أمثلة التقرير بالأرقام كاختبارات (مثل 211 نقطة، و3.9H).
5. **الصلاحيات:** مبرمج ما يشوف مشروع مو إله، وشركة ما تشوف بيانات مرشح قبل القبول.
6. **التقريب:** بواقي القسمة ما تروح للمنصة أبداً.
