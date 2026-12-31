from django.urls import path

from accounts import views

app_name = "accounts"
urlpatterns = [
    path("", views.me, name="me"),
    path("sign-in/", views.sign_in, name="sign-in"),
    path("code/", views.code, name="code"),
    path("two-step/", views.two_step_page, name="two-step"),
    path("two-step/off/", views.two_step_off, name="two-step-off"),
    path("sign-out/", views.sign_out, name="sign-out"),
    path("join/<str:token>/", views.join, name="join"),
    path("password/", views.change_password, name="password"),
    path("forgot/", views.forgot, name="forgot"),
    path("reset/<str:uid>/<str:token>/", views.reset, name="reset"),
    path("people/", views.people_page, name="people"),
    path("people/<int:pk>/", views.person, name="person"),
    path("people/invite/<int:pk>/withdraw/", views.withdraw, name="withdraw"),
]
