"""Compare actual local check executions in isolated, fictional projects."""

import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

DRIVER = r'''
import contextlib,io,json,pathlib,sys
sys.path.insert(0,sys.argv[1])
from chef.mission import state
root=pathlib.Path.cwd(); adapter=root/'.claude/orchestrator';adapter.mkdir(parents=True)
(adapter/'adapter.json').write_text(json.dumps({'schema':1,'paths':{'stateDir':'state'},'verify':{'grades':['pytest-pass']}}))
(root/'state').mkdir();(root/'state/ACTIVE').write_text(json.dumps({'id':'orchard','session':'owner','runtime':'claude'}))
with contextlib.redirect_stdout(io.StringIO()):
 assert state.main(['init'])==0
 assert state.main(['unit','add','U1','--goal','Check fictional inputs','--files','one.txt','--done','Checks pass','--verify','plan','--timebox','5','--forbid','publish'])==0
 assert state.main(['unit','set','U1','--status','doing'])==0
 for name in ['one.txt','two.txt']:(root/name).write_text('initial')
 (root/'check.py').write_text("from pathlib import Path\nimport sys\np=Path(sys.argv[1]);p.write_text(p.read_text()+'x' if p.exists() else 'x')\n")
 commands=[{'id':'first','argv':[sys.executable,'check.py','count-one'],'inputs':['one.txt'],'outputs':[],'reusable':True},
           {'id':'second','argv':[sys.executable,'check.py','count-two'],'inputs':['two.txt'],'outputs':[],'reusable':True,'independent':True}]
 (root/'plan.json').write_text(json.dumps({'grade':'pytest-pass','inputs':['one.txt','two.txt'],'environment':{'target':'fictional'},'commands':commands}))
 assert state.main(['verify','U1','--plan',str(root/'plan.json')])==0
 (root/'one.txt').write_text('changed')
 assert state.main(['verify','U1','--plan',str(root/'plan.json')])==0
 path=json.loads((root/'state/orchard/verification/U1.latest.json').read_text())['receipt']
 receipt=json.loads(pathlib.Path(path).read_text())
print(json.dumps({'secondVerification':receipt['executionCounts'],'checkExecutions':{'first':len((root/'count-one').read_text()),'second':len((root/'count-two').read_text())},'modelCalls':0}))
'''


def measure(package):
    package = package.resolve(strict=True)
    if not (package / "chef/verification/runner.py").is_file():
        raise ValueError("provide a Chef package source root")
    with tempfile.TemporaryDirectory(prefix="fictional-reuse-benchmark-") as directory:
        base = Path(directory)
        root = base / "project"
        root.mkdir()
        environment = dict(os.environ)
        for name in ("HOME", "USERPROFILE", "APPDATA", "LOCALAPPDATA", "CODEX_HOME", "CLAUDE_CONFIG_DIR",
                     "GROK_HOME", "CHEF_WORKERS_HOME", "HAN_ADAPTERS_DIR"):
            path = base / name.lower()
            path.mkdir()
            environment[name] = str(path)
        environment.update(PYTHONUTF8="1", PYTHONDONTWRITEBYTECODE="1")
        result = subprocess.run([sys.executable, "-I", "-B", "-c", DRIVER, str(package)], cwd=root,
                                env=environment, capture_output=True, encoding="utf-8", timeout=60)
        if result.returncode:
            raise RuntimeError(result.stderr[-4000:])
        return json.loads(result.stdout)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--before", required=True, type=Path)
    parser.add_argument("--after", required=True, type=Path)
    args = parser.parse_args()
    print(json.dumps({"before": measure(args.before), "after": measure(args.after),
                      "limits": "Local check executions only; not provider token or quota savings."}, indent=2))


if __name__ == "__main__":
    main()
