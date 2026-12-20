"""Run with unittest and the normal test extra. Includes a real MCP subprocess."""
import ast
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import time
import unittest
from unittest.mock import patch
import xml.etree.ElementTree as ET

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from civ6_fair_mcp.mp_snapshot import Reader, Unavailable, latest, project
from civ6_fair_mcp.multiplayer import distance

ROOT = Path(__file__).resolve().parents[1]
MOD = ROOT / "multiplayer/Civ6FairMP"
LUA = (MOD / "Civ6FairMP.lua").read_text("utf-8")
HEADER = b"[141.099] Civ6FairMP: C6MP1|"


def run_lua(script):
    from lupa import LuaRuntime
    return LuaRuntime().execute(script)


def raw():
    return dict(ok=True, schema=1, mode="network", turn=15, player_id=3, active_turn=True,
                width=80, height=50, wrap_x=True, player={"gold":88}, units=[], cities=[],
                tiles=[dict(x=x,y=0,revealed=True,visible=True) for x in (0,1,79)])


def frame(data, seq=1):
    wire = json.dumps(data).encode().replace(b"%",b"%25")
    chunks = [wire[i:i+680] for i in range(0,len(wire),680)]
    records = [f"B|{seq}|{len(wire)}".encode()]
    records += [f"D|{seq}|{i}|".encode()+b for i,b in enumerate(chunks,1)]
    records.append(f"E|{seq}|{len(chunks)}".encode())
    return b"".join(HEADER+r+b"\r\n" for r in records)


