"""Preflight TASC coverage, freeze a seven-group plan, and run an audited FN pilot."""
import argparse
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))

from pipeline.common import write_json
from pipeline.fn_ablation import default_plan, preflight, run_pilot, select_scenarios, jobs_for


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    sub=parser.add_subparsers(dest='command',required=True)
    p=sub.add_parser('preflight');p.add_argument('--output',type=Path,required=True);p.add_argument('--workers',type=int,default=4)
    p=sub.add_parser('select');p.add_argument('--preflight',type=Path,required=True);p.add_argument('--output',type=Path,required=True)
    p.add_argument('--count',type=int,default=12);p.add_argument('--repetitions',type=int,default=100)
    p=sub.add_parser('run');p.add_argument('plan',type=Path);p.add_argument('--output',type=Path,required=True);p.add_argument('--workers',type=int,default=8)
    args=parser.parse_args()
    try:
        if getattr(args,'workers',1)<1: raise ValueError('workers must be positive')
        if args.command=='preflight': return preflight(args.output,args.workers)
        if args.command=='select':
            if args.output.exists(): raise ValueError('Plan exists; choose a new path')
            selected,detail=select_scenarios(args.preflight,args.count)
            plan=default_plan(selected,args.repetitions)
            jobs=jobs_for(plan)
            args.output.parent.mkdir(parents=True,exist_ok=True)
            write_json(args.output,plan)
            write_json(args.preflight/'selection.json',detail)
            print(f'{len(selected)} scenarios, {len(jobs)} runs: {args.output}')
            return 0
        return run_pilot(args.plan,args.output,args.workers)
    except (ValueError,KeyError,OSError) as error:
        parser.exit(2,f'FN pilot: {error}\n')


if __name__=='__main__': sys.exit(main())
