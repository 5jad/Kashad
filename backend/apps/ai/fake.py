"""A stand-in for Claude in local development (DEBUG and AI_FAKE=1, no API key). Never used in production."""

import json
from types import SimpleNamespace

FAKE_DIFF = """diff --git a/src/cart.js b/src/cart.js
--- a/src/cart.js
+++ b/src/cart.js
@@ -0,0 +1,6 @@
+export function total(items) {
+  let sum = 0;
+  for (const i of items) sum += i.price;
+  return sum;
+}
"""

REVIEW = {
    "summary": "الشغل يغطي حساب مجموع السلة، بس ما يحسب الكمية، وماكو اختبارات.",
    "verdict": "needs_changes",
    "findings": [
        {
            "severity": "major",
            "file": "src/cart.js",
            "line": 3,
            "title": "المجموع يتجاهل الكمية",
            "detail": "كل عنصر بالسلة إله quantity، والحلقة تجمع السعر بس.",
            "suggestion": "فكّر شلون يدخل quantity بالحساب لكل عنصر.",
        },
        {
            "severity": "minor",
            "file": "src/cart.js",
            "line": 0,
            "title": "ماكو اختبار للدالة",
            "detail": "التاسك يطلب اختبار للسلة الفارغة وللكميات.",
            "suggestion": "ضيف اختبار لسلة فارغة وسلة بيها كميات مختلفة.",
        },
    ],
}
DRAFT = {
    "tasks": [
        {
            "title": "واجهة سلة المشتريات",
            "description": "صفحة تعرض عناصر السلة.\nيعتبر منجز لما:\n- تنعرض العناصر\n- يتحدث المجموع",
            "priority": "high",
            "weight": 2,
            "seat": "فرونت إند",
        },
        {
            "title": "API إضافة وحذف من السلة",
            "description": "نقطتين للإضافة والحذف.\nيعتبر منجز لما:\n- ترجع 201 و204\n- إلها اختبارات",
            "priority": "medium",
            "weight": 2,
            "seat": "باك إند",
        },
        {
            "title": "حساب المجموع والخصم",
            "description": "دالة تحسب المجموع.\nيعتبر منجز لما:\n- تتعامل ويا السلة الفارغة",
            "priority": "medium",
            "weight": 1,
            "seat": "",
        },
    ],
    "notes": "هل الخصم ثابت لو نسبة؟ حدده قبل البدء.",
}
ANSWER = (
    "خلّينا نفكر بيها خطوة خطوة. الخطأ يكول إن المتغير undefined، يعني القيمة ما وصلت للدالة. "
    "شوف وين تستدعي الدالة: هل تمرر الـ items فعلاً؟ جرّب console.log قبل الاستدعاء وكلي شنو يطلع."
)


def _usage():
    return SimpleNamespace(
        input_tokens=1200, output_tokens=300, cache_read_input_tokens=0, cache_creation_input_tokens=0
    )


def _message(text: str, model: str):
    return SimpleNamespace(
        content=[SimpleNamespace(type="text", text=text)],
        stop_reason="end_turn",
        usage=_usage(),
        model=model,
        _request_id="fake",
    )


class _Stream:
    def __init__(self, model: str):
        self.model = model
        self.text_stream = iter([word + " " for word in ANSWER.split(" ")])

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def get_final_message(self):
        return _message(ANSWER, self.model)


PRICE = {
    "low": 1200000,
    "suggested": 1500000,
    "high": 2000000,
    "reasoning": "مشروع بمقعدين ومدة شهر تقريباً. السعر يغطي شغل مبتدئين بإشراف، ويبقى معقول لسوق العراق.",
}


class FakeClient:
    def __init__(self):
        self.beta = SimpleNamespace(messages=SimpleNamespace(create=self._create))
        self.messages = SimpleNamespace(
            stream=lambda **kw: _Stream(kw["model"]),
            create=lambda **kw: _message(json.dumps(PRICE, ensure_ascii=False), kw["model"]),
        )

    def _create(self, **kw):
        props = kw["output_config"]["format"]["schema"]["properties"]
        return _message(json.dumps(REVIEW if "findings" in props else DRAFT, ensure_ascii=False), kw["model"])
