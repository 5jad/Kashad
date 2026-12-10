from typing import ClassVar

from django.contrib.contenttypes.models import ContentType
from django.db import transaction
from django.dispatch import Signal

from .models import StatusChange

# Sent after the transaction commits: kwargs instance, from_status, to_status, actor.
status_changed = Signal()


class InvalidTransition(Exception):
    def __init__(self, model: str, current: str, target: str):
        self.model, self.current, self.target = model, current, target
        super().__init__(f"{model}: cannot move from '{current}' to '{target}'")


class StateMachineMixin:
    """Mix into a model that has a `status` CharField and declares TRANSITIONS."""

    TRANSITIONS: ClassVar[dict[str, set[str]]] = {}
    status_field: ClassVar[str] = "status"

    def can_transition(self, to: str) -> bool:
        return to in self.TRANSITIONS.get(getattr(self, self.status_field), set())

    @transaction.atomic
    def transition(self, to: str, *, actor=None, reason: str = "") -> None:
        current = getattr(self, self.status_field)
        if not self.can_transition(to):
            raise InvalidTransition(type(self).__name__, current, to)
        setattr(self, self.status_field, to)
        self.save(update_fields=[self.status_field, "updated_at"])
        StatusChange.objects.create(
            content_type=ContentType.objects.get_for_model(type(self)),
            object_id=str(self.pk),
            from_status=current,
            to_status=to,
            actor=actor,
            reason=reason,
        )
        transaction.on_commit(
            lambda: status_changed.send(
                sender=type(self),
                instance=self,
                from_status=current,
                to_status=to,
                actor=actor,
                reason=reason,
            )
        )
