"""Operator-only local command line utilities. No question editor is exposed on LAN."""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from config import DATABASE, ROOT
from database import Store
from services.assets import prepare_assets, validate_assets
from services.questions import import_bank,replace_bank


def main():
    parser = argparse.ArgumentParser(description='Bible Race local operator utilities')
    parser.add_argument('command', choices=('init', 'prepare-assets', 'validate-assets', 'import-questions','replace-questions'))
    parser.add_argument('path', nargs='?')
    args = parser.parse_args()
    store = Store(DATABASE)
    if args.command == 'prepare-assets':
        report = prepare_assets()
        print(f"Prepared {len(report['files'])} artwork files; originals preserved.")
    elif args.command == 'validate-assets':
        errors = validate_assets()
        print('\n'.join(errors) if errors else 'Artwork and local Socket.IO client validated.')
        return bool(errors)
    elif args.command in ('import-questions','replace-questions'):
        load=replace_bank if args.command=='replace-questions' else import_bank
        report = load(store, args.path or ROOT / 'question bank.json')
        (ROOT / 'data/question_import_report.json').write_text(json.dumps(report, indent=2), encoding='utf-8')
        print(f"Imported: {report['imported']}; duplicates: {len(report['duplicates'])}; invalid: {len(report['invalid'])}")
        print('Report: data/question_import_report.json')
    else:
        print('SQLite schema initialized.')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
