from django.urls import path

from . import views

urlpatterns = [
    path("<int:pk>/", views.draw_detail, name="draw_detail"),
    path("<int:pk>/assemble/", views.draw_assemble, name="draw_assemble"),
    path("<int:pk>/regenerate/", views.checklist_regenerate, name="checklist_regenerate"),
    path("<int:pk>/items/add/", views.item_add, name="item_add"),
    path("items/<int:pk>/upload/", views.item_upload, name="item_upload"),
    path("items/<int:pk>/transition/", views.item_transition, name="item_transition"),
    path("start/<int:job_pk>/", views.draw_create, name="draw_create"),
]
