import datetime as dt, io, json, os, pathlib, subprocess, tempfile, unittest
from unittest.mock import patch
import bacm_live_evidence as b
import cao50_reliable_feed as c
M=dt.datetime(2026,12,26,8,tzinfo=dt.timezone.utc)
class CaptureTests(unittest.TestCase):
    def test_only_actual_window(self):
        self.assertIsNone(b.mark_at(M-dt.timedelta(seconds=1)))
        self.assertEqual(b.mark_at(M),M)
        self.assertIsNone(b.mark_at(M+dt.timedelta(seconds=301)))
    def rec(self,tick=None):
        raw=json.dumps({'timestamp':str(int((tick or M).timestamp())),'bid':'100','ask':'101'}).encode()
        return b.acquire(M,lambda:M+dt.timedelta(seconds=3),lambda *a,**kw:io.BytesIO(raw))
    def test_does_not_accept_stale_or_future_quote(self):
        self.assertIsNone(self.rec(M-dt.timedelta(seconds=91)))
        self.assertIsNone(self.rec(M+dt.timedelta(seconds=4)))
    def test_fresh_bid_ask_raw(self):
        r=self.rec()
        self.assertEqual((r['bid'],r['ask'],r['eligible']),(100.,101.,True))
        self.assertIn('raw_response',r)
    def test_append_and_duplicate(self):
        with tempfile.TemporaryDirectory() as d:
            p=pathlib.Path(d); remote=p/'remote.git'; local=p/'local'
            subprocess.run(['git','init','--bare',str(remote)],check=True,capture_output=True)
            subprocess.run(['git','init','-b','main',str(local)],check=True,capture_output=True)
            with patch.object(c,'ROOT',local):
                c.run_git('config','user.name','Test');c.run_git('config','user.email','test@example.com')
                (local/'existing.json').write_text('keep')
                c.run_git('add','existing.json');c.run_git('commit','-m','initial')
                c.run_git('remote','add','origin',str(remote));c.run_git('push','origin','main')
                self.assertEqual(b.publish(self.rec(),c.run_git),'published')
                self.assertEqual(b.publish(self.rec(),c.run_git),'already_present')
                c.run_git('fetch','origin','main')
                self.assertEqual(c.run_git('show','origin/main:existing.json').stdout,'keep')
                self.assertEqual(c.run_git('rev-list','--count','origin/main').stdout.strip(),'2')
if __name__=='__main__':unittest.main()
