"""Which model fields exist once per language (`<field>_pt_br`, `<field>_en`, `<field>_es`)."""

from modeltranslation.translator import TranslationOptions, register

from .models import Skill, SkillGroup


@register(SkillGroup)
class SkillGroupTranslation(TranslationOptions):
    fields = ("name", "service_title", "service_body", "why")
    required_languages = ("pt-br",)


@register(Skill)
class SkillTranslation(TranslationOptions):
    fields = ("name",)
    required_languages = ("pt-br",)
