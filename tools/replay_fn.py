"""Validate existing FN plugins using fixed geometry or a saved geometry sequence."""
import argparse
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from pipeline.fn_audit import read_json, write_bundle
from pipeline.fn_validation import fixed_geometry, replay_run


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='command', required=True)
    run = sub.add_parser('run', help='replay saved geometry; same seed checks recorded FN flags')
    run.add_argument('run', type=Path)
    run.add_argument('--seed', type=int, help='omit to reproduce the recorded seed')
    run.add_argument('--output', type=Path, required=True)
    fixed = sub.add_parser('fixed', help='fixed-geometry stationary rate and transition checks')
    fixed.add_argument('--config', type=Path, required=True)
    fixed.add_argument('--range-m', type=float, default=20)
    fixed.add_argument('--bearing-deg', type=float, default=0)
    fixed.add_argument('--frames', type=int, default=20000)
    fixed.add_argument('--seeds', type=int, default=8, help='independent seeds 0..N-1')
    fixed.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    try:
        if args.command == 'run':
            bundle = replay_run(args.run, args.seed)
        else:
            bundle = fixed_geometry(read_json(args.config), args.range_m, args.bearing_deg, args.frames, args.seeds)
        write_bundle(bundle, args.output, forbidden=args.run if args.command == 'run' else None)
    except (ValueError, KeyError, OSError) as error:
        parser.exit(2, f'FN validation: {error}\n')
    status = bundle['report']['status']
    print(f'{status}: {bundle["report"]["mode"]}. Report: {args.output / "audit.json"}')
    return 0 if status == 'passed' else 1 if status == 'failed' else 2


if __name__ == '__main__':
    sys.exit(main())
