import json
import logging
import os

from django.conf import settings
from django.db import transaction
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework.permissions import IsAuthenticated
from robot.models import Robot, Form
from role.models import RobotPermission

from .models import RobotExecution, ExecutionFile
from .runner.executor import enter_date, save_captcha
from .runner.runner import RobotRunner
from .serializers import RobotsExecutionsSerializer, RobotInputSchemaSerializer
from .validation import (
    InputValidationError,
    parse_inputs_payload,
    validate_inputs,
    write_executed_files,
    persist_file_records,
)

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

    @staticmethod
    def _cleanup_files(paths):
        """Best-effort removal of files written during a failed creation."""
        for path in paths:
            try:
                if path and os.path.exists(path):
                    os.remove(path)
            except OSError:
                pass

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
            return self._start_execution(request, user)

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

    def _start_execution(self, request, user):
        """Create a validated, queued RobotExecution.

        Handles both JSON and multipart/form-data requests.  Inputs are
        validated against the robot's database-stored form schema (never the
        frontend).  Files are written to the execution's private directory and
        tracked via ExecutionFile records.  Database and filesystem operations
        are compensated together so a failure leaves no orphaned files.
        """
        rid = request.data.get('rid')
        try:
            robot = Robot.objects.get(pk=rid)
        except (Robot.DoesNotExist, ValueError):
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

        # Parse and validate inputs against the database schema.
        try:
            raw_inputs, uploaded_files = parse_inputs_payload(request)
        except InputValidationError as exc:
            detail = getattr(exc, "message_dict", None) or {"inputs": str(exc)}
            return Response(detail, status=status.HTTP_400_BAD_REQUEST)

        try:
            validated_inputs, file_write_instructions = validate_inputs(
                robot, raw_inputs, uploaded_files
            )
        except InputValidationError as exc:
            detail = getattr(exc, "message_dict", None) or {"inputs": str(exc)}
            return Response(detail, status=status.HTTP_400_BAD_REQUEST)

        # Create the execution and persist files within a transaction so that
        # database and filesystem failures are compensated together.
        written_paths = []
        try:
            with transaction.atomic():
                robot_exec = RobotExecution.objects.create(
                    user=user,
                    robot=robot,
                    inputs=validated_inputs,
                    status='queued'
                )

                # Write uploaded files to the execution's private directory.
                file_records = write_executed_files(
                    robot_exec, file_write_instructions
                )
                written_paths = [r["stored_path"] for r in file_records]

                # Persist ExecutionFile records for cleanup/auditing.
                persist_file_records(robot_exec, file_records)

        except InputValidationError as exc:
            # Compensate: remove any files already written to disk.
            self._cleanup_files(written_paths)
            detail = getattr(exc, "message_dict", None) or {"inputs": str(exc)}
            return Response(detail, status=status.HTTP_400_BAD_REQUEST)
        except Exception as exc:
            logger.exception("Failed to create execution for robot %s", rid)
            # Compensate: remove any files already written to disk.
            self._cleanup_files(written_paths)
            return Response(
                {"error": "Failed to create execution."},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR
            )

        logger.info(
            f"{user.username} queued {robot.name} robot execution {robot_exec.id}"
        )

        return Response(
            RobotsExecutionsSerializer(robot_exec).data,
            status=status.HTTP_202_ACCEPTED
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


class RobotInputSchemaView(APIView):
    """
    Return the input schema for a robot.

    GET /api/robots/execution/schema/<rid>/

    Only exposes robots the authenticated user is authorized to view/use.
    The frontend can generate forms dynamically from this response.
    """

    permission_classes = [IsAuthenticated]

    def _check_view_permission(self, user, robot):
        """Return True only if the user's role has any permission for the robot."""
        role = getattr(user, "roles", None)
        if role is None:
            return False
        return RobotPermission.objects.filter(role=role, robot=robot).exists()

    def get(self, request, rid, *args, **kwargs):
        try:
            robot = Robot.objects.get(pk=rid)
        except (Robot.DoesNotExist, ValueError):
            return Response(
                {"error": "Robot not found"},
                status=status.HTTP_404_NOT_FOUND
            )

        user = request.user
        if not self._check_view_permission(user, robot):
            return Response(
                {"error": "You are not permitted to view this robot"},
                status=status.HTTP_403_FORBIDDEN
            )

        serializer = RobotInputSchemaSerializer(robot)
        return Response(serializer.data, status=status.HTTP_200_OK)
