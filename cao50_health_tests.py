import unittest,tempfile,pathlib,json
import cao50_health as h
import cao50_forward as c

class HealthTests(unittest.TestCase):
    def test_final_provenance(self):
        t=c.START; received=t+c.H+.1234567
        z={'e':'kline','s':'BTCUSDT','E':(t+c.H)*1000,'k':{'s':'BTCUSDT','i':'1h','x':True,'t':t*1000,'T':(t+c.H)*1000-1,'o':'100','h':'110','l':'90','c':'101','v':'1','q':'100','Q':'60'}}
        raw=json.dumps(z)
        r={'source':h.URL,'raw_message':raw,'raw_sha256':c.sha(raw.encode()),'open_ts':t,'received_ts':received,'received_utc':c.utc(received),'request_utc':c.utc(t+3500)}
        with tempfile.TemporaryDirectory() as d:
            p=pathlib.Path(d)/'record.json';p.write_text(json.dumps(r))
            self.assertEqual(h.read_feed(p,t,received+1),r)
            with self.assertRaises(ValueError):h.read_feed(p,t,received-1)
            z['k']['x']=False;raw=json.dumps(z);r.update(raw_message=raw,raw_sha256=c.sha(raw.encode()));p.write_text(json.dumps(r))
            with self.assertRaises(ValueError):h.read_feed(p,t,received+1)
if __name__=='__main__':unittest.main()
