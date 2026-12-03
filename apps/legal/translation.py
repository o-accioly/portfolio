"""Which legal fields exist once per language (`<field>_en`, `<field>_pt_br`, `<field>_es`); English is required."""

from modeltranslation.translator import TranslationOptions, register

from .models import LegalDocument, LegalSection


@register(LegalDocument)
class LegalDocumentTranslation(TranslationOptions):
    fields = ("title", "summary")
    required_languages = ("en",)


@register(LegalSection)
class LegalSectionTranslation(TranslationOptions):
    fields = ("heading", "body")
    required_languages = ("en",)
