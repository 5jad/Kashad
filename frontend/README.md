# KASHAD — Frontend

Next.js (App Router) + TypeScript + Tailwind, عربي و RTL، يُنشر على Cloudflare Workers عبر OpenNext.

```bash
cp .env.example .env.local   # NEXT_PUBLIC_API_URL
npm install
npm run dev        # http://localhost:3000
npm run preview    # بناء OpenNext + تشغيل داخل بيئة Workers محلياً (http://localhost:8787)
npm run deploy     # نشر على Cloudflare (يحتاج wrangler login)
```

- الهوية البصرية: `src/app/globals.css` (ليلي افتراضي، نهاري عبر `data-theme="light"`).
- عميل الـ API: `src/lib/api.ts` (كوكي الجلسة + `X-CSRFToken`).
- النصوص: `src/lib/i18n.ts` (عربي أولاً).
- الشعار بـ `src/components/logo.tsx` مؤقت: بدّله بالإحداثيات من ملف الهوية.
