"""Add the reviewed examples; only change old stock copy when all its translations still match."""

from django.db import migrations
from django.db.models import Max, Q
from django.utils import timezone

from apps.core.seed import read, translated
from apps.projects.seed import FILE

ADDED_SCREENS = {
    "diapasao": [("monitor", "entrega-propria"), ("inside", "entrega-propria"), ("monitor", "pdv")],
    "kayadoc": [("monitor", "prontuario"), ("inside", "prontuario"), ("inside", "anamnese")],
    "kayaeducation": [("monitor", "metricas"), ("inside", "metricas")],
    "kayamind": [("monitor", "consultoria"), ("inside", "consultoria")],
    "kaya-board": [("monitor", "profissionais"), ("inside", "profissionais")],
    "desbravador": [("monitor", "agendamento"), ("inside", "agendamento")],
    "standup": [("monitor", "plano-de-acoes"), ("inside", "plano-de-acoes")],
    "duetto": [("monitor", "guitarras"), ("inside", "guitarras")],
    "explorando-gramado": [
        ("monitor", "diario"),
        ("monitor", "hospedagem"),
        ("inside", "catalogo"),
        ("inside", "diario"),
    ],
    "kaya-flash": [
        ("monitor", "anuarios"),
        ("monitor", "busca"),
        ("inside", "vertical"),
        ("inside", "busca"),
        ("inside", "acervo"),
    ],
    "trx-energia": [("monitor", "locacao"), ("inside", "locacao")],
    "zipzap": [("monitor", "plataforma"), ("inside", "estados")],
    "optimum": [("monitor", "comparativo"), ("inside", "simulacao")],
    "sabo": [("monitor", "conhecimento"), ("inside", "conhecimento")],
    "kaya-receitas": [("monitor", "modelagem"), ("inside", "modelagem")],
}

PREVIOUS_CAPTIONS = {
    ("explorando-gramado", "monitor", "home"): {
        "en": "Home page with the map of the Serra Gaúcha",
        "pt-br": "Página inicial com o mapa da Serra Gaúcha",
        "es": "Página inicial con el mapa de la Serra Gaúcha",
    },
    ("explorando-gramado", "monitor", "roteiros"): {
        "en": "Themed itineraries",
        "pt-br": "Roteiros por assunto",
        "es": "Itinerarios por tema",
    },
    ("explorando-gramado", "monitor", "passeio"): {
        "en": "The Wines, cheeses and chocolates tour",
        "pt-br": "Passeio Vinhos, queijos e chocolates",
        "es": "Paseo Vinos, quesos y chocolates",
    },
    ("explorando-gramado", "monitor", "busca"): {
        "en": "Searching tours across the Serra Gaúcha",
        "pt-br": "Busca de passeios pela Serra Gaúcha",
        "es": "Búsqueda de paseos por la Serra Gaúcha",
    },
    ("explorando-gramado", "inside", "landing"): {
        "en": "Map filters and a scroll through the home page",
        "pt-br": "Filtros do mapa e rolagem da página inicial",
        "es": "Filtros del mapa y recorrido por la página inicial",
    },
    ("kaya-flash", "monitor", "home"): {
        "en": "Personalised feed · fictional edition",
        "pt-br": "Feed personalizado · edição fictícia",
        "es": "Feed personalizado · edición ficticia",
    },
    ("kaya-flash", "monitor", "videos"): {
        "en": "Short video feed",
        "pt-br": "Feed de vídeos curtos",
        "es": "Feed de vídeos cortos",
    },
    ("kaya-flash", "inside", "feed"): {
        "en": "Topic selection, infinite scroll and videos · fictional edition",
        "pt-br": "Escolha de temas, rolagem contínua e vídeos · edição fictícia",
        "es": "Selección de temas, desplazamiento continuo y vídeos · edición ficticia",
    },
}

