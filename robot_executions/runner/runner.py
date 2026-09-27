from ..models import RobotExecution
from .executor import execute_robot


class RobotRunner:
    """
    Responsible for executing a single ``RobotExecution``.

    The Django API creates a ``RobotExecution`` and hands the ID to
    ``RobotRunner.run``.  The runner loads the execution, updates its
    status, and delegates the actual Selenium work to the executor
    module.

    No class-level mutable state is held — each call to ``run``
    operates on an independent ``RobotExecution`` instance, so
    concurrent invocations cannot overwrite each other.
    """

    def run(self, execution_id):
        execution = RobotExecution.objects.select_related("robot").get(
            pk=execution_id
        )

        execution.status = "running"
        execution.save(update_fields=["status"])

        execute_robot(execution)
