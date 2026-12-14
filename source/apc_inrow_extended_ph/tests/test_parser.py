import importlib.util, sys, types, unittest
from pathlib import Path
# Test doubles only; real API compatibility must be verified on Checkmk.
for name in ('cmk','cmk.agent_based','cmk.agent_based.v2'):
    sys.modules[name]=types.ModuleType(name)
m=sys.modules['cmk.agent_based.v2']
for name in ('CheckPlugin','SNMPSection','SNMPTree','Service','Result','Metric'):
    setattr(m,name,lambda *a,**kw:(a,kw))
m.State=types.SimpleNamespace(OK=0,UNKNOWN=3)
m.startswith=lambda *a:a
p=next(Path(__file__).resolve().parents[1].glob('local/**/apc_inrow_extended.py'))
spec=importlib.util.spec_from_file_location('plugin',p); plugin=importlib.util.module_from_spec(spec);spec.loader.exec_module(plugin)
class Tests(unittest.TestCase):
    def test_scale(self):
        s=plugin.parse([[['Cool Output','38','kW','10']],[],[]]);self.assertEqual(s[('status','Cool Output','kW')],3.8)
    def test_invalid(self):
        self.assertEqual(plugin.parse([[['x','','W','1'],['y','2','W','0'],['z','nan','W','1']],[],[]]),{})
    def test_conflict(self):
        self.assertEqual(plugin.parse([[['x','1','W','1'],['x','2','W','1']],[],[]]),{})
    def test_metric(self):
        s=plugin.parse([[['Cool Output','38','kW','10']],[],[]]);self.assertIn((('apc_cooling_output_w',3800.0),{}),list(plugin.check('Capacity',s)))
    def test_no_discovery(self):
        self.assertEqual(list(plugin.discover({})),[])
if __name__=='__main__':unittest.main()
