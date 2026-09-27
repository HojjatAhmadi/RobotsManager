from django.urls import path, include
from .views import ManageRobotsView

urlpatterns = [
    path('/', ManageRobotsView.as_view()),
    path('<str:req_type>/', ManageRobotsView.as_view()),
]