"""Which model fields exist once per language (`<field>_en`, `<field>_pt_br`, `<field>_es`); English is required."""

from modeltranslation.translator import TranslationOptions, register

from .models import CareerTrack, Profile


@register(Profile)
class ProfileTranslation(TranslationOptions):
    fields = ("headline",)


@register(CareerTrack)
class CareerTrackTranslation(TranslationOptions):
    fields = ("role",)
