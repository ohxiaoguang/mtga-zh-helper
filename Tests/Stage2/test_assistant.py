import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from scripts import assistant as a


class SessionTests(unittest.TestCase):
    cards={1:("FIN","210",5,"5","Traveling Chocobo","旅行陆行鸟"),
           2:("FIN","2",3,"1","Second","第二")}

    def test_nested_and_disconnect(self):
        m=a.Monitor()
        m.parse('{"EventName":"BotDraft_FIN_2025"}')
        s=json.dumps({"Payload":json.dumps(dict(PackCards="1,2",SelfPack=2,SelfPick=4))})
        event=m.parse("notify "+s)
        self.assertEqual((event["ids"], event["fmt"]),([1,2],"QuickDraft"))
        self.assertIsNone(m.parse(s))
        self.assertEqual(m.parse("ConnectionLost")["kind"],"offline")
        self.assertIsNone(m.parse("ConnectionLost"))
        self.assertEqual(m.parse("Reconnected")["kind"],"online")
        self.assertEqual(m.parse("DraftComplete")["kind"],"hide")

    def test_leave_and_resume_same_draft(self):
        m=a.Monitor()
        pack='{"DraftPack":[1,2],"PackNumber":1,"PickNumber":3}'
        m.parse('{"EventName":"BotDraft_FIN_2025"}')
        m.parse('{"PickGrpId":2}')
        before=m.parse(pack)
        self.assertIsNone(m.parse('{"fromSceneName":"Draft","toSceneName":"Draft"}'))
        self.assertIsNone(m.parse(pack))
        m.parse('{"DraftPack":[')
        self.assertEqual(m.parse('SceneChange {"fromSceneName":"Draft","toSceneName":"Home"}'),{"kind":"hide"})
        self.assertIsNone(m.parse(pack))
        self.assertEqual(m.parse("ConnectionLost"),{"kind":"offline"})
        self.assertEqual(m.parse("Reconnected"),{"kind":"online"})
        m.parse('{"fromSceneName":"Home","toSceneName":"EventLanding"}')
        self.assertIsNone(m.parse(pack))
        m.parse('{"fromSceneName":"EventLanding","toSceneName":"Draft"}')
        self.assertEqual(m.parse(pack),before)
        self.assertEqual(before["picked"],[2])
        self.assertEqual(before["fmt"],"QuickDraft")

    def test_scene_change_without_pack_and_malformed_events(self):
        m=a.Monitor()
        leave='{"fromSceneName":"Draft","toSceneName":"EventLanding"}'
        self.assertEqual(m.parse(leave),{"kind":"hide"})
        self.assertIsNone(m.parse('{"DraftPack":[1]}'))
        m.parse('{"fromSceneName":"EventLanding","toSceneName":"Draft"}')
        self.assertEqual(m.parse('{"DraftPack":[1]}')["kind"],"pack")
        for bad in ('Home', '{"toSceneName":"Home"}', '{"fromSceneName":"Draft","toSceneName":null}',
                    '{"fromSceneName":"Draft","toSceneName":}'):
            self.assertIsNone(m.parse(bad))
        self.assertEqual(m.parse('{"DraftPack":[2]}')["kind"],"pack")
        self.assertEqual(m.parse(leave),{"kind":"hide"})

    def test_home_invalidates_pending_rating_result(self):
        from threading import Event
        started,release=Event(),Event()
        emitted=[]
        def ratings(*args):
            started.set()
            release.wait(3)
            return {},False
        def lines(_):
            yield '{"DraftPack":[1,2]}'
            self.assertTrue(started.wait(3))
            yield '{"fromSceneName":"Draft","toSceneName":"Home"}'
            release.set()
        with (patch.object(a,"config",return_value={}), patch.object(a,"cards",return_value=self.cards),
              patch.object(a,"lines",lines), patch.object(a,"ratings",ratings),
              patch("builtins.print",side_effect=lambda data,**kw: emitted.append(json.loads(data)["kind"])),
              a.ThreadPoolExecutor(max_workers=1) as pool, patch.object(a,"ThreadPoolExecutor",return_value=pool)):
            a.session()
        self.assertEqual(emitted,["pack","hide"])

    def test_color_inference(self):
        self.assertEqual(a.color_pair([1,2,1,2],self.cards),"WG")
        self.assertEqual(a.color_pair([1,2],self.cards),"")

    def test_sample_and_offline(self):
        row=dict(ever_drawn_game_count=199,ever_drawn_win_rate=.5)
        self.assertIsNone(a.metric(row,200))
        event=a.Monitor().parse('{"PickedCards":[1,2,1,2],"DraftPack":[1,2]}')
        with patch.object(a,"ratings",return_value=({"Traveling Chocobo":row},True)):
            result=a.render(event,self.cards,{"sample":100,"notes":True,"memo":{"旅行陆行鸟":"优先"}},True)
        self.assertIn("优先",result["rows"][0]["detail"])
        self.assertIn("50.0%",result["rows"][0]["stats"])
        self.assertIn("离线",result["footer"])

    def test_manual_deck(self):
        deck="Deck\r\n4 Traveling Chocobo (FIN) 210\r\n1 Other\r\n"
        result=a.convert(deck,self.cards,True)
        self.assertIn("4 旅行陆行鸟 (FIN) 210",result)
        self.assertEqual(a.convert(result,self.cards,False),deck)

    def test_cache(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(a,"CACHE",Path(tmp)):
            def write(url,path,*args):
                path.write_text('{"data":[{"name":"test"}]}')
            with patch.object(a,"download",side_effect=write) as fetch:
                for _ in range(2):
                    self.assertIn("test",a.ratings("FIN","PremierDraft")[0])
                self.assertEqual(fetch.call_count,1)

    def test_file_truncate_and_rotation(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(a.sys,"argv",["test","session","0"]):
            path=Path(tmp)/"test"
            path.write_text("initial event\n")
            lines=a.lines(path)
            self.assertIsNone(next(lines))
            self.assertEqual(next(lines),"initial event")
            path.write_text("new\n")
            self.assertIsNone(next(lines))
            self.assertEqual(next(lines),"new")
            path.rename(path.with_suffix(".old"))
            path.write_text("restart\n")
            self.assertIsNone(next(lines))
            self.assertEqual(next(lines),"restart")
            lines.close()

    def test_rank_and_fallback(self):
        row=(.50,.05,4,500)
        self.assertEqual(a.rank(row,None,False),.50)
        self.assertGreater(a.rank(row,(.62,.06,2,300),True),a.rank(row,None,True))
        self.assertEqual(a.rank(None,row,True),-1)

    def test_chinese_rating_labels(self):
        event = a.Monitor().parse('{"DraftPack":[1]}')
        self.assertEqual(a.render(event,self.cards,{"advanced":False},False)["legend"],"上手胜率")
        self.assertEqual(a.render(event,self.cards,{"colors":"WG"},False)["legend"].split(),
                         ["上手胜率","上手提升","平均抓位","WG胜率"])
        self.assertEqual(a.render(event,self.cards,{"ratings":False},False)["legend"],"")

    def test_metric_values_without_advanced_details(self):
        event = a.Monitor().parse('{"DraftPack":[2]}')
        card = dict(ever_drawn_game_count=500,ever_drawn_win_rate=.588,
                    drawn_improvement_win_rate=.063,avg_pick=3.8)
        with patch.object(a,"ratings",return_value=({"Second":card},False)):
            result = a.render(event,self.cards,{"advanced":False},True)
            row = result["rows"][0]
            self.assertFalse(result["advanced"])
            self.assertEqual((row["winRate"],row["improvement"],row["averagePick"]),(.588,.063,3.8))
            card["ever_drawn_game_count"] = 10
            row = a.render(event,self.cards,{},True)["rows"][0]
            self.assertIsNone(row["improvement"])
            self.assertIsNone(row["averagePick"])

    def test_group_fast_draft(self):
        event=a.Monitor().parse('{"EventName":"QuickDraft_FIN","PackCards":"1,2"}')
        with patch.object(a,"ratings",return_value=({},False)) as fetch:
            result=a.render(event,self.cards,{"premier":True,"group":"top","colors":"WG"},True)
            self.assertEqual(result["pair"],"WG")
            self.assertEqual(fetch.call_args_list[0].args,("FIN","PremierDraft","top"))
            self.assertEqual(fetch.call_args_list[1].args,("FIN","PremierDraft","all","WG"))

    def test_arena_order_independent_of_ratings(self):
        table = {1:self.cards[1]+(0,0,4), 2:self.cards[2]+(2,0,0)}
        event = a.Monitor().parse('{"DraftPack":[2,1,2]}')
        preview = a.render(event,table,{},False)
        self.assertEqual([r["slot"] for r in preview["rows"]],[1,0,2])
        row = dict(ever_drawn_game_count=500,ever_drawn_win_rate=.59)
        with patch.object(a,"ratings",return_value=({"Second":row},False)):
            rows = a.render(event,table,{},True)["rows"]
        self.assertEqual([r["slot"] for r in rows],[1,2,0])
        self.assertEqual([r["packIndex"] for r in rows],[0,2,1])
        self.assertEqual(rows[0]["winRate"],.59)
        self.assertIsNone(rows[2]["winRate"])
        self.assertIn("旅行陆行鸟",a.convert("1 Traveling Chocobo",table,True))

    def test_slots_missing_or_incomplete(self):
        table = {1:self.cards[1]+(2,0,4),2:self.cards[2]+(2,0,0),
                 3:self.cards[2]+(2,1,0),4:self.cards[2]+(2,0,None)}
        self.assertEqual(a.arena_slots([1,3,2],table),{2:0,0:1,1:2})
        for ids in ([1,4],[1,9],[1]*17):
            self.assertEqual(a.arena_slots(ids,table),{})
        event = a.Monitor().parse('{"DraftPack":[9,1]}')
        row = a.render(event,table,{},False)["rows"][0]
        self.assertIsNone(row["slot"])
        self.assertIsNone(row["packIndex"])
