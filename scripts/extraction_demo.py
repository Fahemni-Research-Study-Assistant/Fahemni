"""Run from the repository root: python -m scripts.extraction_demo ..."""

import argparse
import json

from rq.serializers import JSONSerializer

from backend.src.services.demo_worker import DemoWorker
from backend.src.services.job_queue import (
    connection,
    enqueue_demo,
    extraction_queue,
    job_status,
)


def main():
    parser = argparse.ArgumentParser(description="Synthetic Week 1 extraction queue demo")
    commands = parser.add_subparsers(dest="command", required=True)
    submit = commands.add_parser("submit")
    submit.add_argument("paper_id")
    status = commands.add_parser("status")
    status.add_argument("job_id")
    worker = commands.add_parser("worker")
    worker.add_argument("--burst", action="store_true")
    args = parser.parse_args()
    if args.command == "submit":
        job = enqueue_demo(args.paper_id)
        print(json.dumps({"job_id": job.id, "status": job.get_status().value}))
    elif args.command == "status":
        print(json.dumps(job_status(args.job_id), indent=2))
    else:
        DemoWorker(
            [extraction_queue()], connection=connection(), serializer=JSONSerializer,
            log_job_description=False,
        ).work(burst=args.burst)


if __name__ == "__main__":
    main()

