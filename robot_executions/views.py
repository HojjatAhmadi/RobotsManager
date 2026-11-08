import logging

from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework.permissions import IsAuthenticated
from robot.models import Robot
from role.models import RobotPermission

from .models import RobotExecution
from .runner.executor import enter_date, save_captcha
from .runner.runner import RobotRunner
from .serializers import RobotsExecutionsSerializer

logger = logging.getLogger("robots")


class ManageRobotsView(APIView):
    """
    this view manage robots resource when they start and start robots
    """

    permission_classes = [IsAuthenticated]

    def _check_execute_permission(self, user, robot):
        """Return True only if the user's role is allowed to execute the robot."""
        role = getattr(user, "roles", None)
        if role is None:
            return False
        return RobotPermission.objects.filter(
            role=role, robot=robot, can_execute=True
        ).exists()

    def _user_executions_queryset(self, user):
        """Executions a user is allowed to see: only their own."""
        return RobotExecution.objects.filter(user=user)

    def get(self, request, *args, **kwargs):
        """
        Retrieve execution status and logs.

        Returns the executions belonging to the authenticated user, newest
        first.  Users can never list or retrieve other users' executions.
        """
        user = request.user
        pk = request.query_params.get("pk") or request.data.get("pk")
        qs = self._user_executions_queryset(user).order_by("-queued_at")

        if pk:
            try:
                execution = qs.get(pk=pk)
            except RobotExecution.DoesNotExist:
                return Response(
                    {"error": "Execution not found"},
                    status=status.HTTP_404_NOT_FOUND,
                )
            return Response(
                RobotsExecutionsSerializer(execution).data,
                status=status.HTTP_200_OK,
            )

        page_size = int(request.query_params.get("page_size", 50))
        page = qs[:page_size]
        return Response(
            RobotsExecutionsSerializer(page, many=True).data,
            status=status.HTTP_200_OK,
        )

    def post(self, request, req_type='start', *args, **kwargs):
        if not request.data.get('rid'):
            return Response(
                {"error": "robot ID (rid) is required"},
                status=status.HTTP_400_BAD_REQUEST
            )
        user = request.user

        if req_type == 'start':
            try:
                robot = Robot.objects.get(pk=request.data['rid'])
            except Robot.DoesNotExist:
                return Response(
                    {"error": "Robot not found"},
                    status=status.HTTP_404_NOT_FOUND
                )

            # Authorization: frontend can_use flag is not sufficient.
            if not self._check_execute_permission(user, robot):
                return Response(
                    {
                        "error": "You are not permitted to execute this robot",
                        "status": "forbidden"
                    },
                    status=status.HTTP_403_FORBIDDEN
                )

            # Check for existing queued or running execution for this user+robot
            existing = RobotExecution.objects.filter(
                user=user,
                robot=robot,
                status__in=["queued", "running", "captcha"]
            ).exists()

            if existing:
                return Response(
                    {
                        "error": "An execution for this robot is already queued or running",
                        "status": "conflict"
                    },
                    status=status.HTTP_429_TOO_MANY_REQUESTS
                )

            # Create the execution in queued state
            robot_exec = RobotExecution.objects.create(
                user=user,
                robot=robot,
                inputs=request.data.get('inputs', []),
                status='queued'
            )

            logger.info(f"{user.username} queued {robot.name} robot execution {robot_exec.id}")

            return Response(
                RobotsExecutionsSerializer(robot_exec).data,
                status=status.HTTP_202_ACCEPTED
            )

        elif req_type == 'captcha':
            rid = request.data.get('rid')
            if not rid:
                return Response(
                    {"error": "rid is required for captcha submission"},
                    status=status.HTTP_400_BAD_REQUEST
                )
            try:
                # Security: users can only touch their own executions.
                robot_exec = RobotExecution.objects.get(pk=rid, user=user)
            except RobotExecution.DoesNotExist:
                return Response(
                    {"error": "Execution not found"},
                    status=status.HTTP_404_NOT_FOUND
                )
            save_captcha(rid, robot_exec)
            logger.info(f"Captcha submitted for execution {rid}")
            return Response(
                RobotsExecutionsSerializer(robot_exec).data,
                status=status.HTTP_200_OK
            )

        return Response(
            {"error": f"Unknown req_type: {req_type}"},
            status=status.HTTP_400_BAD_REQUEST
        )

    def patch(self, request, *args, **kwargs):
        pk = request.data.get('pk')
        if not pk:
            return Response(
                {"error": "pk is required"},
                status=status.HTTP_400_BAD_REQUEST
            )

        captcha = request.data.get('captcha')
        if not captcha:
            return Response(
                {"error": "captcha is required"},
                status=status.HTTP_400_BAD_REQUEST
            )

        try:
            # Security: users can only touch their own executions.
            robot_exec = RobotExecution.objects.get(pk=pk, user=request.user)
        except RobotExecution.DoesNotExist:
            return Response(
                {"error": "Execution not found"},
                status=status.HTTP_404_NOT_FOUND
            )

        enter_date(
            pk,
            request.data.get('username'),
            request.data.get('password'),
            captcha,
            f"{robot_exec.work_dir}/downloads/",
            robot_exec.work_dir,
            4031
        )

        robot_exec.refresh_from_db()
        return Response(
            RobotsExecutionsSerializer(robot_exec).data,
            status=status.HTTP_200_OK
        )
