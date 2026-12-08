"""Starter challenges so the flow works on day one. The administration should replace them with its own."""

from django.core.management.base import BaseCommand

from apps.assessments.models import AssessmentKind, AssessmentTask
from apps.catalog.models import Technology

TASKS = [
    {
        "kind": AssessmentKind.ENTRY,
        "title": "قائمة مهام بسيطة (Todo API أو واجهة)",
        "time_limit_minutes": 60,
        "technologies": ["git", "rest-apis"],
        "instructions": (
            "ابنِ تطبيق قائمة مهام صغير بالتقنية اللي تعرفها (باك إند أو فرونت إند):\n\n"
            "1. إضافة مهمة، وعرض المهام، وتعليمها كمنجزة، وحذفها.\n"
            "2. تحقق بسيط من المدخلات (العنوان ما يكون فارغ).\n"
            "3. ارفع الكود على GitHub بريبو عام، مع README يشرح شلون يشتغل.\n\n"
            "بالتسليم: حط رابط الريبو، واكتب بالجواب: شنو التقنيات اللي استخدمتها، وشنو أصعب شي واجهته، "
            "وشنو تحسّن لو عندك وقت أكثر."
        ),
        "grading_notes": (
            "تقييم: يشتغل (40)، تنظيم الكود (25)، التحقق من المدخلات (15)، README وتاريخ commits (20)."
        ),
    },
    {
        "kind": AssessmentKind.GIT,
        "title": "أساسيات Git والعمل بفريق",
        "time_limit_minutes": 30,
        "technologies": ["git"],
        "instructions": (
            "جاوب باختصار:\n\n"
            "1. شنو الفرق بين `git merge` و `git rebase`؟ ومتى تستخدم كل واحد؟\n"
            "2. زميلك عدّل نفس السطر اللي عدلته وصار Merge Conflict. اكتب الخطوات اللي تسويها بالضبط.\n"
            "3. شلون تفتح Pull Request لتاسك جديد من الفرع الرئيسي؟ اكتب الأوامر.\n"
            "4. دفعت (push) ملف بيه كلمة سر بالغلط. شنو تسوي؟"
        ),
        "grading_notes": "سؤال 4 أهم سؤال: لازم يذكر تغيير/إلغاء كلمة السر أولاً، مو بس حذف الملف.",
    },
]


class Command(BaseCommand):
    help = "Create starter assessment tasks (skips ones that already exist by title)."

    def handle(self, *args, **options):
        for spec in TASKS:
            data = dict(spec)
            techs = data.pop("technologies")
            task, created = AssessmentTask.objects.get_or_create(title=data["title"], defaults=data)
            task.technologies.set(Technology.objects.filter(slug__in=techs))
            self.stdout.write(("created " if created else "exists  ") + task.title)
