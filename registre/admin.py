from django.contrib import admin

from .models import Journal, ZoneNettoyage


class ZoneInline(admin.TabularInline):
    model = ZoneNettoyage
    extra = 0


@admin.register(Journal)
class JournalAdmin(admin.ModelAdmin):
    list_display = ("id", "date_journal", "agent_matin", "agent_apres_midi", "agent_soir", "superviseur")
    list_filter = ("date_journal",)
    search_fields = ("agent_matin", "agent_apres_midi", "agent_soir", "superviseur", "zones__agent_affecte")
    inlines = [ZoneInline]