class Protocol(unittest.TestCase):
    def test_files(self):
        manifest = ET.parse(MOD / "Civ6FairMP.modinfo")
        self.assertEqual(manifest.findtext("Properties/AffectsSavedGames"),"0")
        for node in manifest.findall("Files/File"):
            self.assertTrue((MOD/node.text).is_file())
        ET.parse(MOD / manifest.findtext("InGameActions/AddUserInterfaces/File"))
        for key in ("RequestOperation","RequestCommand","RequestAction","Network.Send","GetResourceType("):
            self.assertNotIn(key,LUA)

    def test_unauthorized_fields(self):
        data = raw()
        data.update(units=[{"owner_id":4,"name":"PRIVATE"}],cities=[{"owner_id":1}],
                    civilizations=[{"met":False,"id":2,"name":"PRIVATE"}],
                    own_resources=[{"unlocked":False,"id":"RESOURCE_OIL"}])
        data["tiles"][0].update(resource="RESOURCE_OIL", units=[{"detected":False,"name":"PRIVATE"}],
            city=dict(visible=True,owner_id=9,x=0,y=0,id=90,production="PRIVATE",buildings=["PRIVATE"]))
        data["tiles"][1].update(visible=False,terrain="PRIVATE")
        result=project(latest(frame(data))[0])
        self.assertEqual(len(result["tiles"]),2)
        self.assertNotIn("PRIVATE",str(result))
        self.assertNotIn("RESOURCE_OIL",str(result))
        self.assertEqual(result["units"],[])

    def test_chunk_order_length_partial_reset_and_wrong_context(self):
        good=frame(raw())
        for bad in (good[:-4],good.replace(b"D|1|1|",b"D|1|2|"),
                    good.replace(b'"gold": 88',b'"gold": 999'),
                    HEADER+b"X|closed\n",HEADER+b"X|loading\n"):
            with self.assertRaises(Unavailable):
                latest(good+bad)
        with self.assertRaises(Unavailable):
            latest(good.replace(b"Civ6FairMP:",b"Chat: Civ6FairMP:"))
        self.assertEqual(project(latest(good+b"other output\n")[0])["turn"],15)
        self.assertEqual(project(latest(good.replace(b"[141.099] ", b""))[0])["turn"],15)

    def test_stale_rotation_and_truncation(self):
        with TemporaryDirectory() as temp:
            f=Path(temp)/"Lua.log"
            reader=Reader(f)
            with self.assertRaisesRegex(Unavailable,"log_not_found"):
                reader.read()
            f.write_bytes(frame(raw()))
            self.assertEqual(reader.read()["turn"],15)
            with patch("time.monotonic",return_value=time.monotonic()+100):
                with f.open("ab") as out:
                    out.write(b"another UI mod\n")
                with self.assertRaisesRegex(Unavailable,"stale_export"):
                    reader.read()
            f.write_bytes(b"")
            with self.assertRaisesRegex(Unavailable,"no_export"):
                reader.read()
            f.write_bytes(frame(dict(raw(),turn=2,player_id=7)))
            self.assertEqual(reader.read()["player_id"],7)
            os.utime(f,(0,0))
            with self.assertRaisesRegex(Unavailable,"stale_log"):
                reader.read()

    def test_mapping_and_duplicate_across_batches(self):
        data=raw()
        data["tiles"]=[dict(x=i%80,y=i//80,revealed=True,visible=True) for i in range(513)]
        self.assertEqual(len(project(latest(frame(data))[0])["tiles"]),513)
        data["tiles"][-1] = data["tiles"][0]
        with self.assertRaises(ValueError):
            project(latest(frame(data))[0])
        self.assertEqual(distance(0,0,79,0,80),1)
        self.assertEqual(distance(0,0,79,0,0),79)
        for y in (14,15):
            self.assertEqual(sum(distance(10,y,a,b,0)<=8 for a in range(23) for b in range(25)),217)


class Mod(unittest.TestCase):
    def simulate(self, tail):
        # Reuse the original project's adversarial engine, without importing pytest.
        module = ast.parse((ROOT/"tests/test_queries.py").read_text("utf-8"))
        engine = next(ast.literal_eval(n.value) for n in module.body if isinstance(n,ast.Assign)
                      and getattr(n.targets[0],"id",None)=="ENGINE")
        script = engine + r"""
local output={}
print=function(s) output[#output+1]="[123.321] Civ6FairMP: "..s.."\r\n" end
settings.multiplayer=true
GameConfiguration.IsNetworkMultiplayer=function() return settings.multiplayer end
GameConfiguration.IsPlayByCloud=function() return settings.cloud==true end
Map.GetGridSize=function() return 3,1 end
Map.GetPlotByIndex=function(i) return plots[i] end
ContextPtr={SetUpdate=function(self,f) tick=f end,SetShutdown=function(self,f) shutdown=f end}
local seen={IsDelayedDeath=function() return false end, GetOwner=function() return 5 end,
    GetID=function() return 66 end,GetX=function() return 2 end,GetY=function() return 0 end,
    GetUnitType=function() return 0 end,GetName=function() return "测试|100%军团" end}
local stealth=setmetatable({},{__index=function() counts.hidden_reads=counts.hidden_reads+1 error("stealth") end})
visibility.IsUnitVisible=function(self,u) return u==seen end
MapLayers={ANY=0}
Units={GetUnitsInPlotLayerID=function(x,y,layer) assert(x==2) return {seen,stealth} end}
local d={HasMet=function(self,id) return id==6 end,IsAtWarWith=function() return true end}
Players[0].GetDiplomacy=function() return d end
PlayerManager={GetWasEverAliveMajors=function() return {
  {GetID=function() return 6 end},{GetID=function() return 8 end}} end}
PlayerConfigurations=setmetatable({[6]={GetCivilizationTypeName=function() return "CIVILIZATION_CHINA" end,
    GetLeaderTypeName=function() return "LEADER_QIN" end}}, {__index=function()
    counts.foreign_reads=counts.foreign_reads+1 error("unmet") end})
local function rows(t)
   return setmetatable(t,{__call=function() return function(_,k) if not k then return t[0] end end end})
end
GameInfo.Technologies=rows(GameInfo.Technologies)
GameInfo.Technologies[0].Index=0
local tech=Players[0]:GetTechs()
tech.CanResearch=function() return true end
Players[0].GetTechs=function() return tech end
""" + "\ndo\n" + LUA + "\nend\n" + tail + r"""
assert(counts.hidden_reads==0 and counts.foreign_reads==0 and counts.raw_resources==0)
return table.concat(output)
"""
        return run_lua(script).encode()

    def test_actual_lua_to_projection(self):
        log=self.simulate("tick(2)")
        self.assertIn(b"D|1|2|",log)
        result=project(latest(log)[0])
        self.assertEqual(result["player"]["gold"],100)
        self.assertEqual(result["research"][0]["id"],"TECH_POTTERY")
        self.assertEqual([i["id"] for i in result["civilizations"]],[6])
        self.assertEqual(len(result["tiles"]),1)
        tile=result["tiles"][0]
        self.assertEqual(tile["resource"],"RESOURCE_IRON")
        self.assertEqual([u["name"] for u in tile["units"]],["测试|100%军团"])

    def test_actual_lua_refresh_and_denial(self):
        log=self.simulate("tick(2) settings.turn=13 settings.resource_unlocked=false tick(12)")
        result=project(latest(log)[0])
        self.assertEqual(result["turn"],13)
        self.assertNotIn("resource",result["tiles"][0])
        for change in ("settings.observer=1","settings.alive=false","settings.human=false",
                       "settings.hotseat=true","settings.cloud=true","settings.multiplayer=false",
                       "settings.automation=true","settings.editor=true","settings.me=-1",
                       "visibility.IsVisible=nil"):
            with self.subTest(change=change):
                with self.assertRaisesRegex(Unavailable,"not_network_player"):
                    latest(self.simulate("tick(2) "+change+" tick(2)"))
        with self.assertRaisesRegex(Unavailable,"closed"):
            latest(self.simulate("tick(2) shutdown()"))
        with self.assertRaisesRegex(Unavailable,"loading"):
            latest(self.simulate("tick(2) Events.LocalPlayerChanged.Fire()"))

    def test_view_changes_and_yields(self):
        game = self.simulate("""
GameCapabilities={HasCapability=function() return true end}
GameInfo.Yields=rows({[0]={Index=0,YieldType="YIELD_FOOD"}})
plots[2].GetYield=function() return 4 end
tick(2)
""")
        self.assertEqual(project(latest(game)[0])["tiles"][0]["yields"],{"YIELD_FOOD":4})
        game = self.simulate("tick(2) visibility.IsVisible=function() return false end tick(11)")
        self.assertEqual(project(latest(game)[0])["tiles"],[])

    def test_single_player_gate_is_unchanged(self):
        from civ6_fair_mcp.queries import build_player_query
        from civ6_fair_mcp.lua_common import wrap
        for template in (build_player_query("test123"), wrap("error('MUST NOT RUN')","test123")):
            self.assertIn("GameConfiguration.IsAnyMultiplayer() ~= false",template)


class Stdio(unittest.IsolatedAsyncioTestCase):
    async def test_real_client(self):
        with TemporaryDirectory() as tmp:
            path=Path(tmp)/"Lua.log"
            p=StdioServerParameters(command=sys.executable, args=["-B","-m","civ6_fair_mcp.multiplayer",
                "--log",str(path)],env={"PYTHONPATH":str(ROOT/"src"),"PYTHONUTF8":"1"})
            async with stdio_client(p) as (r,w), ClientSession(r,w) as client:
                await client.initialize()
                tools=(await client.list_tools()).tools
                self.assertEqual({t.name for t in tools},{"get_rules","get_player_state","get_game_status",
                    "get_visible_map","observe_area","wait_for_change","inspect_game","get_diplomacy","list_options"})
                self.assertTrue(all(t.annotations.readOnlyHint for t in tools))

                async def call(name,**kw):
                    r=await client.call_tool(name,kw)
                    self.assertFalse(r.isError,str(r))
                    return r.structuredContent
                self.assertEqual((await call("get_game_status"))["error"],"log_not_found")
                path.write_bytes(Mod().simulate("tick(2)"))
                self.assertEqual((await call("get_game_status"))["turn"],12)
                self.assertEqual((await call("get_diplomacy"))["civilizations"][0]["id"],6)
                self.assertEqual((await call("get_visible_map"))["tiles"][0]["units"][0]["name"],"测试|100%军团")
                self.assertEqual((await call("list_options",kind="research"))["options"][0]["id"],"TECH_POTTERY")
                self.assertTrue((await call("get_rules"))["read_only"])
                self.assertEqual((await call("inspect_game",category="cities"))["items"],[])
                path.write_bytes(frame(raw()))
                self.assertEqual((await call("get_player_state"))["player"]["gold"],88)
                page=await call("get_visible_map", limit=2)
                token=page["snapshot_id"]
                self.assertEqual((await call("get_visible_map",offset=2,snapshot_id=token))["tiles"][0]["x"],79)
                self.assertEqual(len((await call("observe_area",x=0,y=0,radius=1))["tiles"]),3)
                self.assertFalse((await call("wait_for_change",timeout_ms=10))["changed"])
                path.write_bytes(frame(dict(raw(),turn=16)))
                self.assertTrue((await call("wait_for_change",snapshot_id=token))["changed"])
                self.assertEqual((await call("get_visible_map",offset=2,snapshot_id=token))["error"],"snapshot_changed")
                for name in ("act","run_lua"):
                    self.assertTrue((await client.call_tool(name,{})).isError)
                path.write_bytes(HEADER+b"X|closed\n")
                self.assertEqual((await call("get_game_status"))["error"],"closed")


if __name__=="__main__":
    unittest.main()
