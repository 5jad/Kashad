from datetime import date, datetime

from ninja import Schema
from pydantic import Field

from .models import SLUG_PATTERN


class SkillOut(Schema):
    technology: str
    name: str
    source: str
    score: float | None

    @staticmethod
    def resolve_technology(obj) -> str:
        return obj.technology.slug

    @staticmethod
    def resolve_name(obj) -> str:
        return obj.technology.name


class MyProfileOut(Schema):
    public_slug: str
    is_public: bool
    bio: str
    university: str
    graduation_year: int | None
    github_username: str
    level: str
    status: str
    total_points: int
    git_assessment_passed: bool
    skills: list[SkillOut]
    completeness: int  # 0–100, drives the onboarding checklist

    @staticmethod
    def resolve_skills(obj):
        return obj.skills.select_related("technology").order_by("source", "technology__name")

    @staticmethod
    def resolve_completeness(obj) -> int:
        checks = [
            bool(obj.university),
            obj.graduation_year is not None,
            bool(obj.github_username),
            len(obj.bio) >= 30,
            obj.skills.exists(),
        ]
        return round(100 * sum(checks) / len(checks))


class MyProfileUpdateIn(Schema):
    public_slug: str | None = Field(default=None, pattern=SLUG_PATTERN)
    is_public: bool | None = None
    bio: str | None = Field(default=None, max_length=1000)
    university: str | None = Field(default=None, max_length=150)
    graduation_year: int | None = Field(default=None, ge=1980, le=2040)
    github_username: str | None = Field(default=None, max_length=39)


class SkillsIn(Schema):
    technologies: list[str] = Field(max_length=15)  # slugs


class CompletedProjectOut(Schema):
    verification_code: str
    public_title: str
    role_title: str
    category: str
    difficulty: str
    technologies: list[str]
    reviewer_rating: int | None
    points: int
    completed_on: date


class PublicProfileOut(Schema):
    public_slug: str
    full_name: str
    bio: str
    university: str
    graduation_year: int | None
    github_username: str
    level: str
    verified_skills: list[SkillOut]
    declared_skills: list[SkillOut]
    member_since: datetime
    total_points: int
    completed_projects: list[CompletedProjectOut]

    @staticmethod
    def resolve_completed_projects(obj):
        return [c for c in obj.certificates.all() if c.revoked_at is None]

    @staticmethod
    def resolve_full_name(obj) -> str:
        return obj.user.full_name

    @staticmethod
    def resolve_verified_skills(obj):
        return [s for s in obj.skills.all() if s.source != "self"]

    @staticmethod
    def resolve_declared_skills(obj):
        return [s for s in obj.skills.all() if s.source == "self"]

    @staticmethod
    def resolve_member_since(obj) -> datetime:
        return obj.created_at
