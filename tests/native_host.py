"""Isolated native-window QA host. Not a normal game launcher."""
import sys
import logging
import argparse
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from app import create_app
from services.desktop import run_desktop

if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--database',type=Path,default=ROOT/'test-results/native-window.db')
    parser.add_argument('--port',type=int,default=8877)
    parser.add_argument('--debug-port',type=int,default=8878)
    args=parser.parse_args()
    logging.getLogger('werkzeug').setLevel(logging.ERROR)
    app,io=create_app(args.database)
    app.config.update(RUNNING_PORT=args.port,ALLOW_SHUTDOWN=True)
    run_desktop(app,io,args.port,hidden=True,debug_port=args.debug_port,
                profile_path=args.database.with_suffix('.profile'))
