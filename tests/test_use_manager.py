import importlib.util
import contextlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

REPO=Path(__file__).resolve().parents[1]
SOURCE=REPO/'plugins/use-manager/scripts/use.py'
spec=importlib.util.spec_from_file_location('use_manager',SOURCE)
u=importlib.util.module_from_spec(spec); spec.loader.exec_module(u)
REAL_CODEX_ENTRIES=u.codex_entries

class ManagerTests(unittest.TestCase):
    def test_use_copies_stay_identical(self):
        root=Path(__file__).resolve().parents[1]/'plugins'
        self.assertEqual((root/'use-family/scripts/use.py').read_bytes(),(root/'use-manager/scripts/use.py').read_bytes())
    def test_ocs_version_pin_uses_published_platform_names(self):
        for os_name in ('Darwin','Linux'):
            for machine,arch in [('arm64','arm64'),('aarch64','arm64'),('x86_64','x64'),('amd64','x64')]:
                with self.subTest(os=os_name,machine=machine), patch.object(u.platform,'system',return_value=os_name), patch.object(u.platform,'machine',return_value=machine):
                    self.assertEqual(u.member_asset('ocs'),f'ocs-{os_name.lower()}-{arch}.tar.gz')
        with patch.object(u.platform,'system',return_value='Windows'):
            with self.assertRaises(ValueError): u.member_asset('ocs')

    def test_host_alias_and_explicit_override(self):
        with patch.dict(os.environ,{'AGENT_HOST':'grok','USE_HOSTS':''}):
            self.assertEqual(u.active_hosts(),['grok'])
            os.environ['USE_HOSTS']='agents'
            self.assertEqual(u.active_hosts(),['agents'])

    def test_expanded_release_names(self):
        with patch.object(u.platform,'system',return_value='Darwin'), patch.object(u.platform,'machine',return_value='arm64'):
            for name in ['message-use','paste-use','ocs','sflow']:
                self.assertEqual(u.member_asset(name),name+'-darwin-arm64.tar.gz')
            self.assertEqual(u.member_asset('switch-use'),'switch-use-aarch64-apple-darwin.tar.gz')

    def test_hosts_filter_and_doctor_without_claude(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ,{'USE_HOSTS':'agents,grok'}), patch.object(u,'STATE',Path(tmp)), patch.object(u,'installed_cli',lambda n:None):
            result=u.doctor(['mail-use','profile-use'])
        self.assertEqual(result['hosts'],['agents','grok']); self.assertEqual(result['missing'],['mail-use'])
    def test_doctor_reports_setup_the_user_still_has_to_do(self):
        clean={k:'' for items in u.SETUP.values() for i in items for k in i.get('env',[])}
        clean.update({k:'' for k in ('MAILBOX_CONFIG_DIR','XDG_CONFIG_HOME','PROFILE_USE_DIR','PERSONAL_AUTOFILL_DIR','MEMORY_USE_CONFIG_DIR')},USE_HOSTS='agents')
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ,clean), patch.object(u,'STATE',Path(tmp)), patch.object(u,'HOME',Path(tmp)), patch.object(u,'installed_cli',lambda n:None if n=='wechat-use' else '/x/'+n):
            names=['discord-use','mail-use','profile-use','android-use','ocs','wechat-use']
            todo=lambda:[i['name'] for i in u.doctor(names)['setup_required']]
            # Optional items, members without setup and members that are not installed are left out.
            self.assertEqual(todo(),['discord-use','mail-use','profile-use'])
            self.assertEqual(u.doctor(['mail-use'])['setup_required'],[dict(name='mail-use',key='MAIL_ACCOUNT',type='account',label='Mail account',command='mail-use account add')])
            os.environ['DISCORD_TOKEN']='x'
            (Path(tmp)/'.config/profile-use').mkdir(parents=True);(Path(tmp)/'.config/profile-use/personal.profile.json').write_text('{}')
            os.environ['MAILBOX_CONFIG_DIR']=str(Path(tmp)/'mail')
            self.assertEqual(todo(),['mail-use'])
            (Path(tmp)/'mail').mkdir();(Path(tmp)/'mail/auth.json').write_text('{}')
            self.assertEqual(todo(),[])
    def test_doctor_without_names_only_reports_uses_the_user_picked(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ,{'USE_HOSTS':'agents'}), patch.object(u,'STATE',Path(tmp)), patch.object(u,'HOME',Path(tmp)), patch.object(u,'BASE',Path(tmp)/'fam'), patch.object(u,'installed_cli',lambda n:'/x/ocs' if n=='ocs' else None):
            (Path(tmp)/'fam/mail-use/.git').mkdir(parents=True)
            result=u.doctor()
        self.assertEqual(result['missing'],['mail-use'])
        self.assertNotIn('chrome-use',result['missing'])
        self.assertIn('chrome-use',result['available'])
        self.assertNotIn('ocs',result['available'])
    def test_companions_are_updated_but_never_family_members(self):
        self.assertEqual(u.COMPANIONS,['shikigami','lark-use'])
        for name in u.COMPANIONS: self.assertNotIn(name,u.NAMES)
        e=u.env()
        self.assertEqual(e['SHIKIGAMI_NO_UPDATE_CHECK'],'1'); self.assertEqual(e['LARK_USE_NO_UPDATE_CHECK'],'1'); self.assertEqual(e['LARK_CLI_EXT_NO_UPDATE_CHECK'],'1')
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ,{'USE_HOSTS':'agents'}), patch.object(u,'STATE',Path(tmp)), patch.object(u,'HOME',Path(tmp)), patch.object(u,'BASE',Path(tmp)/'fam'), patch.object(u,'installed_cli',lambda n:'/x/'+n if n=='shikigami' else None):
            result=u.doctor()
        self.assertNotIn('shikigami',result['available']+result['missing'])
    def test_lark_use_is_found_under_its_old_command(self):
        for present,want in (({'lark-cli-ext'},'/x/lark-cli-ext'),({'lark-cli-ext','lark-use'},'/x/lark-use'),(set(),None)):
            with patch.object(u.shutil,'which',lambda n,have=present:'/x/'+n if n in have else None):
                self.assertEqual(u.installed_cli('lark-use'),want)
    def test_old_lark_name_still_opts_out_and_loads_from_a_saved_context(self):
        for key in ('LARK_USE_NO_AUTO_UPGRADE','LARK_CLI_EXT_NO_AUTO_UPGRADE'):
            with patch.dict(os.environ,{key:'1'}):
                self.assertTrue(u.auto_upgrade_off('lark-use')); self.assertFalse(u.auto_upgrade_off('shikigami'))
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ), patch.multiple(u,STATE=u.STATE,CONFIG=u.CONFIG,INSTALL=u.INSTALL,BIN=u.BIN,BASE=u.BASE):
            context=Path(tmp)/'context.json'
            context.write_text(json.dumps(dict(USE_MANAGER_STATE=tmp,USE_MANAGER_HOME=tmp,USE_MANAGER_BIN=tmp,USE_FAMILY_DIR=tmp,PATH=os.environ['PATH'],LARK_CLI_EXT_NO_AUTO_UPGRADE='1')))
            u.apply_context(context)
            self.assertTrue(u.auto_upgrade_off('lark-use'))
    def test_old_lark_name_is_accepted_by_upgrade(self):
        with tempfile.TemporaryDirectory() as tmp:
            bin=Path(tmp)/'bin'; bin.mkdir()
            old=bin/'lark-cli-ext'
            old.write_text('#!/bin/sh\ncase "$1 $2" in "upgrade --check") echo "lark-cli-ext 0.5.1 -> 0.6.0";; "--version ") echo 0.5.1;; *) echo "  upgrade";; esac\n'); old.chmod(0o755)
            env={k:v for k,v in os.environ.items() if not k.startswith(('USE_','CLAUDE'))}
            env.update(HOME=tmp,PATH=f'{bin}:/usr/bin:/bin',USE_MANAGER_STATE=str(Path(tmp)/'state'),USE_HOSTS='agents')
            out=subprocess.run([sys.executable,u.__file__,'upgrade','lark-cli-ext','--check','--json'],env=env,capture_output=True,text=True,timeout=120)
            rows=[i for i in json.loads(out.stdout)['items'] if i.get('channel')=='cli']
            self.assertEqual([(i['name'],i['status'],i['before'],i['target']) for i in rows],[('lark-use','available','0.5.1','0.6.0')],out.stderr)
    def test_unknown_host_is_refused(self):
        with patch.dict(os.environ,{'USE_HOSTS':'nope'}), self.assertRaises(RuntimeError): u.active_hosts()
    def test_plugin_versions_picks_newest_family_entry(self):
        with tempfile.TemporaryDirectory() as tmp:
            home=Path(tmp); reg=home/'.claude/plugins'; reg.mkdir(parents=True)
            (reg/'installed_plugins.json').write_text(json.dumps({'plugins':{
                'mail-use@leeguooooo-plugins':[{'version':'1.9.0'},{'version':'1.10.0'},{'version':'bad'}],
                'chrome-use@other':[{'version':'9.0.0'}],'stranger@leeguooooo-plugins':[{'version':'1.0.0'}]}}))
            with patch.object(u,'HOME',home): self.assertEqual(u.plugin_versions(),{'mail-use':'1.10.0'})
    def test_plugin_versions_without_claude_home(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(u,'HOME',Path(tmp)):
            self.assertEqual(u.plugin_versions(),{})
    def test_use_no_autoupdate_stops_automatic_runs(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(u,'CONFIG',Path(tmp)/'c.json'), patch.dict(os.environ,{'USE_NO_AUTOUPDATE':'1'}):
            os.environ.pop('CI',None); os.environ.pop('USE_NO_AUTO_UPGRADE',None)
            (Path(tmp)/'c.json').write_text('{"enabled":true}')
            result,code=u.upgrade(SimpleNamespace(automatic=True,check=False,json=True,names=[]))
        self.assertEqual((result.get('skipped'),code),('automatic upgrades disabled',0))
    def test_sync_clis_runs_with_no_claude_home_and_honours_opt_out(self):
        script=REPO/'plugins/use-family/scripts/sync-clis.sh'
        with tempfile.TemporaryDirectory() as tmp:
            base=dict(os.environ,HOME=tmp,XDG_CACHE_HOME=tmp); base.pop('CI',None); base.pop('USE_NO_AUTO_UPGRADE',None)
            for extra in ({},{'USE_NO_AUTOUPDATE':'1'}):
                done=subprocess.run(['sh',str(script)],env=dict(base,**extra),capture_output=True,text=True)
                self.assertEqual((done.returncode,done.stdout,done.stderr),(0,'',''))
    def test_bootstrap_links_without_replacing(self):
        with tempfile.TemporaryDirectory() as tmp:
            home=Path(tmp); source=home/'a/mail-use'; source.mkdir(parents=True); (source/'SKILL.md').touch()
            mine=home/'g/chrome-use'; mine.mkdir(parents=True); (home/'a/chrome-use').mkdir(); (home/'a/chrome-use/SKILL.md').touch()
            hosts={'agents':{'home':home,'skills':home/'a'},'grok':{'home':home,'skills':home/'g'},'claude':{'home':home,'skills':home/'c'}}
            with patch.object(u,'HOSTS',hosts), patch.dict(os.environ,{'USE_HOSTS':'agents,grok,claude'}), patch.object(u,'STATE',home), patch.object(u,'installed_cli',lambda n:None):
                u.bootstrap()
            self.assertTrue((home/'g/mail-use').is_symlink()); self.assertFalse(mine.is_symlink()); self.assertFalse((home/'c').exists())
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name).resolve()
        self.patches=[]
        for key,value in dict(HOME=self.root,STATE=self.root/'state',CONFIG=self.root/'state/config.json',BASE=self.root/'family',INSTALL=self.root/'install',BIN=self.root/'bin',SYSTEM=self.root/'system',CODEX_READBACK_TRIES=1).items():
            p=patch.object(u,key,value);p.start();self.addCleanup(p.stop)
        patcher=patch.object(u,'codex_entries',return_value=[]);patcher.start();self.addCleanup(patcher.stop)
        patcher=patch.object(u,'canonical_sources',return_value={});patcher.start();self.addCleanup(patcher.stop)
        patcher=patch.object(u,'thermo_version',return_value=None);patcher.start();self.addCleanup(patcher.stop)
        patcher=patch.object(u,'github_limit_reached',return_value=False);patcher.start();self.addCleanup(patcher.stop)
        patcher=patch.object(u,'UI_LANG','zh');patcher.start();self.addCleanup(patcher.stop)
        self.real_auth=u.github_auth
        patcher=patch.object(u,'github_auth',side_effect=lambda:contextlib.nullcontext());patcher.start();self.addCleanup(patcher.stop)
        self.args=SimpleNamespace(automatic=False,check=False,json=True,names=['chrome-use','mail-use'])

    def test_pins_skip_update_and_check(self):
        self.args.names=['chrome-use']
        u.save(u.pin_file('chrome-use'),dict(version='1.2.3'))
        with patch.object(u,'installed_cli',side_effect=AssertionError('probed pinned CLI')), patch.object(u,'plugin_entries',return_value=[]), patch.object(u,'git_roots',return_value=[]):
            for check in (False,True):
                self.args.check=check
                result,code=u.upgrade(self.args)
                self.assertEqual(code,0)
                self.assertEqual(result['items'],[dict(name='chrome-use',channel='cli',status='pinned',target='1.2.3')])

    def test_real_install_version_readback_and_unknown_executable_preserved(self):
        launcher=u.install_bytes(SOURCE.read_bytes(),u.VERSION)
        self.assertIn(u.MARKER,Path(launcher).read_text(encoding='utf-8'))
        self.assertEqual(subprocess.check_output([sys.executable,str(u.INSTALL/'use.py'),'--version'],text=True).strip(),u.VERSION)
        if os.name=='nt': self.assertIn(b'\r\n',Path(launcher).read_bytes())
        Path(launcher).write_text('user program')
        with self.assertRaisesRegex(RuntimeError,'unmanaged'):u.install_bytes(SOURCE.read_bytes(),u.VERSION)
        self.assertEqual(Path(launcher).read_text(encoding='utf-8'),'user program')

    def test_older_plugin_bootstrap_never_downgrades_manager(self):
        newer=SOURCE.read_bytes().replace(f"VERSION = '{u.VERSION}'".encode(),b"VERSION = '9.0.0'")
        u.install_bytes(newer,'9.0.0')
        u.install_bytes(SOURCE.read_bytes(),u.VERSION)
        self.assertEqual((u.INSTALL/'use.py').read_bytes(),newer)

    def test_failure_reasons_do_not_misread_busy_tools_or_ids(self):
        busy='sflow 0.8.0 -> 0.8.1 local upgrade blocked: run 3132854f-4031-4403-a403-000000000403 (blocked)'
        self.assertEqual(u.failure_reason(2,busy,'cli'),'the tool refused to upgrade while it has work in progress')
        self.assertEqual(u.failure_reason(2,'run 3132854f-4031-4403-a403-000000000403 failed','cli'),'owner command failed; see private upgrade log')
        self.assertEqual(u.failure_reason(2,'HTTP 403 Forbidden','cli'),'remote access denied (HTTP 403)')

    def test_diverged_skill_checkout_needs_attention_not_failure(self):
        report={'items':[]}
        with patch.object(u,'run',return_value=(128,'fatal: Not possible to fast-forward, aborting.')):
            row=u.step(report,'memory-use','skill',['git','pull','--ff-only'])
        self.assertEqual(row['status'],'manual');self.assertIn('diverged',row['reason'])

    def test_codex_readback_waits_for_a_lagging_listing(self):
        plugin=dict(pluginId='use-family@leeguooooo-plugins',name='use-family',marketplaceName='leeguooooo-plugins',version='0.21.1',enabled=True,marketplaceSource={'sourceType':'git'})
        reads=[[plugin],[dict(plugin,version='0.21.1')],[dict(plugin,version='0.24.0')]]
        report={'items':[]}
        with patch.object(u,'CODEX_READBACK_TRIES',4),patch.object(u.time,'sleep'),patch.object(u,'codex_entries',side_effect=lambda:reads.pop(0)),patch.object(u,'codex_targets',return_value={'use-family@leeguooooo-plugins':'0.24.0'}),patch.object(u,'run',return_value=(0,'{}')),patch.object(u.shutil,'which',return_value='codex'):
            u.codex_upgrade(report,['use-family'],False)
        self.assertEqual(report['items'][-1]['status'],'updated')

    def test_claude_update_runs_only_for_plugins_behind_the_catalog(self):
        entries=[{'key':'mail-use@leeguooooo-plugins','version':'1.0.0','scope':'user'},{'key':'chrome-use@leeguooooo-plugins','version':'1.0.0','scope':'user'}]
        calls=[]
        def run(args,cwd=None,timeout=240):
            calls.append([str(a) for a in args]);return 0,''
        with patch.object(u,'plugin_entries',return_value=entries),patch.object(u,'plugin_target',side_effect=lambda k:'1.0.0' if k.startswith('mail-use') else '2.0.0'),patch.object(u.shutil,'which',side_effect=lambda n:'claude' if n=='claude' else None),patch.object(u,'installed_cli',return_value=None),patch.object(u,'git_roots',return_value=[]),patch.object(u,'codex_upgrade'),patch.object(u,'run',side_effect=run):
            result,_=u.upgrade(self.args)
        updates=[c[3] for c in calls if c[1:3]==['plugin','update']]
        self.assertEqual(updates,['chrome-use@leeguooooo-plugins'])
        self.assertEqual(next(i for i in result['items'] if i['name']=='mail-use@leeguooooo-plugins')['status'],'current')

    def test_codex_reinstalls_plugins_left_behind_by_the_catalog_refresh(self):
        plugin=dict(pluginId='use-family@leeguooooo-plugins',name='use-family',marketplaceName='leeguooooo-plugins',version='0.24.1',enabled=True,marketplaceSource={'sourceType':'git'})
        installed={'v':'0.24.1'};calls=[]
        def run(args,cwd=None,timeout=240):
            calls.append([str(a) for a in args])
            if args[1:3]==['plugin','add']:installed['v']='0.24.2'
            return 0,'{}'
        report={'items':[]}
        with patch.object(u,'CODEX_READBACK_TRIES',4),patch.object(u.time,'sleep'),patch.object(u,'codex_entries',side_effect=lambda:[dict(plugin,version=installed['v'])]),patch.object(u,'codex_targets',return_value={'use-family@leeguooooo-plugins':'0.24.2'}),patch.object(u,'run',side_effect=run),patch.object(u.shutil,'which',return_value='codex'):
            u.codex_upgrade(report,['use-family'],False)
        self.assertIn(['codex','plugin','add','use-family@leeguooooo-plugins','--json'],calls)
        self.assertEqual(report['items'][-1]['status'],'updated')

    def test_commands_separate_manager_and_family_updates(self):
        report={'ok':True,'items':[]}
        for command,owner in [('update','manager_upgrade'),('upgrade','upgrade')]:
            with patch.object(u,'manager_upgrade',return_value=(report,0)) as manager,patch.object(u,'upgrade',return_value=(report,0)) as family,contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(u.main([command,'--check','--json']),0)
            selected=manager if owner=='manager_upgrade' else family
            other=family if owner=='manager_upgrade' else manager
            selected.assert_called_once();other.assert_not_called()
        # use update NAME was the tools command in 0.17-0.23: it still runs the tools upgrade.
        with patch.object(u,'manager_upgrade') as manager,patch.object(u,'upgrade',return_value=(report,0)) as family,contextlib.redirect_stdout(io.StringIO()),contextlib.redirect_stderr(io.StringIO()) as err:
            self.assertEqual(u.main(['update','chrome-use','--json']),0)
        manager.assert_not_called();family.assert_called_once()
        self.assertIn('use upgrade',err.getvalue())

    def test_self_upgrade_reads_back_version_without_family_inventory(self):
        u.install_bytes(SOURCE.read_bytes(),u.VERSION)
        previous={'ok':True,'items':[{'name':'mail-use','status':'current'}]}
        u.save(u.STATE/'last-report.json',previous)
        newer=SOURCE.read_bytes().replace(f"VERSION = '{u.VERSION}'".encode(),b"VERSION = '2.0.0'")
        with patch.object(u,'SCRIPT',u.INSTALL/'use.py'),patch.object(u,'release',return_value=('2.0.0',{})),patch.object(u,'release_script',return_value=newer),patch.object(u,'plugin_entries',side_effect=AssertionError('self update read family plugins')),patch.object(u,'installed_cli',side_effect=AssertionError('self update read family CLIs')):
            result,code=u.manager_upgrade(SimpleNamespace(check=False,json=True))
        self.assertEqual(code,0);self.assertEqual(result['items'][0]['after'],'2.0.0')
        self.assertEqual(u.read(u.STATE/'last-report.json'),previous)
        self.assertTrue((u.STATE/'last-manager-report.json').is_file())

    def test_self_upgrade_check_does_not_install(self):
        with patch.object(u,'SCRIPT',u.INSTALL/'use.py'),patch.object(u,'release',return_value=('2.0.0',{})),patch.object(u,'install_bytes') as install,patch.object(u,'release_script') as download:
            result,code=u.manager_upgrade(SimpleNamespace(check=True,json=True))
        self.assertEqual(code,0);self.assertEqual(result['items'][0]['status'],'available')
        install.assert_not_called();download.assert_not_called()
        self.assertFalse((u.STATE/'last-manager-report.json').exists())

    def test_self_upgrade_rejects_unverified_installed_version(self):
        with patch.object(u,'SCRIPT',u.INSTALL/'use.py'),patch.object(u,'release',return_value=('2.0.0',{})),patch.object(u,'release_script',return_value=b'candidate'),patch.object(u,'install_bytes',return_value='use'),patch.object(u,'cli_version',return_value='1.0.0'):
            result,code=u.manager_upgrade(SimpleNamespace(check=False,json=True))
        self.assertEqual(code,2);self.assertEqual(result['items'][0]['status'],'failed')

    def test_family_update_never_runs_cli_self_update(self):
        self.args.names=['use-family']
        with patch.object(u,'self_upgrade',side_effect=AssertionError('family command ran CLI self upgrade')),patch.object(u,'installed_cli',return_value=None),patch.object(u,'plugin_entries',return_value=[]),patch.object(u,'git_roots',return_value=[]),patch.object(u,'codex_upgrade'):
            _,code=u.upgrade(self.args)
        self.assertEqual(code,0)

    def test_old_scheduled_upgrade_keeps_family_semantics(self):
        for command in ('upgrade','update'):
            with patch.object(u,'upgrade',return_value=({'ok':True,'items':[]},0)) as family,patch.object(u,'manager_upgrade') as manager,contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(u.main([command,'--automatic','--json']),0)
            family.assert_called_once();manager.assert_not_called()

    def test_manager_report_does_not_read_family_history(self):
        u.save(u.STATE/'last-manager-report.json',{'ok':True,'scope':'manager','items':[]})
        u.save(u.STATE/'last-report.json',{'ok':False,'scope':'family','items':[]})
        output=io.StringIO()
        with contextlib.redirect_stdout(output):self.assertEqual(u.main(['report','--manager','--json']),0)
        self.assertEqual(json.loads(output.getvalue())['scope'],'manager')

    @unittest.skipIf(os.name=='nt','POSIX compatibility wrapper')
    def test_compatibility_wrapper_uses_family_command_for_old_and_new_managers(self):
        u.BIN.mkdir()
        fake=u.BIN/'use'
        fake.write_text('#!'+sys.executable+'\nimport os,sys,json\ngen=os.environ["FAKE_GEN"]\nif sys.argv[1:]==["update","--help"]:sys.exit(2 if gen=="old" else 0)\nif sys.argv[1:]==["upgrade","--help"]:print("usage: use upgrade [names ...]" if gen in ("old","new") else "usage: use upgrade [--check]");sys.exit(0)\nprint(json.dumps(sys.argv[1:]))\n')
        fake.chmod(0o755)
        for gen,verb in [('old','upgrade'),('split','update'),('new','upgrade')]:
            env={**os.environ,'HOME':str(u.HOME),'PATH':str(u.BIN)+os.pathsep+os.environ['PATH'],'FAKE_GEN':gen}
            result=subprocess.check_output(['sh',str(REPO/'upgrade-use-family.sh'),'--check','chrome-use'],env=env,text=True)
            self.assertEqual(json.loads(result),[verb,'--check','chrome-use'])

    def test_partial_failure_continues_and_verifies_expected_target(self):
        calls=[];versions={'chrome-use':'1.0.0','mail-use':'1.0.0'}
        def run(args,cwd=None,timeout=240):
            calls.append([str(x) for x in args])
            if args[-1]=='--help':return 0,'Commands: upgrade'
            if args[-1]=='--version':return 0,versions[args[0]]
            if args[-1]=='--check':return 0,'1.0.0 -> 2.0.0'
            if args[-1]=='upgrade':
                if args[0]=='chrome-use':return 2,'failed'
                versions[args[0]]='2.0.0';return 0,'done'
            return 0,''
        with patch.object(u,'installed_cli',side_effect=lambda n:n),patch.object(u,'run',side_effect=run),patch.object(u,'git_roots',return_value=[]):
            result,code=u.upgrade(self.args)
        self.assertEqual(code,2)
        self.assertTrue(result['partial'])
        self.assertEqual(result['counts'],{'failed':1,'updated':1})
        self.assertEqual([x['status'] for x in result['items']],['failed','updated'])
        self.assertIn(['mail-use','upgrade'],calls)
        self.assertTrue((u.STATE/'last-report.json').exists())

    def test_copy_of_a_release_that_no_plugin_cache_holds_is_refreshed(self):
        home=Path(tempfile.mkdtemp());self.addCleanup(shutil.rmtree,home,True)
        copy,new=home/'copy',home/'new'
        for d,text in ((copy,'released'),(new,'newer')): d.mkdir();(d/'SKILL.md').write_text(text)
        latest={'ocs':[dict(path=str(new),hash=u.folder_hash(new),version='1.0.3')]}
        item=dict(name='ocs',channel='skill',status='manual',path=str(copy))
        def go(published,**more):
            report=dict(items=[dict(name='ocs',channel='cli',status='updated',before='1.0.1',after='1.0.3')]);asked=[]
            def fetch(url):
                asked.append(url)
                if published and '/v1.0.1/skills/ocs/' in url: return b'released'
                raise OSError('404')
            with patch.object(u,'canonical_sources',return_value=latest),patch.object(u,'installed_cli',return_value=None),patch.object(u,'fetch',side_effect=fetch):
                u.refresh_copies(report,[dict(item)],{},['ocs'],False,**more)
            return report['items'][1],asked
        row,_=go(False)
        self.assertEqual((row['status'],(copy/'SKILL.md').read_text()),('manual','released'))
        row,_=go(True)
        self.assertEqual((row['status'],(copy/'SKILL.md').read_text()),('updated','newer'))
        (copy/'SKILL.md').write_text('mine')
        self.assertEqual(go(True)[0]['status'],'manual')
        row,asked=go(False,replace=True)
        self.assertEqual((row['status'],asked,(copy/'SKILL.md').read_text()),('updated',[],'newer'))
        self.assertEqual((Path(row['backup'])/'SKILL.md').read_text(),'mine')

    def test_zero_exit_without_version_update_is_failure(self):
        report={'items':[],'json':True}
        with patch.object(u,'run',return_value=(0,'pretended success')):
            row=u.step(report,'test','cli',['test'],before='1.0.0',after=lambda:'1.0.0',target='2.0.0')
        self.assertEqual(row['status'],'failed')

    def test_check_never_upgrades_or_records_successful_run(self):
        self.args.check=True
        with patch.object(u,'installed_cli',side_effect=lambda n:n),patch.object(u,'run',return_value=(0,'Commands: upgrade')),patch.object(u,'cli_version',return_value='1.0.0'),patch.object(u,'expected_cli',return_value='2.0.0'),patch.object(u,'git_roots',return_value=[]),patch.object(u,'step') as step:
            result,code=u.upgrade(self.args)
        self.assertEqual(code,0);step.assert_not_called()
        self.assertEqual(result['items'][0]['status'],'available')
        self.assertFalse((u.STATE/'last-report.json').exists())

    def test_auto_consent_interval_and_disabled_state(self):
        self.args.automatic=True
        self.assertEqual(u.upgrade(self.args)[0]['skipped'],'automatic upgrades disabled')
        u.save(u.CONFIG,{'enabled':True,'intervalHours':24})
        u.save(u.STATE/'last-attempt.json',{'at':u.time.time()})
        with patch.dict(os.environ,{'CI':'','USE_NO_AUTO_UPGRADE':''}):
            self.assertEqual(u.upgrade(self.args)[0]['skipped'],'not due')

    def test_lock_is_released_and_concurrent_run_refused(self):
        # Windows locks are process-scoped; verify a separate process there and on POSIX.
        with u.lock():
            command=f"import importlib.util; s=importlib.util.spec_from_file_location('u',{str(SOURCE)!r});u=importlib.util.module_from_spec(s);s.loader.exec_module(u);print(u.busy())"
            e={**os.environ,'USE_MANAGER_STATE':str(u.STATE)}
            self.assertEqual(subprocess.check_output([sys.executable,'-c',command],env=e,text=True).strip(),'True')
        self.assertFalse(u.busy())

    def test_lock_error_names_its_kind_in_both_languages(self):
        with u.lock('install'):
            command=f"import importlib.util; s=importlib.util.spec_from_file_location('u',{str(SOURCE)!r});u=importlib.util.module_from_spec(s);s.loader.exec_module(u)\ntry:\n  with u.lock('install'): pass\nexcept u.LockBusy as e: print(e)"
            e={**os.environ,'USE_MANAGER_STATE':str(u.STATE)}
            out=subprocess.check_output([sys.executable,'-c',command],env=e,text=True).strip()
        self.assertEqual(out,'Another use install is running; no second install started')
        self.assertEqual(u.human_error(out),'已有安装任务正在运行，未重复启动')
        self.assertEqual(u.human_error('Another use upgrade is running; no second upgrade started'),'已有升级任务正在运行，未重复启动')

    @unittest.skipIf(os.name=='nt','POSIX hook scripts')
    def test_bootstrap_hooks_are_silent_while_another_session_installs(self):
        e=dict(os.environ,HOME=str(self.root),USE_MANAGER_HOME=str(self.root/'install'),USE_MANAGER_BIN=str(self.root/'bin'),USE_MANAGER_STATE=str(self.root/'state'),USE_NO_AUTO_UPGRADE='1',PATH='/usr/bin:/bin:'+str(Path(sys.executable).parent))
        holder=subprocess.Popen([sys.executable,'-c',f"import importlib.util,sys; s=importlib.util.spec_from_file_location('u',{str(SOURCE)!r});u=importlib.util.module_from_spec(s);s.loader.exec_module(u)\nwith u.lock('install'):\n  print('held',flush=True); sys.stdin.read()"],env=e,stdin=subprocess.PIPE,stdout=subprocess.PIPE,text=True)
        self.addCleanup(holder.wait); self.addCleanup(holder.stdin.close)
        self.assertEqual(holder.stdout.readline().strip(),'held')
        done=subprocess.run([sys.executable,str(SOURCE),'install','--local'],env=e,capture_output=True,text=True)
        self.assertEqual(done.returncode,u.LOCK_BUSY);self.assertIn('install is running',done.stderr)
        for plugin in ('use-family','use-manager'):
            done=subprocess.run(['sh',str(REPO/'plugins'/plugin/'scripts/bootstrap-use.sh')],env=e,capture_output=True,text=True)
            self.assertEqual((plugin,done.returncode,done.stdout,done.stderr),(plugin,0,'',''))

    @unittest.skipIf(os.name=='nt','owner install.sh needs a POSIX shell')
    def test_install_names_runs_owner_installer_and_reads_back_cli(self):
        found={}
        fetched=[]
        def fetch(url): fetched.append(url); return b'echo installing'
        def run(argv,cwd=None,timeout=240): found['image-use']='/x/image-use'; found['ocs']='/x/ocs'; return 0,'ok'
        with patch.object(u,'fetch',side_effect=fetch),patch.object(u,'run',side_effect=run),patch.object(u,'installed_cli',side_effect=lambda n:found.get(n)):
            result=u.install_members(['image-use','ocs'])
        self.assertTrue(result['ok'])
        self.assertEqual([i['status'] for i in result['items']],['installed','current'])
        self.assertEqual(fetched,['https://raw.githubusercontent.com/leeguooooo/image-use/main/install.sh'])
        with patch.object(u,'fetch',return_value=b''),patch.object(u,'run',return_value=(0,'')),patch.object(u,'installed_cli',return_value=None):
            result=u.install_members(['sflow'])
        self.assertFalse(result['ok']);self.assertEqual(result['items'][0]['installer'],'https://raw.githubusercontent.com/leeguooooo/session-flow/main/install.sh')
        with self.assertRaisesRegex(RuntimeError,'Unknown'):u.install_members(['nope'])

    def test_install_a_member_that_is_only_a_skill(self):
        def run(argv,cwd=None,timeout=240):
            (self.root/'family/profile-use').mkdir(parents=True);(self.root/'family/profile-use/SKILL.md').touch(); return 0,'ok'
        with patch.object(u,'fetch',return_value=b'echo'),patch.object(u,'run',side_effect=run) as ran:
            self.assertEqual(u.install_members(['profile-use'])['items'][0]['status'],'installed')
            self.assertEqual(u.install_members(['profile-use'])['items'][0]['status'],'current')
        self.assertEqual(ran.call_count,1)

    def test_install_can_tell_the_agents(self):
        calls=[];usage='Usage: %s plugin [options]'
        def run(argv,cwd=None,timeout=240):
            if '--help' in argv: return 0,usage%Path(argv[0]).name
            calls.append([Path(argv[0]).name]+list(argv[1:])); return 0,'{"marketplaces":[{"name":"leeguooooo-plugins"}]}' if 'list' in argv else ''
        with patch.object(u,'run',side_effect=run),patch.object(u,'plugin_entries',return_value=[]),patch.object(u.shutil,'which',side_effect=lambda n:'/x/'+n):
            rows=u.give_to_agents('mail-use')
            self.assertEqual([(r['host'],r['status']) for r in rows],[('claude','installed'),('codex','installed')])
            self.assertEqual(calls,[['claude','plugin','marketplace','add','leeguooooo/plugins'],['claude','plugin','install','mail-use@leeguooooo-plugins','--scope','user'],
                ['codex','plugin','marketplace','list','--json'],['codex','plugin','add','mail-use@leeguooooo-plugins']])
            for h in ('claude','codex'): (self.root/f'.{h}/skills/mail-use').mkdir(parents=True);(self.root/f'.{h}/skills/mail-use/SKILL.md').touch()
            self.assertEqual({r['status'] for r in u.give_to_agents('mail-use')},{'current'})
        with patch.object(u.shutil,'which',return_value=None): self.assertEqual(u.give_to_agents('ocs'),[])
        # An old host takes "plugin" for a prompt: nothing more is run there.
        calls.clear();usage='Usage: %s [options] [command] [prompt]'
        with patch.object(u,'run',side_effect=run),patch.object(u.shutil,'which',side_effect=lambda n:'/x/'+n):
            self.assertEqual({r['status'] for r in u.give_to_agents('ocs')},{'unsupported'})
        self.assertEqual(calls,[])

    def member(self):
        # A mail-use install the way its own installer leaves it, inside the temporary home.
        import plistlib
        r=self.root
        for d in ('bin','.agents/skills','.claude/skills/mail-use','.config/mailbox','Library/LaunchAgents','.config/systemd/user'): (r/d).mkdir(parents=True)
        (r/'bin/mail-use').write_text('x');(r/'bin/mail-use').chmod(0o755);(r/'bin/mailbox').symlink_to(r/'bin/mail-use')
        (r/'.agents/skills/mail-use').symlink_to(r/'family/mail-use')
        (r/'.claude/skills/mail-use/SKILL.md').write_text('my own edits')
        (r/'.config/mailbox/auth.json').write_text('{}')
        for label in ('com.leeguoo.mailbox.test','com.leeguoo.my-backup'):
            (r/f'Library/LaunchAgents/{label}.plist').write_bytes(plistlib.dumps(dict(Label=label,ProgramArguments=[str(r/'bin/mail-use'),'--token','s3cret'])))
        self.ran=[];self.published=b'as published'
        p=patch.object(u,'fetch',side_effect=lambda url:self.published);p.start();self.addCleanup(p.stop)
        def run(argv,cwd=None,timeout=240):
            if '--version' not in argv: self.ran.append([str(a) for a in argv])
            return 0,''
        for p in (patch.object(u,'run',side_effect=run),patch.object(u.platform,'system',return_value='Darwin'),patch.object(u,'plugin_entries',return_value=[]),patch.object(u,'shadowed_clis',return_value=[]),
                  patch.object(u,'installed_cli',side_effect=lambda n:str(r/'bin'/n) if (r/'bin'/n).exists() else None)):
            p.start();self.addCleanup(p.stop)

    @unittest.skipIf(os.name=='nt','POSIX only')
    def test_uninstall_lists_first_and_changes_nothing(self):
        self.member();before=sorted(str(p) for p in self.root.rglob('*'))
        plan=u.uninstall('mail-use',True)
        self.assertEqual([i['kind'] for i in plan['items']],['service','command','command','skill'])
        self.assertEqual([k['kind'] for k in plan['keep']],['accounts'])
        self.assertEqual({(m['kind'],m['reason']) for m in plan['manual']},{('service','a background job of your own uses it'),('skill','it may hold changes of yours')})
        self.assertNotIn('s3cret',json.dumps(plan))
        self.assertEqual(sorted(str(p) for p in self.root.rglob('*')),before)
        self.assertEqual(self.ran,[])

    @unittest.skipIf(os.name=='nt','POSIX only')
    def test_uninstall_removes_the_tool_and_keeps_the_user(self):
        self.member();r=self.root
        done=u.uninstall('mail-use',False)
        self.assertTrue(done['ok'],done)
        for gone in ('bin/mail-use','bin/mailbox','.agents/skills/mail-use','Library/LaunchAgents/com.leeguoo.mailbox.test.plist'): self.assertFalse(os.path.lexists(r/gone),gone)
        for stays in ('.config/mailbox/auth.json','.claude/skills/mail-use/SKILL.md','Library/LaunchAgents/com.leeguoo.my-backup.plist','state/removed/mail-use/com.leeguoo.mailbox.test.plist'): self.assertTrue((r/stays).exists(),stays)
        self.assertEqual([a[:2] for a in self.ran],[['launchctl','bootout']])
        self.assertFalse(u.uninstall('mail-use',False)['installed'])
        with self.assertRaisesRegex(RuntimeError,'Unknown'): u.uninstall('shikigami',True)

    @unittest.skipIf(os.name=='nt','POSIX only')
    def test_uninstall_takes_a_copied_skill_that_is_still_as_published(self):
        self.member();copy=self.root/'.claude/skills/mail-use/SKILL.md'
        copy.write_bytes(self.published)
        self.assertTrue(u.uninstall('mail-use',False)['ok']);self.assertFalse(copy.parent.exists())

    @unittest.skipIf(os.name=='nt','POSIX only')
    def test_uninstall_leaves_programs_that_only_share_a_name(self):
        self.member();r=self.root
        (r/'bin/chrome-use').write_text('x');(r/'bin/agent-browser').write_text('another program')
        (r/'elsewhere').write_text('x');(r/'bin/abs').symlink_to(r/'elsewhere')
        self.assertTrue(u.uninstall('chrome-use',False)['ok'])
        self.assertFalse((r/'bin/chrome-use').exists())
        self.assertTrue((r/'bin/agent-browser').exists() and (r/'bin/abs').is_symlink())

    @unittest.skipIf(os.name=='nt','POSIX only')
    def test_uninstall_takes_the_app_of_reminders_use_and_keeps_its_record(self):
        self.member();r=self.root
        app=r/'Library/Application Support/reminders-use/reminders-use.app/Contents/MacOS/reminders-use'
        app.parent.mkdir(parents=True);app.write_text('x');(r/'bin/reminders-use').symlink_to(app)
        record=r/'Library/Group Containers/6ZPXG4KVVS.com.leeguooooo.reminders-use/state.json'
        record.parent.mkdir(parents=True);record.write_text('{}')
        done=u.uninstall('reminders-use',False)
        self.assertTrue(done['ok'],done);self.assertEqual([k['kind'] for k in done['keep']],['settings'])
        self.assertFalse(os.path.lexists(r/'bin/reminders-use') or (r/'Library/Application Support/reminders-use').exists())
        self.assertTrue(record.exists())

    @unittest.skipIf(os.name=='nt','POSIX only')
    def test_uninstall_stops_when_iphone_use_refuses(self):
        self.member();r=self.root
        (r/'.iphone-use/flows/app').mkdir(parents=True);(r/'.iphone-use/uninstall.sh').write_text('exit 1')
        (r/'bin/iphone-use').write_text('x')
        with patch.object(u,'run',return_value=(1,'refused')): done=u.uninstall('iphone-use',False)
        self.assertFalse(done['ok']);self.assertEqual({i['status'] for i in done['items']},{'kept'})
        self.assertTrue((r/'bin/iphone-use').exists() and (r/'state/kept/iphone-use-flows/app').is_dir())

    @unittest.skipIf(os.name=='nt','POSIX only')
    def test_uninstall_keeps_a_checkout_with_work_in_it(self):
        self.member();repo=self.root/'family/mail-use';repo.mkdir(parents=True)
        for out,why in (('?? notes.md\n','it has local changes or files of its own'),('!! .env\n','it has local changes or files of its own'),('!! node_modules/\n',None)):
            with patch.object(u,'run',side_effect=lambda argv,*a,**k:(0,out if 'status' in argv else '')): self.assertEqual(u.checkout_work(repo),why)
        with patch.object(u,'run',side_effect=lambda argv,*a,**k:(0,'abc commit' if 'log' in argv else '')): self.assertIn('never pushed',u.checkout_work(repo))

    def test_uninstall_asks_for_a_decision(self):
        out=io.StringIO()
        with contextlib.redirect_stdout(out): self.assertEqual(u.main(['uninstall','mail-use','--json']),2)
        self.assertIn('--dry-run',out.getvalue())

    def test_readiness_of_reminders_use_is_its_permission(self):
        for access,want in (('granted',(True,None)),('not_asked',(False,'allow-reminders')),('denied',(False,'allow-reminders')),(None,(None,None))):
            text=json.dumps(dict(ok=True,status=dict(access=access))) if access else 'no answer'
            with patch.object(u,'run',return_value=(0,text)),patch.object(u,'installed_cli',side_effect=lambda n:'/x/'+n):
                row=u.readiness(['reminders-use'])[0]
            self.assertEqual((row['ready'],row.get('step')),want)

    def test_readiness_names_the_next_step(self):
        answers={'extension':'{"data":{"connectedProfiles":[],"chromeExtension":null}}','doctor':'{"devices":[{"state":"unauthorized","problem":"x"}]}'}
        def run(argv,cwd=None,timeout=240): return 0,next((v for k,v in answers.items() if k in argv),'1.2.3')
        with patch.object(u,'run',side_effect=run),patch.object(u,'installed_cli',side_effect=lambda n:None if n=='ocs' else '/x/'+n):
            rows={r['name']:(r['ready'],r.get('step')) for r in u.readiness(['chrome-use','android-use','mail-use','ocs'])}
            self.assertEqual(rows,{'chrome-use':(False,'extension'),'android-use':(False,'allow-phone'),'mail-use':(False,'account'),'ocs':(False,'install')})
            answers['extension']='{"data":{"connectedProfiles":[{"id":"1"}]}}'
            self.assertEqual(u.readiness(['chrome-use'])[0]['ready'],True)
            answers['extension']='not json'
            self.assertIsNone(u.readiness(['chrome-use'])[0]['ready'])

    def test_catalog_uses_the_last_copy_without_a_network(self):
        def fetch(url): return (REPO/url.rsplit('/',1)[1]).read_bytes() if 'use-page' not in url else b'{"tries":[]}'
        with patch.object(u,'fetch',side_effect=fetch),patch.object(u,'installed_cli',return_value=None):
            first=u.catalog(['chrome-use'])
        self.assertEqual([t['name'] for t in first['tools']],['chrome-use']);self.assertEqual(first['tools'][0]['page'],{'tries':[]})
        with patch.object(u,'fetch',side_effect=OSError),patch.object(u,'installed_cli',return_value=None):
            self.assertEqual(len(u.catalog([],refresh=True)['tools']),len(u.NAMES))
            with patch.object(u,'STATE',self.root/'other'),self.assertRaisesRegex(RuntimeError,'network'): u.catalog([])

    def test_members_switch_is_separate_from_the_schedule(self):
        with patch.dict(os.environ,{'XDG_CONFIG_HOME':str(self.root/'cfg')}),patch.object(u,'schedule') as schedule:
            u.auto(SimpleNamespace(action='disable',members=True,hours=24));self.assertTrue(u.members_off_file().is_file())
            u.auto(SimpleNamespace(action='enable',members=True,hours=24));self.assertFalse(u.members_off_file().exists())
        schedule.assert_not_called();self.assertFalse(u.CONFIG.exists())

    @unittest.skipIf(os.name=='nt','POSIX CLI only')
    def test_pinned_install(self):
        import hashlib, tarfile
        stream=io.BytesIO()
        binary=b'#!/bin/sh\necho 1.2.3\n'
        with tarfile.open(mode='w:gz',fileobj=stream) as tar:
            item=tarfile.TarInfo('chatgpt-use')
            item.size=len(binary)
            tar.addfile(item,io.BytesIO(binary))
        archive=stream.getvalue()
        expected=hashlib.sha256(archive).hexdigest()
        def fetch(url):
            self.assertIn('/releases/download/v1.2.3/',url)
            return (expected+'  out/fixture.tar.gz').encode() if url.endswith('.sha256') else archive
        with tempfile.TemporaryDirectory() as tmp, patch.object(u,'STATE',Path(tmp)/'state'), patch.object(u,'BIN',Path(tmp)), patch.object(u,'installed_cli',return_value=None), patch.object(u,'member_asset',return_value='fixture.tar.gz'), patch.object(u,'fetch',side_effect=fetch):
            spec=['chatgpt-use@1.2.3']
            dest=Path(tmp)/'chatgpt-use'
            good=expected
            expected='0'*64
            self.assertFalse(u.install_members(spec)['ok'])
            self.assertFalse(dest.exists())
            expected=good
            self.assertTrue(u.install_members(spec)['ok'])
            self.assertEqual(dest.read_bytes(),binary)
            self.assertFalse(u.install_members(spec)['ok'])

            pin=u.pin_file('chatgpt-use')
            self.assertEqual(u.read(pin)['version'],'1.2.3')
            self.assertEqual(u.install_members(['chatgpt-use'])['items'][0]['status'],'pinned')
            self.assertTrue(u.install_members(spec,rollback=True)['ok'])
            dest.write_bytes(b'changed')
            self.assertFalse(u.install_members(spec,rollback=True)['ok'])
            self.assertEqual(dest.read_bytes(),b'changed')
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(u.main(['unpin','chatgpt-use','--json']),0)
            self.assertFalse(pin.exists())

    def test_invalid_and_conflicting_pins_never_download(self):
        with patch.object(u,'fetch') as fetch:
            for specs in [['chrome-use@../x'],['mail-use@1.0.0','mail-use@1.1.0'],['profile-use@1.0.0']]:
                with self.assertRaises(RuntimeError): u.install_members(specs)
            fetch.assert_not_called()
        with self.assertRaises(RuntimeError): u.doctor(['../other'])

    def test_dirty_skill_does_not_pull_and_does_not_force(self):
        self.args.names=[]
        def run(args,cwd=None,timeout=240):return (0,' M SKILL.md') if 'status' in args else (0,'')
        with patch.object(u,'installed_cli',return_value=None),patch.object(u,'self_upgrade'),patch.object(u,'plugin_entries',return_value=[]),patch.object(u,'git_roots',return_value=[self.root/'dirty']),patch.object(u,'run',side_effect=run) as r:
            result,code=u.upgrade(self.args)
        self.assertEqual(code,2);self.assertEqual(result['items'][0]['status'],'manual')
        self.assertFalse(any('pull' in call.args[0] for call in r.call_args_list))

    def test_plugin_failure_propagates_and_no_missing_dependencies_installed(self):
        self.args.names=['mail-use']
        entries=[{'key':'mail-use@market','scope':'user','version':'1.0.0'},{'key':'other@market','scope':'user','version':'9.0.0'}]
        def run(args,cwd=None,timeout=240):return (2,'failed') if 'update' in args and 'mail-use@market' in args else (0,'')
        with patch.object(u,'installed_cli',return_value=None),patch.object(u,'plugin_entries',return_value=entries),patch.object(u,'git_roots',return_value=[]),patch.object(u.shutil,'which',return_value='claude'),patch.object(u,'run',side_effect=run) as r:
            result,code=u.upgrade(self.args)
        self.assertEqual(code,2)
        commands=[c.args[0] for c in r.call_args_list]
        self.assertFalse(any('install' in c or 'other@market' in c or '-y' in c for c in commands))

    def test_corrupt_plugin_registry_fails_before_any_upgrades(self):
        p=u.HOME/'.claude/plugins/installed_plugins.json';p.parent.mkdir(parents=True);p.write_text('{broken')
        with patch.object(u,'step') as step:
            with self.assertRaisesRegex(RuntimeError,'Cannot read'):u.upgrade(self.args)
        step.assert_not_called()

    def test_scheduler_failure_rolls_back_consent(self):
        with patch.object(u,'SCRIPT',u.INSTALL/'use.py'),patch.object(u,'schedule',side_effect=RuntimeError('unavailable')):
            with self.assertRaisesRegex(RuntimeError,'unavailable'):u.auto(SimpleNamespace(action='enable',hours=24))
        self.assertFalse(u.read(u.CONFIG).get('enabled',False))

    def test_thermo_owner_installer_supplies_app_and_alias(self):
        feed=b'<rss><channel><item><shortVersionString>1.2.3</shortVersionString></item></channel></rss>'
        report={'items':[],'json':True}
        with patch.object(u.platform,'system',return_value='Darwin'),patch.object(u,'fetch',side_effect=[feed,b'owner installer']),patch.object(u,'thermo_version',side_effect=[None,'1.2.3']),patch.object(u,'installed_cli',return_value=None),patch.object(u,'run',return_value=(0,'')) as r:
            u.thermo_upgrade(report,False)
        self.assertTrue(any(str(c.args[0][0])=='sh' for c in r.call_args_list))
        self.assertEqual(report['items'][0]['after'],'1.2.3')
        self.assertEqual(report['items'][0]['status'],'unverified') # absent alias is not a complete install


    def test_scoped_inventory_uses_native_listing_once_and_keeps_outsiders(self):
        market='leeguooooo-plugins'
        (self.root/'.codex/plugins/cache'/market/'chrome-use').mkdir(parents=True)
        rows=[dict(name=name,marketplaceName=market,pluginId=name+'@'+market,enabled=True,version='1.2.3') for name in ('chrome-use','outside')]
        self.args.check=True
        with patch.dict(os.environ,{'CODEX_HOME':str(self.root/'.codex')}),patch.object(u,'codex_entries',side_effect=REAL_CODEX_ENTRIES),patch.object(u,'installed_cli',return_value=None),patch.object(u,'git_roots',return_value=[]),patch.object(u.shutil,'which',return_value='codex'),patch.object(u,'run',return_value=(0,json.dumps({'installed':rows}))) as run:
            result,code=u.upgrade(self.args)
            self.assertEqual(code,0)
            run.assert_called_once_with(['codex','plugin','list','--json','--marketplace',market],timeout=30)
            self.assertEqual([i['name'] for i in result['items']],['chrome-use@'+market])
            self.assertEqual(len(u.codex_entries()),2)

    def test_matching_market_subset_does_not_upgrade_unselected_plugins(self):
        market='leeguooooo-plugins'
        rows=[dict(name=name,marketplaceName=market,pluginId=name+'@'+market,enabled=True,version='1.2.3') for name in ('chrome-use','outside')]
        with patch.object(u,'codex_targets',return_value={'chrome-use@'+market:'1.2.3'}),patch.object(u,'run') as run:
            report={'items':[],'json':True}
            u.codex_upgrade(report,['chrome-use'],False,rows)
            self.assertEqual(report['items'][0]['status'],'current')
            self.assertEqual(report['items'][0]['source'],'local-marketplace')
            run.assert_not_called()

    @unittest.skipIf(os.name=='nt','POSIX executable paths')
    def test_duplicate_path_skips_alias_and_never_runs_second_binary(self):
        a,b,c=[self.root/d/'chrome-use' for d in ('a','b','c')]
        for f in (a,b,c): f.parent.mkdir()
        for f in (a,c): f.write_text('not executed');f.chmod(0o755)
        b.symlink_to(a)
        with patch.dict(os.environ,{'PATH':os.pathsep.join(str(f.parent) for f in (a,b,c))}),patch.object(u,'run') as run:
            self.assertEqual(u.shadowed_clis('chrome-use',str(a)),[str(c)])
            run.assert_not_called()

    def test_check_compares_copies_without_changing_files_or_baselines(self):
        target=self.root/'copy';source=self.root/'source'
        for d in (target,source):
            d.mkdir();(d/'SKILL.md').write_text('match')
        item=dict(name='ocs',channel='skill',status='manual',path=str(target))
        baseline={'ocs':[dict(path=str(source),hash=u.folder_hash(source),version='1.2.3')]}
        for text,expected in [('match','current'),('edited','manual')]:
            (target/'SKILL.md').write_text(text)
            report={'items':[]}
            u.refresh_copies(report,[dict(item)],baseline,['ocs'],True)
            self.assertEqual(report['items'][0]['status'],expected)
            self.assertEqual((target/'SKILL.md').read_text(),text)
            self.assertFalse((u.STATE/'copied-skills.json').exists())

    def test_thermo_matching_pair_never_reinstalls(self):
        feed=b'<rss><shortVersionString>1.2.3</shortVersionString></rss>'
        report={'items':[]}
        with patch.object(u.platform,'system',return_value='Darwin'),patch.object(u,'fetch',return_value=feed) as fetch,patch.object(u,'thermo_version',return_value='1.2.3'),patch.object(u,'installed_cli',return_value='thermo-use'),patch.object(u,'cli_version',return_value='1.2.3'):
            u.thermo_upgrade(report,False)
            self.assertEqual(report['items'][0]['status'],'current')
            self.assertEqual(fetch.call_count,1)

    def test_inventory_errors_are_distinct_and_never_refresh_plugins(self):
        secret='inventory-test-secret'
        cases=[(124,'timed out','timeout'),(7,'failure '+secret,'command-failed'),
               (0,'not JSON '+secret,'invalid-json'),(0,'{}','unsupported-schema'),
               (0,'{"installed":[null]}','unsupported-schema'),
               (0,'{"installed":[{"name":"motion-use"}]}','unsupported-schema')]
        for code,text,kind in cases:
            with self.subTest(kind=kind,text=text):
                report={'items':[],'json':True}
                with patch.object(u,'codex_entries',side_effect=REAL_CODEX_ENTRIES),patch.object(u.shutil,'which',return_value='/bin/codex'),patch.object(u,'run',return_value=(code,text)) as run,patch.dict(u.UPGRADE_AUTH,{'GH_TOKEN':secret}):
                    u.codex_upgrade(report,['motion-use'],False)
                self.assertEqual(run.call_count,1)
                row=report['items'][0]
                self.assertEqual(row['status'],'manual')
                self.assertEqual(row['diagnostic']['kind'],kind)
                self.assertEqual(row['diagnostic']['exitCode'],code)
                self.assertNotIn(secret,json.dumps(report))
                self.assertNotIn(secret,(u.STATE/'upgrade.log').read_text())
                self.assertEqual(u.next_step(row),'codex plugin list --json')
                if code==124:self.assertIn('30s',row['reason'])
        with patch.object(u.shutil,'which',return_value='/bin/codex'),patch.object(u,'run',return_value=(0,'{"installed":[]}')):
            self.assertEqual(REAL_CODEX_ENTRIES(),[])

    def test_host_managed_inventory_accepts_null_marketplace_source(self):
        row=dict(pluginId='motion-use@host',name='motion-use',marketplaceName='host',version='1.0.0',enabled=True,marketplaceSource=None)
        with patch.object(u,'codex_entries',side_effect=REAL_CODEX_ENTRIES),patch.object(u.shutil,'which',return_value='/bin/codex'),patch.object(u,'run',return_value=(0,json.dumps({'installed':[row]}))) as run:
            self.assertEqual(u.codex_entries(),[row])
            report={'items':[],'json':True}
            u.codex_upgrade(report,['motion-use'],False)
        self.assertEqual(report['items'][0]['status'],'manual')
        self.assertIn('owned by its host',report['items'][0]['reason'])
        self.assertTrue(all(c.args[0][1:]==['plugin','list','--json'] for c in run.call_args_list))

    def test_failed_cli_help_records_executable_exit_and_redacted_excerpt(self):
        self.args.names=['motion-use']
        exe=str(self.root/'bin/motion-use')
        secret='cli-test-secret'
        output='node: not found '+secret+'\n'+'x'*600
        with patch.object(u,'installed_cli',return_value=exe),patch.object(u,'run',return_value=(127,output)),patch.object(u,'git_roots',return_value=[]),patch.dict(u.UPGRADE_AUTH,{'GH_TOKEN':secret}):
            report,code=u.upgrade(self.args)
        self.assertEqual(code,2)
        row=report['items'][0]
        self.assertEqual(row['diagnostic']['command'],[exe,'--help'])
        self.assertEqual(row['diagnostic']['exitCode'],127)
        self.assertIn('node: not found [redacted]',row['diagnostic']['output'])
        self.assertLessEqual(len(row['diagnostic']['output']),501)
        self.assertNotIn(secret,json.dumps(report))
        log=(u.STATE/'upgrade.log').read_text()
        self.assertIn(json.dumps(exe,ensure_ascii=False),log);self.assertNotIn(secret,log)
        out=io.StringIO()
        with contextlib.redirect_stdout(out):u.print_report(report,verbose=True)
        self.assertIn('node: not found [redacted]',out.getvalue())

    def test_report_hint_keeps_command_on_its_own_line(self):
        row=dict(name='motion-use',channel='cli',status='unverified',exitCode=127,reason='CLI help could not be read; upgrade support not determined')
        for lang in ('en','zh'):
            out=io.StringIO()
            with patch.object(u,'UI_LANG',lang),contextlib.redirect_stdout(out):
                u.print_report({'items':[row]})
            lines=out.getvalue().splitlines()
            self.assertIn('  use report --verbose',lines)
            self.assertTrue(any(line.startswith('Log: ' if lang=='en' else '日志：') for line in lines))
            self.assertFalse(any('use report --verbose' in line and 'upgrade.log' in line for line in lines))

    def test_codex_refresh_preserves_enabled_state_and_scope(self):
        before={'pluginId':'motion-use@family','name':'motion-use','marketplaceName':'family','version':'1.0.0','enabled':False,'marketplaceSource':{'sourceType':'git'}}
        report={'items':[],'json':True}
        after=dict(before,version='2.0.0')
        with patch.object(u,'codex_entries',side_effect=[[before],[after]]),patch.object(u,'codex_targets',return_value={'motion-use@family':'2.0.0'}),patch.object(u.shutil,'which',return_value='codex'),patch.object(u,'run',return_value=(0,'{}')) as run:
            u.codex_upgrade(report,['motion-use'],False)
        self.assertEqual(report['items'][0]['status'],'updated')
        self.assertFalse(report['items'][0]['enabledAfter'])
        self.assertEqual(run.call_args.args[0],['codex','plugin','marketplace','upgrade','family','--json'])
        report={'items':[],'json':True}
        outsider=dict(before,pluginId='other@family',name='other')
        with patch.object(u,'codex_entries',return_value=[before,outsider]),patch.object(u,'run') as run:
            u.codex_upgrade(report,['motion-use'],False)
        run.assert_not_called();self.assertEqual(report['items'][0]['status'],'manual')

    def test_codex_full_family_refresh_includes_manager_plugins(self):
        rows=[{'pluginId':n+'@family','name':n,'marketplaceName':'family','version':'1.0.0','enabled':True,'marketplaceSource':{'sourceType':'git'}} for n in ['motion-use','use-family','use-manager']]
        report={'items':[],'json':True}
        with patch.object(u,'codex_entries',return_value=rows),patch.object(u,'codex_targets',return_value={}),patch.object(u.shutil,'which',return_value='codex'),patch.object(u,'run',return_value=(0,'{}')) as run:
            u.codex_upgrade(report,u.NAMES+['use-family'],False)
        run.assert_called_once()
        self.assertFalse(any(i['status']=='manual' for i in report['items']))

    def test_codex_noop_against_newer_target_is_not_success(self):
        row={'pluginId':'motion-use@family','name':'motion-use','marketplaceName':'family','version':'1.0.0','enabled':True,'marketplaceSource':{'sourceType':'git'}}
        report={'items':[],'json':True}
        with patch.object(u,'codex_entries',return_value=[row]),patch.object(u,'codex_targets',return_value={'motion-use@family':'2.0.0'}),patch.object(u.shutil,'which',return_value='codex'),patch.object(u,'run',return_value=(0,'{}')):
            u.codex_upgrade(report,['motion-use'],False)
        self.assertEqual(report['items'][0]['status'],'failed')

    def test_mac_scheduler_does_not_restart_an_active_job(self):
        launcher=u.BIN/'use';u.BIN.mkdir();launcher.write_text(u.MARKER)
        calls=[]
        def run(args,cwd=None,timeout=240):calls.append(list(map(str,args)));return (1,'not loaded') if 'print' in args else (0,'')
        with patch.object(u,'run',side_effect=run),patch.object(u.os,'getuid',return_value=501,create=True):
            u.schedule('Darwin',True)
        self.assertFalse(any('bootout' in c for c in calls))
        self.assertTrue(any('bootstrap' in c for c in calls))
        import plistlib
        data=plistlib.loads((u.HOME/'Library/LaunchAgents/com.leeguooooo.use-upgrade.plist').read_bytes())
        self.assertEqual(data['ProgramArguments'][0],str(launcher))
        self.assertEqual(data['ProgramArguments'][1],'upgrade')
        self.assertEqual(data['StartInterval'],3600)

    def test_mac_scheduler_migrates_legacy_verb_without_restarting_loaded_job(self):
        import plistlib
        launcher=u.BIN/'use';u.BIN.mkdir();launcher.write_text(u.MARKER)
        p=u.HOME/'Library/LaunchAgents/com.leeguooooo.use-upgrade.plist';p.parent.mkdir(parents=True)
        old=[str(launcher),'update','--automatic','--json','--context',str(u.STATE/'scheduler-context.json')]
        p.write_bytes(plistlib.dumps({'ProgramArguments':old}))
        with patch.object(u,'run',return_value=(0,'')) as run,patch.object(u.os,'getuid',return_value=501,create=True):u.schedule('Darwin',True)
        self.assertEqual(plistlib.loads(p.read_bytes())['ProgramArguments'][1],'upgrade')
        self.assertFalse(any(c.args[0][1] in ('bootstrap','bootout') for c in run.call_args_list))


    def test_verified_copy_updates_with_backup_and_keeps_local_edits(self):
        old=self.root/'old';new=self.root/'new';target=self.root/'.agents/skills/ocs'
        for p in (old,new,target):p.mkdir(parents=True)
        (old/'SKILL.md').write_text('old');(target/'SKILL.md').write_text('old');(new/'SKILL.md').write_text('new')
        baseline={'ocs':[{'path':str(old),'hash':u.folder_hash(old),'version':'1.0.0'}]}
        latest={'ocs':[{'path':str(new),'hash':u.folder_hash(new),'version':'2.0.0'}]}
        item=dict(name='ocs',path=str(target),channel='skill',status='manual')
        report={'items':[],'json':True}
        with patch.object(u,'canonical_sources',return_value=latest),patch.object(u,'published_skill',return_value=False):u.refresh_copies(report,[dict(item)],baseline,['ocs'],False)
        self.assertEqual((target/'SKILL.md').read_text(encoding='utf-8'),'new')
        self.assertEqual(report['items'][0]['status'],'updated')
        self.assertEqual((Path(report['items'][0]['backup'])/'SKILL.md').read_text(encoding='utf-8'),'old')
        (target/'SKILL.md').write_text('my own edits')
        report={'items':[],'json':True}
        with patch.object(u,'canonical_sources',return_value=latest),patch.object(u,'published_skill',return_value=False):u.refresh_copies(report,[dict(item)],baseline,['ocs'],False)
        self.assertEqual(report['items'][0]['status'],'manual')
        self.assertEqual((target/'SKILL.md').read_text(encoding='utf-8'),'my own edits')

    def test_skill_only_copy_of_root_level_plugin_is_current(self):
        source=self.root/'cache/message-use/0.1.2';target=self.root/'.claude/skills/message-use'
        for p in (source,target):p.mkdir(parents=True)
        (source/'SKILL.md').write_text('skill');(source/'README.md').write_text('repo files');(target/'SKILL.md').write_text('skill')
        latest={'message-use':[{'path':str(source),'hash':u.folder_hash(source),'version':'0.1.2'}]}
        item=dict(name='message-use',path=str(target),channel='skill',status='manual')
        report={'items':[],'json':True}
        with patch.object(u,'canonical_sources',return_value=latest),patch.object(u,'published_skill',return_value=False):u.refresh_copies(report,[dict(item)],{},['message-use'],False)
        self.assertEqual(report['items'][0]['status'],'current')
        (target/'SKILL.md').write_text('my own edits')
        report={'items':[],'json':True}
        with patch.object(u,'canonical_sources',return_value=latest),patch.object(u,'published_skill',return_value=False):u.refresh_copies(report,[dict(item)],{},['message-use'],False)
        self.assertEqual(report['items'][0]['status'],'manual')
        self.assertEqual((target/'SKILL.md').read_text(encoding='utf-8'),'my own edits')

    def test_installer_marked_copy_is_owner_managed_until_edited(self):
        import hashlib
        target=self.root/'.agents/skills/iphone-use';target.mkdir(parents=True)
        (target/'SKILL.md').write_text('installed by owner')
        digest=hashlib.sha256(b'installed by owner').hexdigest()
        (target/'.iphone-use-release').write_text('format=1\nrelease_ref=v0.21.0\nskill_sha256='+digest+'\n')
        unmanaged=[];list(u.git_roots(['iphone-use'],unmanaged))
        self.assertEqual([(i['path'],i['status']) for i in unmanaged],[(str(target),'owner-managed')])
        (target/'SKILL.md').write_text('edited')
        unmanaged=[];list(u.git_roots(['iphone-use'],unmanaged))
        self.assertEqual(unmanaged[0]['status'],'manual')

    def test_manager_plugin_follows_use_family_in_upgrades_and_reports(self):
        self.assertEqual(u.plugin_names(['use-family']),['use-family','use-manager'])
        self.assertEqual(u.plugin_names(['chrome-use']),['chrome-use'])
        self.assertEqual(u.tool_name(dict(name='use-manager@leeguooooo-plugins')),'use-family')

    def test_every_family_plugin_brings_the_manager(self):
        market=json.loads((REPO/'.claude-plugin/marketplace.json').read_text(encoding='utf-8'))
        entries={p['name']:p for p in market['plugins']}
        for name in u.NAMES:  # use-family declares its own in plugin.json
            self.assertIn('use-manager',entries[name].get('dependencies',[]),name)
        bundle=json.loads((REPO/'plugins/use-family/.claude-plugin/plugin.json').read_text(encoding='utf-8'))
        self.assertIn('use-manager',bundle['dependencies'])
        manager=json.loads((REPO/'plugins/use-manager/.claude-plugin/plugin.json').read_text(encoding='utf-8'))
        self.assertFalse(manager.get('dependencies'))  # no cycle, nothing else installed
        self.assertEqual(entries['use-manager']['source'],'./plugins/use-manager')
        for version in (manager['version'],bundle['version'],entries['use-manager']['version'],entries['use-family']['version']):
            self.assertEqual(version,u.VERSION)

    def test_use_family_copy_matches_canonical_manager(self):
        # Old installers and cached scripts still fetch plugins/use-family/scripts/use.py.
        self.assertEqual((REPO/'plugins/use-family/scripts/use.py').read_bytes(),SOURCE.read_bytes())

    @unittest.skipIf(os.name=='nt','POSIX hook script')
    def test_manager_bootstrap_never_blocks_session_start(self):
        script=REPO/'plugins/use-manager/scripts/bootstrap-use.sh'
        hooks=json.loads((REPO/'plugins/use-manager/hooks/hooks.json').read_text(encoding='utf-8'))
        self.assertEqual(hooks['hooks']['SessionStart'][0]['matcher'],'startup')
        e=dict(os.environ,HOME=str(self.root),USE_MANAGER_HOME=str(self.root/'install'),USE_MANAGER_BIN=str(self.root/'bin'),USE_MANAGER_STATE=str(self.root/'state'),PATH='/usr/bin:/bin:'+str(Path(sys.executable).parent))
        done=subprocess.run(['sh',str(script)],env=dict(e,USE_NO_MANAGER='1'),capture_output=True,text=True)
        self.assertEqual(done.returncode,0);self.assertFalse((self.root/'bin/use').exists())
        broken=self.root/'broken';(broken/'scripts').mkdir(parents=True);(broken/'scripts/use.py').write_text('raise SystemExit(3)\n')
        (broken/'scripts/bootstrap-use.sh').write_bytes(script.read_bytes())
        done=subprocess.run(['sh',str(broken/'scripts/bootstrap-use.sh')],env=e,capture_output=True,text=True)
        self.assertEqual(done.returncode,0);self.assertIn('could not install',done.stderr)

    def test_release_is_read_without_a_signed_in_gh(self):
        answer=b'{"tag_name":"use-v9.9.9"}'
        for found,ran in ((None,None),('/x/gh',(4,'please run gh auth login'))):
            with patch.object(u.shutil,'which',return_value=found),patch.object(u,'run',return_value=ran),patch.object(u,'fetch',return_value=answer):
                self.assertEqual(u.release()[0],'9.9.9')
        with patch.object(u.shutil,'which',return_value=None),patch.object(u,'fetch',side_effect=OSError('offline')):
            with patch.object(u.urllib.request,'urlopen',side_effect=OSError('offline')),self.assertRaisesRegex(RuntimeError,'release metadata'): u.release()

    def test_release_is_found_without_the_api(self):
        page=MagicMock(); page.__enter__.return_value.geturl.return_value='https://github.com/leeguooooo/plugins/releases/tag/use-v9.9.9'
        with patch.object(u.shutil,'which',return_value=None),patch.object(u,'fetch',side_effect=OSError('403 rate limit exceeded')),patch.object(u.urllib.request,'urlopen',return_value=page):
            version,data=u.release()
        self.assertEqual(version,'9.9.9')
        self.assertEqual([a['browser_download_url'] for a in data['assets']],['https://github.com/leeguooooo/plugins/releases/download/use-v9.9.9/use-v9.9.9.tar.gz'+x for x in ('','.sha256')])

    def test_release_checksum_is_required_before_install(self):
        import io,tarfile,hashlib
        blob=io.BytesIO()
        with tarfile.open(fileobj=blob,mode='w:gz') as tar:
            member=tarfile.TarInfo('use.py');content=SOURCE.read_bytes();member.size=len(content);tar.addfile(member,io.BytesIO(content))
        archive=blob.getvalue();name='use-v0.15.2.tar.gz'
        data={'tag_name':'use-v0.15.2','assets':[{'name':n,'browser_download_url':'https://github.com/leeguooooo/plugins/releases/download/use-v0.15.2/'+n} for n in (name,name+'.sha256')]}
        with patch.object(u,'fetch',side_effect=[archive,(hashlib.sha256(archive).hexdigest()+'  '+name).encode()]):self.assertEqual(u.release_script(data),SOURCE.read_bytes())
        with patch.object(u,'fetch',side_effect=[archive,('0'*64+'  '+name).encode()]):
            with self.assertRaisesRegex(RuntimeError,'checksum'):u.release_script(data)
        self.assertFalse(u.INSTALL.exists())


    def test_auto_member_optout_filters_every_channel(self):
        self.args.automatic=True
        u.save(u.CONFIG,{'enabled':True,'intervalHours':24})
        with patch.dict(os.environ,{'CI':'','USE_NO_AUTO_UPGRADE':'','MAIL_USE_NO_AUTO_UPGRADE':'1'}),patch.object(u,'installed_cli',return_value=None),patch.object(u,'git_roots',return_value=[]) as git,patch.object(u,'codex_upgrade') as codex,patch.object(u,'plugin_entries',return_value=[{'key':'mail-use@market','scope':'user','version':'1.0.0'}]),patch.object(u,'step') as step:
            u.upgrade(self.args)
        self.assertEqual(git.call_args.args[0],['chrome-use'])
        self.assertEqual(codex.call_args.args[1],['chrome-use'])
        step.assert_not_called()

    def test_unknown_target_and_any_downgrade_are_not_verified(self):
        report={'items':[],'json':True}
        with patch.object(u,'run',return_value=(0,'')):
            self.assertEqual(u.step(report,'x','cli',['x'],before='2.0.0',after=lambda:'1.0.0')['status'],'failed')
            self.assertEqual(u.step(report,'x','cli',['x'],before='2.0.0',after=lambda:'3.0.0')['status'],'unverified')

    def test_timeout_terminates_own_descendant_before_return(self):
        marker=self.root/'late';ready=self.root/'ready'
        child="from pathlib import Path;import time;Path(%r).write_text('ready');time.sleep(1.2);Path(%r).write_text('late')"%(str(ready),str(marker))
        parent="import subprocess,sys,time;subprocess.Popen([sys.executable,'-c',%r]);time.sleep(8)"%child
        code,_=u.run([sys.executable,'-c',parent],timeout=.8)
        self.assertEqual(code,124);self.assertTrue(ready.exists())
        u.time.sleep(1.4);self.assertFalse(marker.exists())
        self.assertEqual(u.run([sys.executable,'-c','print(123)'])[0],0)

    def test_thermo_codex_plugin_without_cli_installs_its_app(self):
        self.args.names=['thermo-use']
        with patch.object(u,'installed_cli',return_value=None),patch.object(u,'thermo_version',return_value=None),patch.object(u,'codex_entries',return_value=[{'name':'thermo-use'}]),patch.object(u,'thermo_upgrade') as thermo,patch.object(u,'codex_upgrade'),patch.object(u,'git_roots',return_value=[]):
            u.upgrade(self.args)
        thermo.assert_called_once()

    def test_scheduler_context_preserves_custom_paths_and_optouts(self):
        u.BIN.mkdir();(u.BIN/'use').write_text(u.MARKER)
        with patch.dict(os.environ,{'MAIL_USE_NO_AUTO_UPGRADE':'1'}),patch.object(u,'run',return_value=(1,'not registered')):
            with self.assertRaises(RuntimeError):u.schedule('Windows',True)
        context=u.read(u.STATE/'scheduler-context.json')
        self.assertEqual(context['USE_MANAGER_STATE'],str(u.STATE))
        self.assertEqual(context['USE_MANAGER_HOME'],str(u.INSTALL))
        self.assertEqual(context['USE_FAMILY_DIR'],str(u.BASE))
        self.assertEqual(context['MAIL_USE_NO_AUTO_UPGRADE'],'1')
        with patch.dict(os.environ,{},clear=False):
            u.apply_context(u.STATE/'scheduler-context.json')
        self.assertEqual(u.CONFIG,u.STATE/'config.json')

    def test_installed_custom_state_is_remembered_without_environment(self):
        u.install_bytes(SOURCE.read_bytes(),u.VERSION)
        u.save(u.CONFIG,{'enabled':True,'intervalHours':24})
        u.save(u.STATE/'last-attempt.json',{'at':u.time.time()})
        e=dict(os.environ)
        for key in ('USE_MANAGER_STATE','USE_MANAGER_HOME','USE_MANAGER_BIN','USE_FAMILY_DIR'):e.pop(key,None)
        e.pop('CI',None);e.pop('USE_NO_AUTO_UPGRADE',None)
        result=json.loads(subprocess.check_output([sys.executable,str(u.INSTALL/'use.py'),'upgrade','--automatic','--json'],env=e,text=True))
        self.assertEqual(result['skipped'],'not due')

    def test_compact_report_groups_tools_and_preserved_copies(self):
        rows=[{'name':'chrome-use','channel':'cli','status':'current'} for _ in range(60)]
        rows += [dict(name='mail-use@market',channel=c,status='updated',before='1.0.0',after='2.0.0') for c in ('plugin','codex-plugin')]
        rows += [dict(name='android-use',channel='skill',status='manual',path='/skills/'+p,reason='local copy differs from known owner baseline; preserved') for p in ('a','b')]
        out=io.StringIO()
        with contextlib.redirect_stdout(out):u.print_report({'items':rows})
        text=out.getvalue()
        self.assertIn('1 个已更新',text);self.assertIn('1 个工具的 2 份技能副本',text)
        self.assertNotIn('chrome-use',text);self.assertLess(len(text.splitlines()),13)
        self.assertIn('Claude 插件',text);self.assertIn('Codex 插件',text)

    def test_problems_are_grouped_per_tool_with_next_steps(self):
        rows=[dict(name='wechat-use',channel='cli',status='failed',exitCode=2,reason='owner command failed; see private upgrade log'),
              dict(name='wechat-use',channel='skill',status='failed',exitCode=128,path=str(u.HOME/'family/wechat-use'),reason='Git history diverged; local checkout preserved'),
              dict(name='motion-use',channel='cli',status='unverified',exitCode=1,reason='CLI help could not be read; upgrade support not determined')]
        for lang in ('en','zh'):
            out=io.StringIO()
            with patch.object(u,'UI_LANG',lang),contextlib.redirect_stdout(out):u.print_report({'items':rows})
            text=out.getvalue()
            self.assertEqual(text.count('✗ wechat-use'),1);self.assertIn('! motion-use',text)
            self.assertIn('1 failed · 1 needs attention' if lang=='en' else '1 个失败 · 1 个需处理',text)
            self.assertIn('→ wechat-use upgrade',text);self.assertIn('→ motion-use --help',text)
            self.assertIn('→ git -C '+os.path.join('~','family','wechat-use')+' status -sb',text)
            self.assertNotIn(str(u.HOME),text)

    def test_one_block_per_tool_with_problems_last(self):
        rows=[dict(name='thermo-use@m',channel='plugin',status='updated',before='0.4.1',after='0.4.2'),
              dict(name='thermo-use',channel='app',status='pending',reason='Thermo update requested; installed App has not reached the target version yet'),
              dict(name='message-use',channel='skill',status='updated',path='/s',backup='/b',before=None,after='0.1.3')]
        out=io.StringIO()
        with patch.object(u,'UI_LANG','en'),contextlib.redirect_stdout(out):u.print_report({'items':rows})
        lines=out.getvalue().splitlines()
        self.assertEqual(sum('thermo-use' in l for l in lines),1)
        self.assertLess(next(n for n,l in enumerate(lines) if 'message-use' in l),next(n for n,l in enumerate(lines) if 'thermo-use' in l))
        self.assertIn('✓ message-use  skill copy  0.1.3',out.getvalue());self.assertIn('! thermo-use',out.getvalue())

    def test_colors_only_on_request_or_terminal(self):
        rows=[dict(name='mail-use',channel='cli',status='updated',before='1.0.0',after='2.0.0'),
              dict(name='wechat-use',channel='cli',status='failed',exitCode=2,reason='owner command failed; see private upgrade log')]
        for env,colored in (({'FORCE_COLOR':'1'},True),({'FORCE_COLOR':'1','NO_COLOR':'1'},False),({'FORCE_COLOR':'1','TERM':'dumb'},False),({},False)):
            out=io.StringIO()
            with patch.dict(os.environ,{'TERM':'xterm',**env}),contextlib.redirect_stdout(out):
                if 'NO_COLOR' not in env:os.environ.pop('NO_COLOR',None)
                if not env:os.environ.pop('FORCE_COLOR',None)
                u.print_report({'items':rows})
            text=out.getvalue()
            if colored:self.assertIn('\033[32;1m✓',text);self.assertIn('\033[31;1m✗',text)
            else:self.assertNotIn('\033[',text)

    def test_english_summary_uses_singular_forms(self):
        rows=[dict(name='mail-use',channel='cli',status='failed',exitCode=2,reason='owner command failed; see private upgrade log'),
              dict(name='android-use',channel='skill',status='manual',path='/skills/a',reason='local copy differs from known owner baseline; preserved')]
        out=io.StringIO()
        with patch.object(u,'UI_LANG','en'),contextlib.redirect_stdout(out):u.print_report({'items':rows})
        text=out.getvalue()
        self.assertIn('1 failed',text);self.assertIn('1 skill copy of 1 tool untouched',text)

    def test_host_and_installer_markers_do_not_change_skill_hash(self):
        a,b=self.root/'a',self.root/'b'
        for d in (a,b):d.mkdir();(d/'SKILL.md').write_text('---\nname: x\n---\n')
        (b/'.in_use').write_text('');(b/'.iphone-use-release').write_text('v1')
        self.assertEqual(u.folder_hash(a),u.folder_hash(b))
        (b/'notes.md').write_text('edit')
        self.assertNotEqual(u.folder_hash(a),u.folder_hash(b))

    def test_skill_pull_that_moves_head_is_reported_as_updated(self):
        (u.BASE/'chrome-use').mkdir(parents=True)
        heads=iter(['abc1234\n','def5678\n'])
        def run(args,cwd=None,timeout=240):
            if 'rev-parse' in args and '--show-toplevel' in args:return 0,str(u.BASE/'chrome-use')+'\n'
            if 'rev-parse' in args:return 0,next(heads)
            return 0,''
        with patch.object(u,'run',side_effect=run),patch.object(u,'installed_cli',return_value=None),patch.object(u,'plugin_entries',return_value=[]):
            report,code=u.upgrade(SimpleNamespace(automatic=False,check=False,json=True,names=['chrome-use']))
        row=next(i for i in report['items'] if i['channel']=='skill')
        self.assertEqual((row['status'],row['before'],row['after']),('updated','abc1234','def5678'));self.assertEqual(code,0)
        out=io.StringIO()
        with contextlib.redirect_stdout(out):u.print_report(report)
        self.assertIn('✓ chrome-use  技能  abc1234 → def5678',out.getvalue())

    def test_failure_keeps_safe_reason_and_repository_path(self):
        report={'items':[],'json':True}
        with patch.object(u,'run',return_value=(128,'private diagnostic\nfatal: Not possible to fast-forward, aborting.')):
            row=u.step(report,'wechat-use','skill',['git','pull','--ff-only'])
        self.assertEqual(row['reason'],'Git history diverged; local checkout preserved')
        self.assertNotIn('private diagnostic',json.dumps(report))
        self.assertIn('无法安全快进',u.human_reason(row))

    def test_report_is_read_only_and_json_preserves_saved_schema(self):
        report={'ok':False,'items':[{'name':'wechat-use','channel':'skill','status':'failed','exitCode':128}]}
        u.save(u.STATE/'last-report.json',report)
        before=(u.STATE/'last-report.json').read_bytes();out=io.StringIO()
        with patch.object(u,'upgrade') as upgrade,contextlib.redirect_stdout(out):code=u.main(['report','--json'])
        self.assertEqual(code,2);upgrade.assert_not_called()
        self.assertEqual(json.loads(out.getvalue()),report)
        self.assertEqual((u.STATE/'last-report.json').read_bytes(),before)

    def test_legacy_report_recovers_only_its_own_failure_entry(self):
        at=u.datetime.datetime(2026,10,21,20,8,45).timestamp()
        report={'started':at-10,'finished':at+10,'items':[dict(name='wechat-use',channel='skill',status='failed',exitCode=128)]}
        u.save(u.STATE/'last-report.json',report)
        (u.STATE/'upgrade.log').write_text('\n2026-10-20T20:08:45 skill wechat-use\nHTTP 403\n\n2026-10-21T20:08:45 skill wechat-use\nfatal: Not possible to fast-forward, aborting.\n')
        loaded=u.load_report()
        self.assertEqual(loaded['items'][0]['reason'],'Git history diverged; local checkout preserved')
        self.assertNotIn('reason',u.read(u.STATE/'last-report.json')['items'][0])

    def test_progress_is_tty_only_and_verbose_keeps_paths(self):
        out=io.StringIO()
        with contextlib.redirect_stderr(out),patch.object(out,'isatty',return_value=True):
            u.progress({'json':True},'hidden')
        self.assertEqual(out.getvalue(),'')
        row=dict(name='x',channel='skill',status='failed',exitCode=128,path='/test/checkout',reason='Git history diverged; local checkout preserved')
        with contextlib.redirect_stdout(out):u.print_report({'items':[row]},verbose=True)
        self.assertIn('/test/checkout',out.getvalue());self.assertIn('完整明细',out.getvalue())

    def test_language_precedence_and_english_fallback(self):
        with patch.dict(os.environ,{'USE_LANG':'zh','LANGUAGE':'','LC_ALL':'en_US.UTF-8','LC_MESSAGES':'','LANG':'zh_CN.UTF-8'},clear=True):
            self.assertEqual(u.choose_language(),'zh')
            self.assertEqual(u.choose_language('en'),'en')
            self.assertEqual(u.choose_language('auto'),'en')
        with patch.dict(os.environ,{'LANGUAGE':'zh_CN','LC_ALL':'C'},clear=True):
            self.assertEqual(u.choose_language(),'en');self.assertEqual(u.choose_language('zh'),'zh')
        for locale,expected in [('zh_CN.UTF-8','zh'),('zh-Hant','zh'),('en_GB.UTF-8','en'),('ja_JP.UTF-8','en'),('C','en'),('POSIX','en')]:
            with patch.dict(os.environ,{'LANG':locale},clear=True):self.assertEqual(u.choose_language(),expected)

    def test_both_report_languages_and_json_are_consistent(self):
        report={'ok':False,'items':[dict(name='mail-use',channel='cli',status='pending',reason='GitHub API rate limit reached; CLI upgrade deferred'),dict(name='wechat-use',channel='skill',status='failed',reason='Git history diverged; local checkout preserved'),dict(name='android-use',channel='skill',status='manual',reason='local copy differs from known owner baseline; preserved',path='/skills/a')]}
        u.save(u.STATE/'last-report.json',report)
        for lang in ('en','zh'):
            out=io.StringIO()
            with contextlib.redirect_stdout(out):self.assertEqual(u.main(['report','--lang',lang,'--verbose']),2)
            text=out.getvalue()
            self.assertIn('GitHub',text)
            if lang=='en':self.assertNotRegex(text,r'[\u4e00-\u9fff]');self.assertIn('rate limited',text)
            else:self.assertIn('限流',text);self.assertIn('历史已分叉',text)
            out=io.StringIO()
            with contextlib.redirect_stdout(out):u.main(['--lang',lang,'report','--json'])
            self.assertEqual(json.loads(out.getvalue()),report)

    def test_help_and_errors_have_both_languages(self):
        for lang,word in [('en','output language'),('zh','输出语言')]:
            out=io.StringIO()
            with contextlib.redirect_stdout(out),self.assertRaises(SystemExit) as raised:u.main(['--lang',lang,'--help'])
            self.assertEqual(raised.exception.code,0);self.assertIn(word,out.getvalue())
            with patch.object(u,'read',return_value={}):
                err=io.StringIO()
                with contextlib.redirect_stderr(err):self.assertEqual(u.main(['--lang',lang,'report']),2)
                self.assertIn('No upgrade report' if lang=='en' else '尚无升级报告',err.getvalue())

    def test_rate_limit_defers_all_clis_without_owner_requests(self):
        with patch.object(u,'github_limit_reached',return_value=True),patch.object(u,'installed_cli',side_effect=lambda n:n),patch.object(u,'cli_version',return_value='1.0.0'),patch.object(u,'run') as run,patch.object(u,'git_roots',return_value=[]):
            report,code=u.upgrade(self.args)
        self.assertEqual(code,2);run.assert_not_called()
        self.assertEqual([r['status'] for r in report['items']],['pending','pending'])

    def test_unknown_target_never_runs_installer_or_mislabels_wechat_support(self):
        self.args.names=['wechat-use']
        with patch.object(u,'installed_cli',return_value='wechat-use'),patch.object(u,'run',side_effect=lambda a,**kw:(0,'Commands: status') if a[-1]=='--help' else (1,'HTTP 403')),patch.object(u,'cli_version',return_value='1.19.1'),patch.object(u,'git_roots',return_value=[]),patch.object(u,'step') as step:
            report,code=u.upgrade(self.args)
        step.assert_not_called();self.assertEqual(code,2)
        self.assertEqual(report['items'][0]['status'],'unverified')
        self.assertEqual(report['items'][0]['reason'],'remote access denied (HTTP 403)')

    def test_current_cli_does_not_reinstall(self):
        with patch.object(u,'installed_cli',side_effect=lambda n:n),patch.object(u,'run',return_value=(0,'Commands: upgrade')),patch.object(u,'cli_version',return_value='1.0.0'),patch.object(u,'expected_cli',return_value='1.0.0'),patch.object(u,'git_roots',return_value=[]),patch.object(u,'step') as step:
            report,code=u.upgrade(self.args)
        step.assert_not_called();self.assertEqual(code,0)
        self.assertTrue(all(r['status']=='current' for r in report['items']))

    def test_gh_auth_is_ephemeral_and_never_enters_report(self):
        secret='gho_'+('test_credential_'*3)
        with patch.dict(os.environ,{},clear=True),patch.dict(u.UPGRADE_AUTH,{},clear=True),patch.object(u.shutil,'which',return_value='gh'),patch.object(u,'run',return_value=(0,secret)):
            with self.real_auth():
                self.assertEqual(u.env()['GH_TOKEN'],secret)
                self.assertEqual(u.env()['GITHUB_TOKEN'],secret)
                self.assertNotIn('GH_TOKEN',os.environ)
                u.write_log('owner echoed '+secret)
                self.assertNotIn(secret,(u.STATE/'upgrade.log').read_text(encoding='utf-8'))
                u.PROBES['fake']=(0,'cached '+secret)
            self.assertEqual(u.UPGRADE_AUTH,{})
            self.assertEqual(u.PROBES,{})
            with self.assertRaises(RuntimeError):
                with self.real_auth():raise RuntimeError('stop')
            self.assertEqual(u.UPGRADE_AUTH,{})

    def test_captured_subprocess_output_redacts_known_tokens(self):
        secret='test-token-not-a-real-credential'
        with patch.dict(u.UPGRADE_AUTH,{'GH_TOKEN':secret},clear=True):
            code,text=u.run([sys.executable,'-c',f'print({secret!r})'])
        self.assertEqual(code,0);self.assertEqual(text.strip(),'[redacted]')

    def test_utf8_state_and_unicode_install_paths(self):
        data={'path':'工具/安装目录','message':'中文 and English'}
        u.save(u.STATE/'unicode.json',data)
        self.assertEqual(json.loads((u.STATE/'unicode.json').read_bytes().decode('utf-8')),data)
        self.assertEqual(u.read(u.STATE/'unicode.json'),data)
        with patch.object(u,'INSTALL',self.root/'安装目录'):
            u.install_bytes(SOURCE.read_bytes(),u.VERSION)
            self.assertEqual(subprocess.check_output([sys.executable,str(u.INSTALL/'use.py'),'--version'],text=True).strip(),u.VERSION)

    def test_rate_limit_cache_is_validated_and_auth_does_not_use_anonymous_limit(self):
        # Read the original helper, not the default isolated-upgrade mock.
        # Restore only the function from source in a fresh isolated module.
        module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
        module.STATE=u.STATE
        at=u.time.time()+300
        with patch.dict(os.environ,{},clear=True),patch.dict(module.UPGRADE_AUTH,{},clear=True),patch.object(module.urllib.request,'urlopen',return_value=io.StringIO(json.dumps({'resources':{'core':{'remaining':0,'reset':at}}}))) as request:
            self.assertTrue(module.github_limit_reached());self.assertTrue(module.github_limit_reached())
            self.assertEqual(request.call_count,1)
        with patch.dict(os.environ,{'GH_TOKEN':'test-token-not-a-secret'},clear=True),patch.object(module.urllib.request,'urlopen',return_value=io.StringIO(json.dumps({'resources':{'core':{'remaining':500,'reset':at}}}))):
            self.assertFalse(module.github_limit_reached())
        u.save(u.STATE/'github-api-limit.json',{'reset':'bad value'})
        with patch.dict(os.environ,{},clear=True),patch.object(module.urllib.request,'urlopen',side_effect=OSError('offline')):
            self.assertFalse(module.github_limit_reached())

if __name__=='__main__':unittest.main()
