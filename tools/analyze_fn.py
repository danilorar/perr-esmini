"""Audit a saved single-FN run without modifying the run or the simulation."""
import argparse
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from pipeline.fn_audit import audit_run, write_bundle


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('run', type=Path)
    parser.add_argument('--output', type=Path, required=True, help='new directory outside the source run')
    args = parser.parse_args()
    try:
        bundle = audit_run(args.run)
        write_bundle(bundle, args.output, forbidden=args.run)
    except (ValueError, KeyError, OSError) as error:
        parser.exit(2, f'FN audit: {error}\n')
    report = bundle['report']
    print(f'{report["status"]}: {report["statistics"]["target_frames"]} target frames; '
          f'{len(report["issues"])} issues. Report: {args.output / "audit.json"}')
    return {'passed': 0, 'failed': 1, 'incomplete': 2}[report['status']]


if __name__ == '__main__':
    sys.exit(main())
