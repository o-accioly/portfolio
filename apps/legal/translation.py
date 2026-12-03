"""Which legal fields exist once per language (`<field>_pt_br`, `<field>_en`, `<field>_es`)."""

from modeltranslation.translator import TranslationOptions, register

from .models import LegalDocument, LegalSection


@register(LegalDocument)
class LegalDocumentTranslation(TranslationOptions):
    fields = ("title", "summary")
    required_languages = ("pt-br",)


@register(LegalSection)
class LegalSectionTranslation(TranslationOptions):
    fields = ("heading", "body")
    required_languages = ("pt-br",)
