from django.urls import path

from drive import views

app_name = "drive"
urlpatterns = [
    path("family/", views.browse, {"area": "family"}, name="family"),
    path("family/<int:pk>/", views.browse, {"area": "family"}, name="family-folder"),
    path("mine/", views.browse, {"area": "mine"}, name="mine"),
    path("mine/<int:pk>/", views.browse, {"area": "mine"}, name="mine-folder"),
    path("folders/new/<str:area>/", views.new_folder, name="new-folder"),
    path("folders/new/<str:area>/<int:pk>/", views.new_folder, name="new-folder-in"),
    path("folders/<int:pk>/rename/", views.rename_folder, name="rename-folder"),
    path("folders/<int:pk>/remove/", views.remove_folder, name="remove-folder"),
    path("files/<uuid:pk>/", views.download, name="download"),
    path("files/<uuid:pk>/preview/", views.preview, name="preview"),
    path("files/<uuid:pk>/rename/", views.rename, name="rename"),
    path("files/<uuid:pk>/share/", views.share, name="share"),
    path("files/<uuid:pk>/trash/", views.trash_file, name="trash-file"),
    path("files/<uuid:pk>/restore/", views.restore, name="restore"),
    path("trash/", views.trash, name="trash"),
    path("uploads/", views.start_upload, name="uploads"),
    path("uploads/<uuid:pk>/", views.upload, name="upload"),
    path("uploads/<uuid:pk>/finish/", views.finish_upload, name="finish-upload"),
]
