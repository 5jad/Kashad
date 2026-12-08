from ninja import Router, Schema

from .models import Technology

router = Router(tags=["catalog"])


class TechnologyOut(Schema):
    slug: str
    name: str
    category: str


@router.get("/technologies", response=list[TechnologyOut], auth=None)
def list_technologies(request, category: str | None = None):
    qs = Technology.objects.filter(is_active=True)
    if category:
        qs = qs.filter(category=category)
    return qs
