"""
Console log handler for RobotExecution.

This module provides a custom logging handler that writes log messages
to the RobotExecution.console_log field in the database, allowing users
to see execution progress and errors in real-time.
"""

import logging
import sys
from contextlib import contextmanager
from io import StringIO


class ConsoleLogHandler(logging.Handler):
    """
    Custom logging handler that writes log messages to RobotExecution.console_log.
    
    Each log entry includes a timestamp and the log message.
    Messages are buffered and flushed periodically to avoid excessive database writes.
    """

    def __init__(self, execution):
        super().__init__()
        self.execution = execution
        self.buffer = []
        self.flush_threshold = 5  # Flush after every 5 log messages

    def emit(self, record):
        """Append the logged message to console_log buffer."""
        try:
            msg = self.format(record)
            self.buffer.append(msg)
            
            # Flush buffer periodically
            if len(self.buffer) >= self.flush_threshold:
                self.flush_buffer()
        except Exception:
            self.handleError(record)

    def flush_buffer(self):
        """Append buffered messages to console_log and persist to database."""
        if self.buffer:
            try:
                for msg in self.buffer:
                    self.execution.append_console_log(msg)
                self.execution.save_console_log()
                self.buffer = []
            except Exception:
                # Silently ignore save errors to avoid breaking execution
                pass

    def flush(self):
        """Flush any remaining buffered messages."""
        try:
            self.flush_buffer()
        except Exception:
            pass
        super().flush()

    def close(self):
        """Ensure all buffered messages are written before closing."""
        try:
            self.flush_buffer()
        except Exception:
            pass
        super().close()


@contextmanager
def capture_output():
    """
    Context manager that captures stdout and stderr.
    
    Yields StringIO objects for stdout and stderr that can be read
    after the context exits.
    """
    stdout_capture = StringIO()
    stderr_capture = StringIO()
    old_stdout, old_stderr = sys.stdout, sys.stderr
    
    try:
        sys.stdout, sys.stderr = stdout_capture, stderr_capture
        yield stdout_capture, stderr_capture
    finally:
        sys.stdout, sys.stderr = old_stdout, old_stderr


def get_captured_output(stdout_capture, stderr_capture):
    """Get captured output as a formatted string."""
    lines = []
    stdout_str = stdout_capture.getvalue()
    stderr_str = stderr_capture.getvalue()
    
    if stdout_str:
        lines.append(f"--- stdout ---\n{stdout_str.rstrip()}")
    if stderr_str:
        lines.append(f"--- stderr ---\n{stderr_str.rstrip()}")
    
    return "\n".join(lines) if lines else None
