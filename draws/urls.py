from django.urls import path

from . import views

urlpatterns = [
    path("<int:pk>/", views.draw_detail, name="draw_detail"),
    path("<int:pk>/assemble/", views.draw_assemble, name="draw_assemble"),
    path("<int:pk>/regenerate/", views.checklist_regenerate, name="checklist_regenerate"),
    path("<int:pk>/items/add/", views.item_add, name="item_add"),
    path("<int:pk>/chase-all/", views.chase_all, name="chase_all"),
    path("<int:pk>/submit/", views.draw_submit, name="draw_submit"),
    path("<int:pk>/return/", views.draw_return, name="draw_return"),
    path("<int:pk>/fund/", views.draw_fund, name="draw_fund"),
    path("items/<int:pk>/upload/", views.item_upload, name="item_upload"),
    path("items/<int:pk>/transition/", views.item_transition, name="item_transition"),
    path("items/<int:pk>/send-waiver/", views.item_send_waiver, name="item_send_waiver"),
    path("documents/<int:pk>/attach/", views.item_attach_doc, name="item_attach_doc"),
    path("subs/<int:pk>/funds-hold/", views.sub_funds_hold, name="sub_funds_hold"),
    path("start/<int:job_pk>/", views.draw_create, name="draw_create"),
]
