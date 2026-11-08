"""
Logging utilities for RobotExecution.

This module provides helper functions for setting up logging that writes
to both file and the RobotExecution.console_log field.
"""

import logging
import os
from logging.handlers import RotatingFileHandler
from pathlib import Path

from ..models import RobotExecution
from .console_logger import ConsoleLogHandler


def setup_execution_logging(execution: RobotExecution):
    """
    Set up logging for a robot execution.
    
    Creates loggers that write to:
    1. The execution's console_log field (via ConsoleLogHandler)
    2. A rotating file in the execution's work directory
    
    Returns the robot logger configured with both handlers.
    """
    work_dir = execution.work_dir
    robot_name = execution.robot.name
    
    # Ensure work directory exists
    os.makedirs(work_dir, exist_ok=True)
    
    # Create the robot-specific logger
    robot_logger = logging.getLogger(f"robot.{robot_name}")
    robot_logger.setLevel(logging.INFO)
    
    # Avoid adding duplicate handlers
    if robot_logger.handlers:
        return robot_logger
    
    # Add console log handler (writes to database)
    console_handler = ConsoleLogHandler(execution)
    console_formatter = logging.Formatter(
        "%(asctime)s | %(levelname)s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S"
    )
    console_handler.setFormatter(console_formatter)
    robot_logger.addHandler(console_handler)
    
    # Add file handler (writes to robot.log)
    log_file = os.path.join(work_dir, "robot.log")
    file_handler = RotatingFileHandler(
        log_file,
        maxBytes=5 * 1024 * 1024,  # 5 MB
        backupCount=3,
        encoding="utf-8",
    )
    file_formatter = logging.Formatter(
        "%(asctime)s | %(levelname)s | %(message)s"
    )
    file_handler.setFormatter(file_formatter)
    robot_logger.addHandler(file_handler)
    
    return robot_logger


def log_exception(execution: RobotExecution, exception: Exception, logger=None):
    """
    Log an exception with full traceback to console_log.
    
    This ensures that even if the exception is caught and re-raised,
    the error details are preserved in the execution's console_log.
    """
    import traceback
    
    if logger is None:
        logger = logging.getLogger("robots")
    
    # Get the traceback as a string
    tb_str = traceback.format_exc()
    
    # Log to both console_log and file logger
    execution.append_console_log(f"ERROR: {type(exception).__name__}: {exception}")
    execution.append_console_log(f"Traceback:\n{tb_str}")
    execution.save_console_log()
    
    logger.error(f"Execution {execution.id} failed: {exception}")
    logger.error(f"Traceback:\n{tb_str}")
