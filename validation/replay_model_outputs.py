"""Offline regression of the earlier real model outputs. No API calls."""
import argparse,json,tempfile
from pathlib import Path
from src.trial_ai import route,render
from src.what_if import Trial
from validation.check_trial_browser import verify
from validation.build_trial_snapshot import build

def main(rawdir):
    root=Path(__file__).resolve().parent
    rows=json.loads((root/"recorded_model_outputs_20261223.json").read_text())
    with tempfile.TemporaryDirectory() as td:
        cases=build(rawdir,Path(td)/"snapshot.json");by={c["id"]:c for c in cases}
        for record in rows:
            c=by[record["case_id"]];trial=Trial(c,cases,rawdir)
            outcome=route(trial,record["question"],record["calls"][0]["arguments"])
            expected=record["expected"]
            if isinstance(expected,list):
                assert outcome["executed"] and verify(c,rawdir,outcome,expected)
                choice=record["model_choice"];_,ok=render(outcome["comparison"],choice["focus"],choice["preferred"])
                assert ok
            else:
                assert not outcome["executed"] and outcome["decision"]==expected
            print(c["id"],"PASS (captured output, not a new API request)")
        b=Trial(by["B"],cases,rawdir).compare([{"delay_minutes":120,"stop_label":None,"move_later":0}])
        assert b["rows"][2]["new_risk_original"]==2
        print("7 captured outputs replayed; B +120min risk=2; zero model requests.")
if __name__=="__main__":
    parser=argparse.ArgumentParser();parser.add_argument("rawdir",type=Path);a=parser.parse_args();main(a.rawdir)
