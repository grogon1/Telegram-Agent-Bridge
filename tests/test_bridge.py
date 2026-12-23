import json
import os
from pathlib import Path
import sys
import tempfile
import time
import unittest
from bridge.app import Bridge
from bridge.config import Config
from bridge.jobs import Jobs, TERMINAL
from bridge.outbox import Outbox
from bridge.telegram import Telegram

class BridgeTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        (self.base / 'workspace' / 'demo').mkdir(parents=True)
        self.path = self.base / 'config.json'
        self.spec = {'workspace_root':'workspace','projects':{'demo':'demo'},
                     'agents':{'codex':{'argv':[sys.executable,'-c','import sys; print(sys.stdin.read())'],'input':'stdin'}},
                     'timeout_seconds':5}
        self.config = self.load()
        self.jobs = Jobs(self.config)
        self.bridge = Bridge(self.config, self.jobs, 42)

    def load(self):
        self.path.write_text(json.dumps(self.spec))
        return Config.load(self.path)

    def update(self, text='/help', owner=42, chat=42, kind='private', bot=False):
        return {'message':{'chat':{'id':chat,'type':kind},'from':{'id':owner,'is_bot':bot},'text':text}}

    def wait(self, jid, max_time=8):
        deadline = time.monotonic() + max_time
        while time.monotonic() < deadline:
            j = self.jobs.get(jid)
            if j['status'] in TERMINAL:
                return j
            time.sleep(.02)
        self.fail('job did not finish')

    def test_owner_only(self):
        self.assertIn('Telegram Agent Bridge', self.bridge.handle(self.update()))
        for args in ({'owner':43},{'chat':43},{'kind':'group'},{'bot':True}):
            self.assertIsNone(self.bridge.handle(self.update('/codex demo write', **args)))
        self.assertEqual(self.jobs.ids(), [])

    def test_config_escaping_path(self):
        self.spec['projects']['bad'] = '..'
        with self.assertRaises(ValueError): self.load()

    def test_symlink_escape(self):
        (self.base / 'workspace' / 'outside').symlink_to(self.base)
        self.spec['projects']['bad'] = 'outside'
        with self.assertRaises(ValueError): self.load()

    def test_executable_prompt_rejected(self):
        self.spec['agents']['codex'] = {'argv':['{prompt}'],'input':'argument'}
        with self.assertRaises(ValueError): self.load()

    def test_prompt_literal_no_shell(self):
        payload = 'hello; touch should-not-exist; $(echo bad)'
        jid = self.jobs.start('codex','demo',payload)
        result = self.wait(jid)
        self.assertEqual(result['status'],'succeeded')
        self.assertIn(payload,result['output'])
        self.assertFalse((self.base/'workspace'/'demo'/'should-not-exist').exists())

    def test_prompt_as_single_argument(self):
        self.spec['agents']['codex']={'argv':[sys.executable,'-c','import sys; print(len(sys.argv),sys.argv[1])','--print={prompt}'],'input':'argument'}
        self.jobs=Jobs(self.load())
        result=self.wait(self.jobs.start('codex','demo','two words; --unsafe'))
        self.assertIn('2 --print=two words; --unsafe', result['output'])

    def test_unknown_project_and_agent(self):
        for agent, project in [('bogus','demo'),('codex','../')]:
            with self.assertRaises(ValueError): self.jobs.start(agent,project,'test')

    def test_secret_environment_not_inherited(self):
        self.spec['agents']['codex']['argv']=[sys.executable,'-c','import os; print(os.getenv("TELEGRAM_BOT_TOKEN", "absent"))']
        self.jobs=Jobs(self.load())
        os.environ['TELEGRAM_BOT_TOKEN']='TEST_ONLY'
        try: self.assertEqual(self.wait(self.jobs.start('codex','demo','check'))['output'].strip(),'absent')
        finally: os.environ.pop('TELEGRAM_BOT_TOKEN',None)

    def test_single_project_and_cancel(self):
        self.spec['agents']['codex']['argv']=[sys.executable,'-c','import time; time.sleep(20)']
        self.jobs=Jobs(self.load())
        jid=self.jobs.start('codex','demo','wait')
        with self.assertRaisesRegex(ValueError,'busy'): self.jobs.start('codex','demo','second')
        self.assertTrue(self.jobs.cancel(jid))
        self.assertEqual(self.wait(jid)['status'],'cancelled')

    def test_timeout(self):
        self.spec['agents']['codex']['argv']=[sys.executable,'-c','import time; time.sleep(20)']
        self.jobs=Jobs(self.load())
        self.assertEqual(self.wait(self.jobs.start('codex','demo','wait'))['status'],'timed_out')

    def test_output_bounded(self):
        self.spec['agents']['codex']['argv']=[sys.executable,'-c','print("a"*100000)']
        self.jobs=Jobs(self.load())
        result=self.wait(self.jobs.start('codex','demo','check'))
        self.assertLessEqual(len(result['output']),12000)
        self.assertTrue(Bridge.result(result).startswith('Job '))
        self.assertLessEqual(len(Bridge.result(result)),3500)

    def test_notification_persistence_and_retry(self):
        path=self.base/'queue.sqlite'
        o=Outbox(path); ident=o.add('Demo update')
        self.assertEqual(Outbox(path).next(),(ident,'Demo update',0))
        o.retry(ident,0); self.assertIsNone(o.next())
        o.ack(ident); self.assertIsNone(o.next())
        o.save_offset(17); o.save_offset(10); self.assertEqual(Outbox(path).offset(),17)

    def test_telegram_token_validation(self):
        with self.assertRaises(ValueError): Telegram('bad/token')

if __name__ == '__main__': unittest.main()
