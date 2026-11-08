from django.urls import path
from .views import ManageRobotsView, RobotInputSchemaView

urlpatterns = [
    path('schema/<int:rid>/', RobotInputSchemaView.as_view()),
    path('', ManageRobotsView.as_view()),
    path('<str:req_type>/', ManageRobotsView.as_view()),
]
