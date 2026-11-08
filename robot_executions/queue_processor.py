"""
Queue processor for robot executions.

This module provides a background processor that picks up queued
RobotExecution objects and runs them using RobotRunner.

Claiming an execution is atomic: the queue processor marks an execution
``running`` only when it is still ``queued``.  Concurrent workers therefore
cannot pick up the same execution twice.  Executions are processed in FIFO
order by queue time (``queued_at``).
"""

import logging
import time
from typing import Optional

from django.db import transaction
from django.utils import timezone

from .models import RobotExecution
from .runner.runner import RobotRunner

logger = logging.getLogger("robots")


class QueueProcessor:
    """
    Processes queued robot executions from the database.

    This processor should be run as a background task or management command.
    It polls for queued executions and processes them using RobotRunner.
    """

    def __init__(self, poll_interval: float = 1.0):
        """
        Initialize the queue processor.

        Args:
            poll_interval: Seconds to wait between polling for new executions.
        """
        self.poll_interval = poll_interval
        self._running = False

    def _claim_next(self) -> Optional[RobotExecution]:
        """
        Atomically claim the oldest queued execution.

        The claim is performed with a conditional update
        (``status='queued'``) so that, even if two workers read the same
        candidate row, only one can flip it to ``running``.  The winner gets
        the row; the loser retries with the next queued execution.

        Returns:
            The claimed execution (status ``running``), or None if no queued
            executions remain.
        """
        while True:
            with transaction.atomic():
                execution = (
                    RobotExecution.objects.filter(status="queued")
                    .order_by("queued_at")
                    .first()
                )
                if execution is None:
                    return None

                updated = RobotExecution.objects.filter(
                    pk=execution.pk, status="queued"
                ).update(status="running", started_at=timezone.now())

                if updated:
                    execution.refresh_from_db()
                    return execution
                # Another worker claimed this execution; retry with the next
                # queued row.

    def process_next(self) -> Optional[RobotExecution]:
        """
        Find and process the next queued execution.

        Returns:
            The processed execution, or None if no queued executions exist.
        """
        execution = self._claim_next()
        if execution is None:
            return None

        logger.info(
            "Processing queued execution %s for robot '%s'",
            execution.id,
            execution.robot.name,
        )
        execution.append_console_log("Queue processor picked up execution for processing")
        execution.save_console_log()

        # Process the execution
        runner = RobotRunner()
        try:
            runner.run(execution.id)
        except Exception as e:
            # Runner already handles setting status to "failed" and logging
            logger.error("Execution %s failed: %s", execution.id, e)

        return execution

    def run_once(self) -> int:
        """
        Process all queued executions once.

        Returns:
            Number of executions processed.
        """
        processed = 0
        while True:
            execution = self.process_next()
            if execution is None:
                break
            processed += 1

        return processed

    def run_loop(self, max_iterations: Optional[int] = None):
        """
        Run the processor in a loop, polling for new executions.

        Args:
            max_iterations: Maximum number of iterations to run (None for infinite).
        """
        self._running = True
        iteration = 0

        logger.info("Queue processor started")

        try:
            while self._running:
                self.run_once()
                iteration += 1

                if max_iterations is not None and iteration >= max_iterations:
                    break

                time.sleep(self.poll_interval)
        finally:
            logger.info("Queue processor stopped")

    def stop(self):
        """Stop the processor loop."""
        self._running = False
