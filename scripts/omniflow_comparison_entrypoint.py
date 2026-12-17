"""Run exactly one comparison case behind the existing isolation preflight."""
import sys
from rehearsal import start_services
from release_qa.omniflow_comparison import run_case

if __name__ == '__main__':
    if len(sys.argv) != 2 or sys.argv[1] not in {'open','closed'}:
        raise SystemExit(2)
    raise SystemExit(start_services(lambda directory:run_case(sys.argv[1],directory+'/runs')))
