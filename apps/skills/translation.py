"""Which model fields exist once per language (`<field>_en`, `<field>_pt_br`, `<field>_es`); English is required."""

from modeltranslation.translator import TranslationOptions, register

from .models import Skill, SkillGroup


@register(SkillGroup)
class SkillGroupTranslation(TranslationOptions):
    fields = ("name", "service_title", "service_body", "why")
    required_languages = ("en",)


@register(Skill)
class SkillTranslation(TranslationOptions):
    fields = ("name",)
    required_languages = ("en",)
