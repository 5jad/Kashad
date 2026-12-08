from django.db import migrations

TECHNOLOGIES = {
    "frontend": ["HTML/CSS", "JavaScript", "TypeScript", "React", "Next.js", "Vue.js", "Angular", "Tailwind CSS"],
    "backend": ["Python", "Django", "FastAPI", "Node.js", "Express", "NestJS", "PHP", "Laravel", "Java",
                "Spring Boot", "C#", ".NET", "Go"],
    "mobile": ["Flutter", "Dart", "React Native", "Kotlin", "Swift"],
    "database": ["PostgreSQL", "MySQL", "SQLite", "MongoDB", "Redis", "Firebase"],
    "devops": ["Docker", "Linux", "GitHub Actions", "Nginx"],
    "data": ["Pandas", "Machine Learning", "Data Analysis"],
    "tools": ["Git", "REST APIs", "GraphQL", "Figma", "Testing"],
}


def slugify(name: str) -> str:
    if name.startswith("."):
        name = "dot" + name[1:]
    return (
        name.lower().replace("/", "-").replace(".", "").replace("#", "sharp").replace("+", "plus")
        .replace(" ", "-")
    )


def seed(apps, schema_editor):
    Technology = apps.get_model("catalog", "Technology")
    for category, names in TECHNOLOGIES.items():
        for name in names:
            Technology.objects.get_or_create(slug=slugify(name), defaults={"name": name, "category": category})


class Migration(migrations.Migration):
    dependencies = [("catalog", "0001_initial")]
    operations = [migrations.RunPython(seed, migrations.RunPython.noop)]
