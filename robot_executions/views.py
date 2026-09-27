import logging

from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView
from robot.models import Robot

from .models import RobotExecution
from .runner.executor import enter_date, save_captcha
from .runner.runner import RobotRunner


class ManageRobotsView(APIView):
    """
    this view manage robots resource when they start
    """

    def post(self, request, req_type='start', *args, **kwargs):
        if not request.data.get('rid'):
            return Response(status=status.HTTP_400_BAD_REQUEST)
        user = request.user
        robot = Robot.objects.get(pk=request.data['rid']) if req_type != 'captcha' else None
        robot_exec = None
        if req_type == 'start':
            robot_exec = RobotExecution.objects.create(
                user=user,
                robot=robot,
                inputs=['test.txt']
            )
            robot_exec.save()
            RobotRunner().run(robot_exec.id)
        elif req_type == 'captcha':
            rid = request.data.get('rid')
            robot_exec = RobotExecution.objects.get(pk=rid)
            save_captcha(rid, robot_exec)
        logger = logging.getLogger("robots")
        logger.info(f"{user.username} start {robot.name} robot")

        return Response(status=status.HTTP_200_OK)

    def patch(self, request, *args, **kwargs):
        pk = request.data.get('pk')
        if not pk:
            return Response(status=status.HTTP_400_BAD_REQUEST)

        captcha = request.data.get('captcha')
        if not captcha:
            return Response(status=status.HTTP_400_BAD_REQUEST)

        robot_exec = RobotExecution.objects.get(pk=pk)
        enter_date(
            pk,
            request.data.get('username'),
            request.data.get('password'),
            captcha,
            f"{robot_exec.work_dir}/downloads/",
            robot_exec.work_dir,
            4031
        )
