# النشر: VPS + Cloudflare

```
kashad.example        → Cloudflare Workers (frontend, OpenNext)
api.kashad.example    → Cloudflare Tunnel → VPS (Docker Compose: api, worker, beat, postgres, redis)
```

## 1. Cloudflare (مرة وحدة)

1. أضف الدومين لـ Cloudflare وغيّر الـ nameservers.
2. **SSL/TLS:** الوضع `Full (strict)`، وفعّل **Always Use HTTPS** و **HSTS**.
3. **Zero Trust → Networks → Tunnels → Create tunnel** (نوع Cloudflared):
   - انسخ الـ token → `CLOUDFLARE_TUNNEL_TOKEN` بملف `infra/.env`.
   - Public hostname: `api.kashad.example` → Service `http://api:8000`.
4. **Zero Trust → Access:** احمِ `api.kashad.example/admin*` (إيميلات الإدارة فقط).
5. **Turnstile:** أنشئ widget للدومين. الـ secret → `TURNSTILE_SECRET_KEY` (لا تفعّله قبل ما الفرونت يرسل التوكن، السبرنت 1).
6. **R2 (اختياري الآن):** bucket خاص + API token → متغيرات `R2_*`.

## 2. الـ VPS

```bash
# Ubuntu 24.04, 4 vCPU / 8GB
curl -fsSL https://get.docker.com | sh
git clone <repo> kashad && cd kashad/infra
cp .env.example .env && nano .env          # كل القيم، SECRET_KEY طويل وعشوائي
docker compose -f docker-compose.prod.yml up -d
docker compose -f docker-compose.prod.yml exec api python manage.py createsuperuser
```

- ماكو أي بورت مفتوح للعالم؛ كل الدخول عبر الـ Tunnel. اقفل كل البورتات بالـ firewall ما عدا SSH.
- `BACKEND_IMAGE`: إما تبني على السيرفر (`docker build -t kashad-backend ../backend`) أو تسحب من GHCR.

**التحقق:** `curl https://api.kashad.example/api/v1/health` → `{"status": "ok", ...}`

## 3. الفرونت على Cloudflare Workers

```bash
cd frontend
npx wrangler login
# متغير وقت البناء:
NEXT_PUBLIC_API_URL=https://api.kashad.example npm run deploy
```

بعدين من لوحة Workers اربط الدومين `kashad.example` بالـ worker `kashad-web`.

## 4. إعدادات الكوكيز (مهمة)

الفرونت والـ API على نفس الدومين الأب، فالـ session تشتغل بالإعدادات:

```
COOKIE_DOMAIN=.kashad.example
CORS_ALLOWED_ORIGINS=https://kashad.example
CSRF_TRUSTED_ORIGINS=https://kashad.example
```

## 5. النسخ الاحتياطي (قبل أي مستخدم حقيقي)

```bash
docker compose -f docker-compose.prod.yml exec -T postgres pg_dump -U kashad kashad | gzip > backup-$(date +%F).sql.gz
```

وثيقة التصميم (قسم 7) فيها مهمة Celery يومية ترفعها مشفرة لـ R2. تنضاف لما R2 يتفعل.


## 6. الإيميل (Resend)

1. سوّي حساب بـ Resend وضيف الدومين، وحط سجلات DNS (SPF و DKIM) اللي يعطيك إياها بـ Cloudflare DNS.
2. سوّي API key بصلاحية «Sending access» بس، وحطه **بـ `infra/.env` على السيرفر فقط** بـ `RESEND_API_KEY`. لا تحطه بالريبو ولا بالتشات.
3. حط `DEFAULT_FROM_EMAIL` بعنوان من الدومين المؤكد، و`FRONTEND_URL` برابط الموقع (منه تنبني روابط التأكيد واستعادة كلمة المرور).
4. بدون مفتاح، الإيميلات تنطبع بلوك الـ worker بدل ما تنرسل.

## 7. قائمة الإطلاق (MVP)

- [ ] `api` يشتغل بـ uvicorn (ASGI) حتى يشتغل التشات والتنبيهات اللحظية عبر `wss://` من خلال الـ Tunnel.
- [ ] `worker` و `beat` شغالين: الإيميلات، فحص التأخير يومياً 08:00، ملخص التنبيهات 18:00، الاستلام التلقائي وإغلاق الضمان كل ساعة.
- [ ] `RESEND_API_KEY` و `FRONTEND_URL` و `DEFAULT_FROM_EMAIL` مضبوطة، وجربت التسجيل واستعادة كلمة المرور بإيميل حقيقي.
- [ ] Turnstile مفعّل (`TURNSTILE_SECRET_KEY` و `NEXT_PUBLIC_TURNSTILE_SITE_KEY`).
- [ ] GitHub App منصّب حسب `docs/github-app.md`.
- [ ] النسخ الاحتياطي مجرب (قسم 5).
- [ ] حساب إدارة واحد على الأقل، ومراجع مفعّل.
