from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from role.models import RobotPermission

from .models import Robot
from .serializers import RobotSerializer, FormSerializer


# Create your views here.
class RobotsView(APIView):
    """
    this view manage robots
    get => return all robots + current user permissions
    """

    serializers_class = RobotSerializer
    permission_classes = [IsAuthenticated]

    def get(self, request):
        user = request.user
        all_robots = []
        permitted_robot_ids = set(
            RobotPermission.objects.filter(
                role_id=user.roles_id,
                can_execute=True,
            ).values_list("robot_id", flat=True)
        )
        for robot in Robot.objects.all():
            json = {}
            json['rid'] = robot.id
            json['name'] = robot.name
            json['description'] = robot.description
            json['execute_function'] = robot.execute_function
            json['forms'] = [FormSerializer(i).data for i in robot.form_schema.all()]
            json['type'] = robot.type.name
            json['can_use'] = 1 if robot.pk in permitted_robot_ids else 0

            all_robots.append(json)
        return Response(all_robots, status=status.HTTP_200_OK)

    def post(self, request):
        pass