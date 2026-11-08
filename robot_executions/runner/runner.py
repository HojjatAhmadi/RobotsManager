from ..models import RobotExecution
from .executor import execute_robot
from .logging_utils import log_exception

import logging
from django.utils import timezone

logger = logging.getLogger("robots")

class RobotRunner:
    """
    Responsible for executing a single ``RobotExecution``.

    The Django API creates a ``RobotExecution`` and hands the ID to
    ``RobotRunner.run``.  The runner loads the execution, updates its
    status, and delegates the actual Selenium work to the executor
    module.

    Status transitions enforced by the runner::

        queued -> running      (claim / start)
        running -> finished    (successful completion)
        running -> failed      (exception during execution)

    An execution already in a waiting or terminal state (e.g. ``captcha``,
    ``finished``, ``failed``) is left untouched.

    No class-level mutable state is held — each call to ``run``
    operates on an independent ``RobotExecution`` instance, so
    concurrent invocations cannot overwrite each other.
    """

    def run(self, execution_id):
        execution = RobotExecution.objects.select_related("robot").get(
            pk=execution_id
        )

        # Only queued executions can be started by the runner.  An execution
        # that is already running was claimed by the queue processor and is
        # safe to continue; anything else (pending, waiting for captcha,
        # terminal) is not started here.
        if execution.status not in ("queued", "running"):
            return execution
        if execution.status == "queued":
            execution.status = "running"
            execution.started_at = timezone.now()
            execution.save(update_fields=["status", "started_at"])

        try:
            execute_robot(execution)
        except Exception as e:
            # Log the exception with full traceback to console_log
            log_exception(execution, e, logger)
            execution.status = "failed"
            execution.finished_at = timezone.now()
            execution.save(update_fields=["status", "finished_at"])
            raise

        # The executor may have moved the execution to a waiting state
        # (e.g. "captcha" for paziresh).  Only promote to finished when it is
        # still "running", i.e. the work completed without entering a wait.
        execution.refresh_from_db()
        if execution.status == "running":
            execution.status = "finished"
            execution.finished_at = timezone.now()
            execution.save(update_fields=["status", "finished_at"])

        return execution
