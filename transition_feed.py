"""Transition-only wrapper around the existing official finalized-kline collector.
No modifications to CAO50 or its trading rules.
"""
import subprocess
import cao50_reliable_feed as feed
def notify():
    try:
        p=subprocess.run(['gh','workflow','run','transition-paper.yml','--ref','main'],capture_output=True,text=True,timeout=30)
        if p.returncode:raise RuntimeError(p.stderr[-300:])
        print('Requested transition paper observation after finalized candle publication',flush=True)
    except Exception as e:
        print('Immediate observer dispatch unavailable; scheduled observer remains enabled: '+str(e),flush=True)
if __name__=='__main__':
    feed.notify_observer=notify
    feed.capture_session(3)
