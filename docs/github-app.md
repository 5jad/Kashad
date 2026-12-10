# ربط GitHub (GitHub App)

كاشاد تنشئ ريبو خاص لكل مشروع على منظمة GitHub تابعة للمنصة، وتدعو المبرمجين بصلاحية كتابة، وتسحب الصلاحية عند التسليم أو الإلغاء، وتعرض نشاط الريبو (commits وPRs) بمساحة العمل.

بدون هالإعدادات، المنصة تشتغل عادي: الإدارة تربط الريبو يدوياً من مساحة العمل، والمبرمج يسلّم برابط الـ PR.

## 1. منظمة GitHub

سوّي منظمة خاصة بالمنصة (مثلاً `kashad-projects`). الخطة المجانية تكفي للبداية.
حماية فرع `main` على الريبوهات الخاصة تحتاج خطة Team؛ بالمجانية المنصة تتخطى الحماية وتكمل.

## 2. إنشاء الـ App

من إعدادات المنظمة: **Developer settings ← GitHub Apps ← New GitHub App**

| الحقل | القيمة |
|---|---|
| Homepage URL | رابط الموقع |
| Webhook URL | `https://api.<الدومين>/api/v1/github/webhook` |
| Webhook secret | نص عشوائي طويل (احفظه، تحتاجه بالخطوة 4) |

**الصلاحيات (Repository permissions):**
- Administration: Read & write (إنشاء الريبو والحماية)
- Contents: Read-only
- Pull requests: Read-only
- Metadata: Read-only (إلزامية)

**الصلاحيات (Organization permissions):**
- Members: Read-only

**الأحداث (Subscribe to events):** Push، Pull request، Pull request review.

**Where can this GitHub App be installed?** Only on this account.

## 3. التثبيت والمفتاح

1. من صفحة الـ App: **Generate a private key**. ينزل ملف `.pem`. **لا ترفعه على GitHub ولا تدزه بأي محادثة.**
2. **Install App** على المنظمة، واختار **All repositories**.
3. خذ:
   - **App ID** من صفحة الـ App.
   - **Installation ID** من رابط صفحة التثبيت: `.../settings/installations/<الرقم>`.

## 4. الإعدادات على السيرفر

بملف `infra/.env` على السيرفر فقط:

```
GITHUB_APP_ID=123456
GITHUB_APP_INSTALLATION_ID=78901234
GITHUB_ORG=kashad-projects
GITHUB_WEBHOOK_SECRET=<نفس النص من الخطوة 2>
GITHUB_APP_PRIVATE_KEY=-----BEGIN RSA PRIVATE KEY-----\nMIIE...\n-----END RSA PRIVATE KEY-----
```

المفتاح يتحط بسطر واحد، وكل سطر جديد يصير `\n`. يتحول من الملف بهالأمر (على السيرفر نفسه):

```bash
awk 'NF {sub(/\r/, ""); printf "%s\\n", $0}' kashad-app.private-key.pem
```

اختياري: `GITHUB_TEMPLATE_REPO=kashad-projects/project-template` إذا تريد كل ريبو يبدي من قالب (README، .gitignore، CI).

بعدها: `docker compose -f infra/docker-compose.prod.yml up -d` حتى تنقرى الإعدادات، والـ worker لازم يكون شغال لأن إنشاء الريبو والدعوات تصير بالخلفية.

## كيف يشتغل

| الحدث | الإجراء |
|---|---|
| المشروع يصير قيد التنفيذ (اكتمل الفريق) | ريبو خاص `kashad-<رقم>-<اسم>` + حماية main + دعوة المبرمجين (حسب اسم GitHub بملفهم) |
| تسليم المشروع أو إلغاؤه | سحب صلاحية المبرمجين وإلغاء الدعوات المعلّقة |
| push / pull request / review | يظهر بنشاط المشروع، ويرتبط بالتاسك إذا اسم الفرع `task/<رقم>-...` |

المبرمج اللي ما حاط اسم GitHub بملفه ما توصله دعوة؛ يظهر بلوحة Django Admin بـ **Repo access** مع السبب.

## الأمان

- كل webhook يتحقق من التوقيع (`X-Hub-Signature-256`). بدون `GITHUB_WEBHOOK_SECRET` كل الطلبات ترفض.
- الأحداث من ريبوهات مو تابعة لمشاريع كاشاد تنهمل.
- الـ App يشتغل بتوكن مؤقت (ساعة) يتجدد تلقائياً، والمفتاح ما ينطبع بأي log.

## تسليم الريبو للعميل (بعد انتهاء الضمان)

- العميل يكتب حساب GitHub مالته (شخصي أو منظمة) بصفحة الجهة. بعد ما ينغلق المشروع، المنصة تسحب وصول المبرمجين وتنقل ملكية الريبو لهذا الحساب.
- إذا الحساب شخصي، GitHub يرسل للعميل إيميل حتى يوافق على النقل.
- إذا الحساب منظمة، النقل ينجح فقط إذا عند التطبيق صلاحية إنشاء ريبو بيها. غير هيج يطلع خطأ، وتكدر الإدارة تنقله يدوياً من إعدادات الريبو (Settings → Transfer).
- إذا العميل ما كتب حساب، الريبو يبقى بمنظمة كاشاد لغاية ما يكتبه. المشاريع التدريبية تتأرشف بدل النقل.