EXAMPLES = {
    "diapasao": "A counter sale can carry its freight charge through to the outbound note. Delivery tracking "
    "connects the dispatch to its proof of receipt.",
    "kayadoc": "The pre-visit questionnaire collects answers before the appointment. The record keeps the "
    "consultation history together for the care team.",
    "kayaeducation": "The lesson metrics show which classes students opened and where their progress stopped, "
    "alongside the live classroom.",
    "kayamind": "The solutions directory leads into the consulting workflow. Its four stages show how a business "
    "question becomes a data project.",
    "kaya-board": "The public health professionals panel explains its dataset by specialty and includes a sample of "
    "the available fields.",
    "desbravador": "The collection scheduler has week and month views. The recording follows the schedule of a demo "
    "project.",
    "standup": "After a recorded meeting, the team can move from the summary to the action plan, open a task and "
    "review who is responsible for it.",
    "duetto": "A shopper can narrow the guitar catalogue by body style and then sort the remaining instruments by "
    "price.",
    "explorando-gramado": "Visitors filter the map by theme, open the park card and read the visit details. The "
    "local journal answers a separate question: where to stay in Gramado or Canela.",
    "kaya-flash": "A reader can open a video from a story carousel, return to the article, search for another story "
    "or browse yearbooks by publication year.",
    "trx-energia": "The rental page brings the cable specifications, intended use and rental period into the same "
    "request.",
    "zipzap": "The administration screen lists messaging providers and companies. The message queue shows delivery "
    "states for a demo store. Both examples come from the published documentation.",
    "optimum": "Changing the term or instrument recalculates the simulated net value, taxes and comparison with the "
    "benchmark rates shown on the page.",
    "sabo": "In the knowledge base, an editor opens a reference and edits the text that gives the assistant "
    "context. The example uses a fictional monthly series.",
    "kaya-receitas": "The chocolate animation follows three steps: portion the dough, shape six pieces and coat "
    "them in cocoa. The viewer can move between steps to see how the shape changes.",
}

PREVIOUS_FLASH_ORIGIN = {
    "en": "Part of the Kaya Mind portal. The portfolio recording uses a local edition with fictional posts.",
    "pt-br": "O Flash faz parte do portal da Kaya Mind. A gravação do portfólio usa uma edição local com "
    "publicações fictícias.",
    "es": "Flash forma parte del portal de Kaya Mind. La grabación usa una edición local con publicaciones ficticias.",
}


def forwards(apps, schema_editor):
    Project = apps.get_model("projects", "Project")
    rows = {p["slug"]: p for p in read(FILE)["projects"]}
    for project in Project.objects.filter(slug__in=EXAMPLES):
        row = rows.get(project.slug)
        if not row:
            continue
        changed = False
        for position, screen in enumerate(row["screens"]):
            section, key = screen["section"], screen["key"]
            lookup = {"section": section, "key": key}
            caption = translated(screen, "caption")
            if (section, key) in ADDED_SCREENS.get(project.slug, ()):
                _, created = project.screens.get_or_create(**lookup, defaults={"position": position, **caption})
                changed |= created
            old = PREVIOUS_CAPTIONS.get((project.slug, section, key))
            if old:
                previous = translated({"caption": old}, "caption")
                matches = project.screens.filter(**lookup, **previous, assets__isnull=True, jobs__isnull=True)
                changed |= bool(matches.update(**caption))

        example = next((h for h in row["highlights"] if h["en"] == EXAMPLES[project.slug]), None)
        if example and not project.highlights.filter(text_en=example["en"]).exists():
            last = project.highlights.aggregate(last=Max("position"))["last"]
            project.highlights.create(
                position=last + 1 if last is not None else 0, **translated({"text": example}, "text")
            )
            changed = True

        if (
            project.slug == "kaya-flash"
            and not project.screens.filter(Q(assets__isnull=False) | Q(jobs__isnull=False)).exists()
        ):
            original = translated({"runs": PREVIOUS_FLASH_ORIGIN}, "runs")
            fields = translated(row, "runs")
            fields["demo_screens"] = row["demo_screens"]
            changed |= bool(Project.objects.filter(pk=project.pk, **original).update(**fields))
        if changed:
            Project.objects.filter(pk=project.pk).update(updated_at=timezone.now())


class Migration(migrations.Migration):
    dependencies = [("projects", "0010_kaya_recipes")]
    operations = [migrations.RunPython(forwards)]
