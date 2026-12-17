"""Fixed private UI rehearsal, always using the existing isolation preflight."""
from rehearsal import start_services
from release_qa.omniflow_ui_demo import run_ui_rehearsal


if __name__ == '__main__':
    raise SystemExit(start_services(lambda directory: run_ui_rehearsal(directory + '/runs')))
