"""Which model fields exist once per language (`<field>_en`, `<field>_pt_br`, `<field>_es`); English is required."""

from modeltranslation.translator import TranslationOptions, register

from .models import LayerKind, Project, ProjectFact, ProjectHighlight, ProjectLayer, ProjectScreen


@register(LayerKind)
class LayerKindTranslation(TranslationOptions):
    fields = ("name",)
    required_languages = ("en",)


@register(Project)
class ProjectTranslation(TranslationOptions):
    fields = ("kind", "tagline", "role", "problem", "built", "runs", "illustration")
    required_languages = ("en",)


@register(ProjectHighlight)
class ProjectHighlightTranslation(TranslationOptions):
    fields = ("text",)


@register(ProjectFact)
class ProjectFactTranslation(TranslationOptions):
    fields = ("label", "value")


@register(ProjectLayer)
class ProjectLayerTranslation(TranslationOptions):
    fields = ("parts", "note")


@register(ProjectScreen)
class ProjectScreenTranslation(TranslationOptions):
    fields = ("caption",)
