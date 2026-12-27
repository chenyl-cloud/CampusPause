"""Export only the arithmetic contract from the pinned offline d387fe2 tree.
Run with cwd and PYTHONPATH equal to that clean archive. No provider or student data.
"""
import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from campuspause import agent, preview
from scripts import assess, challenges, replay61

records = {}
def pin(value):
    return hashlib.sha256(json.dumps(value,sort_keys=True,ensure_ascii=False).encode()).hexdigest()

def capture(facts, energy, sky):
    result=original(facts,energy,sky)
    inputs=[facts, {k: energy.get(k) for k in ("short_first","retrospective")} if energy else None,
            {"wet":sky["wet"]} if sky else None]
    assert original(*inputs)==result
    records[active]["examples"].append(dict(args=inputs,expected=pin(result)))
    return result

def start(key, task):
    global active
    active=key
    records[key]=dict(input_sha256=pin(task),examples=[])

original=agent.plan
agent.plan=preview.plan=capture
for tag in ("blind","fresh"):
    for task in challenges.frozen(tag+"_inputs"):
        start(tag+"/"+task["id"],task)
        challenges.run_case(task)
with TemporaryDirectory() as folder:
    for task in assess.scenario_list(True):
        start("extended/"+task["case"], task)
        assess.run_case(task,0,Path(folder) if task.get("fault")=="model" else assess.MODELS)
execute = replay61.blind61._execute_task
def begin(task,*args,**kwargs):
    start("v61/"+task["id"],task)
    return execute(task,*args,**kwargs)
replay61.blind61._execute_task=begin
replay61.replay()
assert len(records)==82
print(json.dumps(records,ensure_ascii=False,indent=1))
