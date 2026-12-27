import unittest
from kotoba_forge.walker import process_data

class CommonEventNameTest(unittest.TestCase):
    def test_name_kept_but_dialogue_walked(self):
        data=[None,{"id":1,"name":"SyntheticAction","list":[
            {"code":401,"parameters":["Hello"]}]}]
        seen=[]
        def fn(text,loc):
            seen.append((text,loc)); return "X:"+text
        process_data(data,"CommonEvents.json",fn)
        self.assertEqual(data[1]["name"],"SyntheticAction")
        self.assertEqual(data[1]["list"][0]["parameters"][0],"X:Hello")
        self.assertNotIn("SyntheticAction",[t for t,_ in seen])
    def test_item_name_still_walked(self):
        data=[None,{"id":1,"name":"Potion","description":"Heals"}]
        process_data(data,"Items.json",lambda t,l:"X:"+t)
        self.assertEqual(data[1]["name"],"X:Potion")
if __name__=="__main__": unittest.main()
