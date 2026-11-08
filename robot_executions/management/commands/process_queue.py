"""
Management command to run the queue processor.

Usage:
    python manage.py process_queue [--once] [--poll-interval SECONDS]
"""

from django.core.management.base import BaseCommand, CommandError

from robot_executions.queue_processor import QueueProcessor


class Command(BaseCommand):
    help = 'Process queued robot executions'

    def add_arguments(self, parser):
        parser.add_argument(
            '--once',
            action='store_true',
            help='Process queued executions once and exit',
        )
        parser.add_argument(
            '--poll-interval',
            type=float,
            default=1.0,
            help='Seconds to wait between polling (default: 1.0)',
        )
        parser.add_argument(
            '--max-iterations',
            type=int,
            default=None,
            help='Maximum number of processing iterations (default: infinite)',
        )

    def handle(self, *args, **options):
        poll_interval = options.get('poll_interval', 1.0)
        max_iterations = options.get('max_iterations', None)
        once = options.get('once', False)

        processor = QueueProcessor(poll_interval=poll_interval)

        if once:
            self.stdout.write('Processing queued executions once...')
            processed = processor.run_once()
            self.stdout.write(f'Processed {processed} execution(s)')
        else:
            self.stdout.write(f'Starting queue processor (poll interval: {poll_interval}s)...')
            if max_iterations:
                self.stdout.write(f'Will run for {max_iterations} iterations')
            processor.run_loop(max_iterations=max_iterations)
            self.stdout.write('Queue processor stopped')
