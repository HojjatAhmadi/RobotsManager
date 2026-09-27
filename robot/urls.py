from django.urls import path, include
from .views import RobotsView

urlpatterns = [
    path('manage/', RobotsView.as_view()),
]