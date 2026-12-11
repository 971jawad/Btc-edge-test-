import json, os, pathlib, subprocess, tempfile, unittest
from unittest.mock import patch
import cao50_reliable_feed as f
import cao50_forward as c

def record(price='100', offset=1):
    t=c.START
    z={'e':'kline','s':'BTCUSDT','E':(t+3600)*1000,'k':{'s':'BTCUSDT','i':'1h','x':True,'t':t*1000,'T':(t+3600)*1000-1,'o':'100','h':'110','l':'90','c':price,'v':'1','q':'100','Q':'60'}}
    return f.make_record(json.dumps(z),t+3600+offset,t+3500)
class FeedTests(unittest.TestCase):
    def test_duplicate_validated_and_conflict_rejected(self):
        self.assertTrue(f.equivalent(record(),record(offset=2)))
        self.assertFalse(f.equivalent(record(),record('101')))
        x=record();x['raw_sha256']='wrong'
        with self.assertRaises(ValueError):f.validate_record(x)
    def test_git_publication_preserves_other_paths(self):
        with tempfile.TemporaryDirectory() as d:
            root=pathlib.Path(d); remote=root/'remote.git'; local=root/'local'
            subprocess.run(['git','init','--bare',str(remote)],check=True,capture_output=True)
            subprocess.run(['git','init','-b','main',str(local)],check=True,capture_output=True)
            with patch.object(f,'ROOT',local),patch.dict(os.environ,{'GITHUB_ACTIONS':'true'}):
                f.run_git('config','user.name','Test');f.run_git('config','user.email','test@example.com')
                (local/'untouched.txt').write_text('original')
                f.run_git('add','untouched.txt');f.run_git('commit','-m','initial')
                f.run_git('remote','add','origin',str(remote));f.run_git('push','origin','main')
                self.assertEqual(f.publish(record()),'published')
                self.assertEqual(f.publish(record(offset=2)),'already_present')
                with self.assertRaises(ValueError):f.publish(record('101'))
                f.run_git('fetch','origin','main')
                self.assertEqual(f.run_git('show','origin/main:untouched.txt').stdout,'original')
                self.assertEqual(f.run_git('rev-list','--count','origin/main').stdout.strip(),'2')
                self.assertEqual(f.run_git('status','--porcelain').stdout,'')
if __name__=='__main__':unittest.main()
