from django.contrib import admin

from placements.models import JobOffer, PlacementAlert, PlacementApplication, PlacementProfile


@admin.register(JobOffer)
class JobOfferAdmin(admin.ModelAdmin):
    list_display = ["company_name", "job_title", "job_type", "status", "branch", "created_at"]
    list_filter = ["status", "job_type", "work_mode", "branch"]
    search_fields = ["company_name", "job_title"]


@admin.register(PlacementProfile)
class PlacementProfileAdmin(admin.ModelAdmin):
    list_display = ["student", "placement_status", "is_placement_eligible", "placed_company"]
    list_filter = ["placement_status", "is_placement_eligible"]
    search_fields = ["student__reg_no", "placed_company"]


@admin.register(PlacementApplication)
class PlacementApplicationAdmin(admin.ModelAdmin):
    list_display = ["student", "job_offer", "status", "applied_at", "interview_date"]
    list_filter = ["status"]
    search_fields = ["student__reg_no"]


@admin.register(PlacementAlert)
class PlacementAlertAdmin(admin.ModelAdmin):
    list_display = ["title", "job_offer", "channel", "recipient_count", "sent_at"]
    list_filter = ["channel", "target_audience"]
