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

    def test_group_fast_draft(self):
        event=a.Monitor().parse('{"EventName":"QuickDraft_FIN","PackCards":"1,2"}')
        with patch.object(a,"ratings",return_value=({},False)) as fetch:
            a.render(event,self.cards,{"premier":True,"group":"top","colors":"WG"},True)
            self.assertEqual(fetch.call_args_list[0].args,("FIN","PremierDraft","top"))
            self.assertEqual(fetch.call_args_list[1].args,("FIN","PremierDraft","all","WG"))
