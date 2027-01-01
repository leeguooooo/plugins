#!/usr/bin/env python3
# use-family managed CLI
"""Upgrade use itself or update installed family tools. Standard library only."""
import argparse
import contextlib
import datetime
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import time
import io
import hashlib
import tarfile
import urllib.request
import tempfile
import plistlib
import xml.etree.ElementTree as ET
from pathlib import Path

VERSION = '0.28.1'
MARKER = '# use-family managed CLI'
NAMES = 'android-use chrome-use cookie-use iphone-use mail-use wechat-use discord-use profile-use bitwarden-use chatgpt-use image-use memory-use ocs sflow message-use reminders-use paste-use motion-use thermo-use switch-use'.split()
# Plugins that carry the manager itself; they follow the use-family upgrade target.
MANAGER_PLUGINS = ['use-family','use-manager']
ALIASES = {'thermo-use':['thermo-use','thermo'], 'bitwarden-use':['bitwarden-use','bwu'], 'lark-use':['lark-use','lark-cli-ext']}
# Owner repos whose name differs from the member; profile-use ships inside its skill, no CLI to install.
REPOS = {'ocs':'open-cross-session','sflow':'session-flow'}
NO_CLI = ['profile-use']
# CLI-only tools by the same author that follow the upgrade convention but are not family members:
# use upgrade upgrades them when installed and never installs them; doctor and install ignore them.
COMPANIONS = ['shikigami','lark-use']
# Former names. They still work as arguments and in <NAME>_NO_AUTO_UPGRADE, also in scheduler contexts saved before the rename.
RENAMED = {'lark-cli-ext':'lark-use'}
# Exit code when another process holds the lock: startup hooks treat it as nothing to do.
LOCK_BUSY = 75
HOME = Path.home()
SCRIPT = Path(__file__).resolve()
# Agent hosts: where each keeps skills. USE_HOSTS=auto scans the ones present; a comma list narrows it.
HOSTS = {
    'claude':{'home':'.claude','skills':'.claude/skills'},
    'codex':{'home':'.codex','skills':'.codex/skills'},
    'agents':{'home':'.agents','skills':'.agents/skills'},
    'grok':{'home':'.grok','skills':os.environ.get('GROK_SKILLS_DIR') or '.grok/skills'},
    'cursor':{'home':'.cursor','skills':'.cursor/skills'},
}
# What a member still needs from the user after its CLI is installed. scripts/catalog.py publishes
# this in the manifests. An item counts as set when any `env` variable is non-empty or any `files`
# pattern exists; doctor only looks at whether a file is there and never opens it. A pattern whose
# $VARIABLE is unset is skipped.
SETUP = {
    'android-use':[dict(key='ANDROID_USE_TOKEN',type='secret',label='External daemon token',required=False,env=['ANDROID_USE_TOKEN'])],
    'bitwarden-use':[dict(key='BITWARDEN_ACCOUNT',type='account',label='Vault account',required=True,
        files=['~/Library/Application Support/rbw*/config.json','$XDG_CONFIG_HOME/rbw*/config.json','~/.config/rbw*/config.json'],command='bitwarden-use config set email <email>')],
    'discord-use':[dict(key='DISCORD_TOKEN',type='secret',label='Discord bot token',required=True,
        env=['DISCORD_TOKEN'],files=['~/.config/discord-use/config.toml'])],
    'iphone-use':[dict(key='IPHONE_USE_UDID',type='config',label='Paired iPhone',required=True,
        env=['IPHONE_USE_UDID'],files=['~/Library/LaunchAgents/com.leeguoo.iphone-use*.plist'],command='iphone-use setup')],
    'mail-use':[dict(key='MAIL_ACCOUNT',type='account',label='Mail account',required=True,
        files=['$MAILBOX_CONFIG_DIR/auth.json','$XDG_CONFIG_HOME/mailbox/auth.json','~/.config/mailbox/auth.json'],command='mail-use account add')],
    'memory-use':[dict(key='MEMORY_USE_REPO',type='config',label='Notes repository',required=True,
        env=['MEMORY_USE_REPO','MEMORY_USE_DIR'],files=['$MEMORY_USE_CONFIG_DIR/config.json','~/.config/memory-use/config.json'],command='memory-use init')],
    'profile-use':[dict(key='PROFILE_USE_PROFILE',type='config',label='Personal profile',required=True,
        files=[d+'/*.profile.json' for d in ('$PROFILE_USE_DIR','$PERSONAL_AUTOFILL_DIR',
            '~/Library/Mobile Documents/com~apple~CloudDocs/Agent Profiles/profile-use','~/Library/Mobile Documents/com~apple~CloudDocs/Agent Profiles/personal-autofill',
            '~/.config/profile-use','~/.config/personal-autofill')])],
    'wechat-use':[dict(key='WECHAT_MANAGED_COPY',type='config',label='Activation and the managed WeChat copy',required=True,
        files=['~/.wx-rs/managed-wechat.json'],command='wechat-use setup')],
}
try:
    _metadata=json.loads((SCRIPT.parent/'installed.json').read_text(encoding='utf-8-sig'))
    _paths=_metadata.get('paths',{}) if _metadata.get('installPath')==str(SCRIPT.parent) else {}
except (OSError,ValueError): _paths={}
def setting(key,default):
    value=os.environ.get(key,_paths.get(key,default))
    return Path(value).expanduser().resolve()
STATE = setting('USE_MANAGER_STATE',HOME/'.local/state/use-family')
BASE = setting('USE_FAMILY_DIR',HOME/'.agents/use-family')
CONFIG = STATE/'config.json'
INSTALL = setting('USE_MANAGER_HOME',HOME/'.local/share/use-family')
BIN = setting('USE_MANAGER_BIN',HOME/'.local/bin')


def choose_language(explicit=None):
    value=explicit or os.environ.get('USE_LANG') or 'auto'
    if value=='auto':
        locale=next((os.environ[k] for k in ('LC_ALL','LC_MESSAGES','LANG') if os.environ.get(k)), '')
        if locale.split('.')[0] in ('C','POSIX'):return 'en'
        value=os.environ.get('LANGUAGE') or locale or 'en'
    return 'zh' if value.lower().startswith('zh') else 'en'


UI_LANG=choose_language()
TEXT={
    'description':('Upgrade use itself or update installed family tools and plugins.','升级 use 自身，或更新已安装的家族工具和插件。'),
    'scan':('Reading installed tools…','读取已安装的工具…'),
    'copies':('Checking skill copies…','核对技能副本…'),
    'check_tool':('Checking {name}…','检查 {name}…'),
    'upgrade_tool':('Checking and upgrading {name}…','检查并升级 {name}…'),
    'skill_progress':('Updating skill: {name}…','更新技能：{name}…'),
    'codex_progress':('Updating Codex plugins: {name}…','更新 Codex 插件：{name}…'),
    'claude_progress':('Updating Claude plugin: {name}…','更新 Claude 插件：{name}…'),
    'verify':('Verifying results and retained skill copies…','核对升级结果和保留的技能副本…'),
    'not_due':('The next automatic upgrade is not due yet.','尚未到下次自动升级时间。'),
    'disabled':('Automatic upgrades are disabled or suppressed by the environment.','自动升级未启用或已被环境设置暂停。'),
    'checked':('Checked {count} tools','已检查 {count} 个工具'),
    'updated':('{count} updated','{count} 个已更新'),
    'available':('{count} updates available','{count} 个可更新'),
    'failed_count':('{count} failed','{count} 个失败'),
    'attention':('{count} need attention','{count} 个需处理'),
    'deferred':('{count} deferred','{count} 个暂缓'),
    'no_updates':('No updates needed','暂无更新'),
    'preserved':('Left {copies} skill copies of {tools} tools untouched; they differ from every known release','{tools} 个工具的 {copies} 份技能副本与已知发布版都不同，未覆盖'),
    'details':('Details:\n  {command}\nLog: {path}','详情：\n  {command}\n日志：{path}'),
    'reason_owner_failed':('upgrade command failed','升级命令失败'),
    'reason_cli_broken':('does not start','无法启动'),
    'reason_diverged':('local commits diverged from upstream; checkout kept','本地提交与上游历史已分叉，无法安全快进；已保留本地内容'),
    'reason_dirty':('checkout has local changes or is unreadable; not pulled','仓库有未提交改动或无法读取；未拉取'),
    'exit_code':(' (exit {code})','（退出码 {code}）'),
    'new_session':('Plugin updates take effect in a new session.','插件更新在新会话中生效。'),
    'full_details':('Full details:','完整明细：'),
    'no_report':('No upgrade report yet; run use upgrade first','尚无升级报告，请先运行 use upgrade'),
    'fallback_reason':('Further inspection is required','需要进一步检查'),
    'failed_reason':('Command failed; see the private log','命令失败，详见私有日志'),
    'rate_group':('GitHub version checks are rate limited; {count} CLI upgrades deferred:','GitHub 版本检查被限流，暂缓 {count} 个 CLI 升级：'),
    'rate_tip':('Installed versions were preserved. Retry after GitHub resets the limit.','已保留安装版本，等待 GitHub 限额恢复后再试。'),
    'blocked_group':('Remote version checks unavailable for {count} CLIs:','{count} 个 CLI 的远端版本检查不可用：'),
    'cli':('CLI','CLI'),'app':('App','App'),'manager':('manager','管理器'),
    'plugin':('Claude plugin','Claude 插件'),'codex-plugin':('Codex plugin','Codex 插件'),
    'skill':('skill','技能'),'skill_copy':('skill copy','技能副本'),'marketplace':('marketplace','插件市场'),
    'status_updated':('updated','已更新'),'status_available':('update available','可更新'),
    'status_current':('up to date','已是最新'),'status_completed':('completed','已完成'),
    'status_failed':('failed','失败'),'status_manual':('retained; review required','已保留，需检查'),
    'status_unverified':('not verified','未确认'),'status_pending':('pending','等待完成'),
    'status_owner-managed':('installer managed','由安装器维护'),'status_installed':('installed','已安装'),
    'help':('show this help message and exit','显示帮助并退出'),
    'help_version':('show the manager version and exit','显示管理器版本并退出'),
    'help_lang':('output language (default: USE_LANG or terminal locale)','输出语言（默认跟随 USE_LANG 或终端语言）'),
    'help_install':('install the manager; with names, install those missing family CLIs via their owner installers','安装管理器；带名称时用官方安装脚本补装这些缺失的家族 CLI'),
    'help_install_names':('family members whose CLI to install, e.g. image-use','要补装 CLI 的家族成员，例如 image-use'),
    'help_local':('install from this trusted checkout or plugin','从这个可信工作区或插件安装'),
    'help_auto_flag':('enable daily automatic upgrades after installation','安装后开启每日自动升级'),
    'help_upgrade':('upgrade installed family CLIs, skills and plugins','升级已安装的家族 CLI、技能和插件'),
    'help_update':('update the use manager itself only','仅更新 use 管理器自身'),
    'renamed_names':('use update NAME is now use upgrade NAME; running that','use update 工具名 已改为 use upgrade 工具名，这次照旧执行'),
    'hint_upgrade':('Upgrade installed tools: use upgrade','升级已装的工具：use upgrade'),
    'help_names':('optional family members; default: all installed members','可选的成员名称，默认处理所有已安装成员'),
    'help_check':('check versions without running upgrades','仅检查版本，不执行升级'),
    'help_json':('write stable machine-readable JSON','输出字段稳定的机器可读 JSON'),
    'help_replace_copies':('also replace skill copies that were changed; the old ones are kept as a backup','改过的技能副本也换成原版，旧的留一份备份'),
    'help_verbose':('show every channel result and preserved path','显示各渠道结果和保留目录'),
    'help_report':('read the last result without running another upgrade','查看上次结果，不重新执行升级'),
    'help_manager_report':('read the last manager self-upgrade result','查看上次管理器自身升级的结果'),
    'help_status':('show installed versions and recorded state as JSON','以 JSON 显示已安装版本和记录状态'),
    'help_auto':('enable, disable or inspect daily background upgrades','开启、关闭或查看每日后台升级'),
    'help_hours':('minimum hours between automatic attempts (default: 24)','自动升级的最短间隔小时数（默认 24）'),
    'help_agents':('also add the plugin to Claude Code and Codex on this computer, so that they know the tool','顺便把插件加进这台电脑上的 Claude Code 和 Codex，让它们会用'),
    'help_members':("the members' own daily update checks instead of the schedule",'管各工具自己每天的更新检查，不动后台任务'),
    'help_uninstall':('remove one family tool: command, skill, plugins and background service; your data stays','卸载一个家族工具：命令、技能、插件和后台服务，你的数据留下'),
    'help_uninstall_name':('family member to remove, e.g. mail-use','要卸载的成员，例如 mail-use'),
    'help_dry_run':('only list what would go and what stays','只列出会移除什么、留下什么'),
    'help_yes':('remove without asking','不再询问，直接移除'),
    'help_catalog':('list the family tools and what each one can do','列出家族工具和各自能做什么'),
    'help_refresh':('fetch the list again instead of using the recent copy','重新获取名单，不用最近的副本'),
    'help_ready':('also check whether each tool can be used now and which step is missing','再查一遍各工具现在能不能用、还差哪一步'),
    'uninstall_plan':('Would remove','会移除'),
    'uninstall_done':('Removed','已移除'),
    'uninstall_keep':('Stays on this computer','留在这台电脑上'),
    'uninstall_manual':('Left for you','要你自己处理'),
    'uninstall_none':('{name} is not installed','{name} 没有安装'),
    'uninstall_ask':('Remove these? [y/N] ','移除这些？[y/N] '),
    'help_action':('enable, disable or status','enable 开启，disable 关闭，status 查看'),
    'error':('Error: {message}','错误：{message}'),
}


def tr(key,**values):
    text=TEXT[key][UI_LANG=='zh'].format(**values)
    if UI_LANG=='en':
        if values.get('count')==1:
            for plural,singular in (('tools','tool'),('updates available','update available'),('need attention','needs attention'),('CLI upgrades','CLI upgrade'),('CLIs','CLI')):text=text.replace(plural,singular)
        if values.get('copies')==1:text=text.replace('skill copies','skill copy')
        if values.get('tools')==1:text=text.replace('tools untouched','tool untouched')
    return text


class Parser(argparse.ArgumentParser):
    def __init__(self,*args,**kwargs):
        kwargs['add_help']=False
        super().__init__(*args,**kwargs)
        self.add_argument('-h','--help',action='help',help=tr('help'))
        if UI_LANG=='zh':self._positionals.title='命令和参数';self._optionals.title='选项'
    def format_usage(self):return super().format_usage().replace('usage:', '用法:' if UI_LANG=='zh' else 'usage:')
    def format_help(self):return super().format_help().replace('usage:', '用法:' if UI_LANG=='zh' else 'usage:')
    def error(self,message):
        self.print_usage(sys.stderr)
        self.exit(2,tr('error',message=human_error(message))+'\n')


def human_error(message):
    if UI_LANG=='en':return message
    translations={
        'No upgrade report yet; run use upgrade first':tr('no_report'),
        'No manager update report yet; run use update first':'尚无管理器更新报告，请先运行 use update',
        'Run the installed use command to update the manager; source checkouts are preserved':'请通过已安装的 use 命令更新管理器；源码工作区保持不变',
        'Installed use version could not be verified':'无法确认 use 的实际安装版本',
        'No stable use manager release found':'未找到稳定版管理器发布包',
        'Use archive checksum mismatch; nothing installed':'发布包校验失败，未安装任何内容',
        'Use archive version/owner mismatch':'发布包版本或来源不符',
        'Cannot read installed Claude plugins; no plugin changes attempted':'无法读取 Claude 已安装插件，未修改插件',
        'Unsupported Codex plugin inventory schema':'无法识别 Codex 插件清单格式',
        'Invalid scheduler context':'后台任务上下文无效',
        'Invalid scheduler environment':'后台任务环境无效',
        'Cannot read the use release metadata':'无法读取管理器发布信息',
        'Use release is missing its archive/checksum':'发布包缺少文件或校验值',
        'Invalid use archive member':'发布包内容格式无效',
        'Another unmanaged use command is already on PATH; left it untouched':'PATH 中已有其他来源的 use 命令，未覆盖',
        'Refusing to replace an unmanaged use executable: ':'已保留非本管理器维护的程序：',
        'Codex plugin inventory unavailable; native refresh not attempted':'无法读取 Codex 插件清单，未执行刷新',
        'Another use upgrade is running; no second upgrade started':'已有升级任务正在运行，未重复启动',
        'Another use install is running; no second install started':'已有安装任务正在运行，未重复启动',
        'Installing family CLIs needs a POSIX shell; on Windows run the member\'s install.ps1':'补装家族 CLI 需要 POSIX shell；Windows 请运行该成员的 install.ps1',
        'Add --dry-run to see what would go, or --yes to remove it':'加 --dry-run 先看会移除什么，或加 --yes 直接移除',
        'The list of tools could not be fetched; check the network and try again':'取不到工具名单，请检查网络后再试',
        'Uninstalling family members needs macOS or Linux for now':'目前只能在 macOS 或 Linux 上卸载家族工具',
        'Thermo appcast has no release version':'Thermo 更新源未提供版本',
        'Unknown family member: ':'未知的家族成员：',
        'Install use before enabling a persistent schedule':'请先安装 use，再开启后台任务',
        'Scheduler context requires absolute manager paths':'后台任务的管理器路径必须是绝对路径',
        'Thermo App needs its owner update path; CLI is unavailable':'Thermo App 需要官方更新入口，但未找到 CLI',
        'Registered scheduler belongs to another installation; disable it there before changing paths':'已有后台任务属于另一套安装，请先在那套安装中关闭',
        'Cannot enable launch agent: ':'无法启用 launchd 任务：',
        'Automatic scheduling is unsupported on ':'此系统不支持自动调度：',
        'Scheduler context is only for automatic runs':'后台任务上下文仅供自动升级使用',
        'Cannot reload user systemd: ':'无法重新加载用户 systemd：',
        'Installed use, but automatic scheduling failed: ':'use 已安装，但后台任务注册失败：',
        'Scheduler operation failed; configuration is not enabled: ':'后台任务操作失败，未开启配置：',
        '--automatic cannot be combined with --check':'--automatic 不能与 --check 一起使用',
        '--hours must be at least 1':'--hours 必须至少为 1',
        'unrecognized arguments: ':'无法识别的参数：',
        'the following arguments are required: ':'缺少必需参数：',
    }
    for source,target in translations.items():
        if message.startswith(source):return target+message[len(source):]
    return message


def fetch(url):
    request=urllib.request.Request(url,headers={'User-Agent':'use-family/'+VERSION})
    with urllib.request.urlopen(request,timeout=30) as response: return response.read()


def linked_release():
    # The API answers 60 times an hour for everybody behind one address. The web page of the latest release has no such
    # limit, and the address it leads to ends in the tag.
    page='https://github.com/leeguooooo/plugins/releases/'
    request=urllib.request.Request(page+'latest',headers={'User-Agent':'use-family/'+VERSION})
    with urllib.request.urlopen(request,timeout=30) as response: tag=response.geturl().rsplit('/',1)[-1]
    names=(tag+'.tar.gz',tag+'.tar.gz.sha256')
    return dict(tag_name=tag,assets=[dict(name=n,browser_download_url=page+'download/'+tag+'/'+n) for n in names])


def release():
    url='https://api.github.com/repos/leeguooooo/plugins/releases/latest'
    # gh helps with the rate limit. One that is not signed in answers nothing, and this is public.
    code,text=run(['gh','api','repos/leeguooooo/plugins/releases/latest'],timeout=30) if shutil.which('gh') else (1,'')
    if code:
        try: text=fetch(url)
        except OSError:
            try: text=json.dumps(linked_release())
            except OSError: raise RuntimeError('Cannot read the use release metadata')
    data=json.loads(text)
    match=re.fullmatch(r'use-v(\d+\.\d+\.\d+)',data.get('tag_name',''))
    if not match or data.get('draft') or data.get('prerelease'): raise RuntimeError('No stable use manager release found')
    return match.group(1),data


def release_script(data):
    tag=data['tag_name']; name=tag+'.tar.gz'
    assets={a['name']:a['browser_download_url'] for a in data.get('assets',[])}
    for n in (name,name+'.sha256'):
        if n not in assets or not assets[n].startswith('https://github.com/leeguooooo/plugins/releases/download/'+tag+'/'):
            raise RuntimeError('Use release is missing its archive/checksum')
    archive=fetch(assets[name]); checksum=fetch(assets[name+'.sha256']).decode().split()
    if len(checksum)!=2 or checksum[1]!=name or hashlib.sha256(archive).hexdigest()!=checksum[0]: raise RuntimeError('Use archive checksum mismatch; nothing installed')
    with tarfile.open(fileobj=io.BytesIO(archive),mode='r:gz') as tar:
        member=tar.getmember('use.py')
        if not member.isfile() or member.size>2_000_000: raise RuntimeError('Invalid use archive member')
        return tar.extractfile(member).read()


def _install_bytes(content,expected):
    text=content.decode('utf-8')
    if MARKER not in text or not re.search(r"^VERSION = ['\"]"+re.escape(expected)+r"['\"]\r?$",text,re.M): raise RuntimeError('Use archive version/owner mismatch')
    compile(text,'use.py','exec')
    target=INSTALL/'use.py'
    launcher=BIN/('use.cmd' if os.name=='nt' else 'use')
    existing=shutil.which('use')
    if existing and Path(existing).resolve()!=launcher.resolve():
        with open(existing,'rb') as f: owned=MARKER.encode() in f.read(512)
        if not owned: raise RuntimeError('Another unmanaged use command is already on PATH; left it untouched')
    for f in (target,launcher):
        if f.exists() and MARKER not in f.read_text(encoding='utf-8',errors='replace'): raise RuntimeError('Refusing to replace an unmanaged use executable: '+str(f))
    if target.exists():
        old=re.search(r"^VERSION = ['\"](\d+\.\d+\.\d+)['\"]$",target.read_text(encoding='utf-8-sig'),re.M)
        if old and tuple(map(int,old.group(1).split('.')))>tuple(map(int,expected.split('.'))):
            content=target.read_bytes(); expected=old.group(1)
    INSTALL.mkdir(parents=True,exist_ok=True); BIN.mkdir(parents=True,exist_ok=True)
    temp=target.with_suffix('.partial'); temp.write_bytes(content); os.replace(temp,target)
    if os.name=='nt':
        # cmd.exe requires CRLF. Never run the scheduler through cmd; it uses Python directly.
        wrapper='@echo off\r\nREM '+MARKER+'\r\n"'+sys.executable.replace('%','%%')+'" "'+str(target).replace('%','%%')+'" %*\r\n'
    else: wrapper='#!/usr/bin/env python3\n'+MARKER+'\nimport runpy\nrunpy.run_path('+repr(str(target))+',run_name="__main__")\n'
    temp=launcher.with_name(launcher.name+'.partial'); temp.write_bytes(wrapper.encode())
    if os.name!='nt': temp.chmod(0o755)
    os.replace(temp,launcher)
    save(INSTALL/'installed.json',dict(version=expected,sha256=hashlib.sha256(content).hexdigest(),installPath=str(INSTALL),paths=dict(USE_MANAGER_STATE=str(STATE),USE_MANAGER_HOME=str(INSTALL),USE_MANAGER_BIN=str(BIN),USE_FAMILY_DIR=str(BASE))))
    return str(launcher)


def self_upgrade(report,check):
    if SCRIPT != INSTALL/'use.py':
        raise RuntimeError('Run the installed use command to update the manager; source checkouts are preserved')
    try:
        latest,data=release()
        if check: status='available' if tuple(map(int,latest.split('.')))>tuple(map(int,VERSION.split('.'))) else 'current'
        elif tuple(map(int,latest.split('.')))>tuple(map(int,VERSION.split('.'))):
            launcher=install_bytes(release_script(data),latest)
            after=cli_version(launcher)
            if after!=latest: raise RuntimeError('Installed use version could not be verified')
            status='updated'
        else: status='current'
        report['items'].append(dict(name='use',channel='manager',status=status,before=VERSION,target=latest,after=latest if status=='updated' else VERSION))
    except Exception as e:
        report['items'].append(dict(name='use',channel='manager',status='failed',reason=str(e)))


def install_bytes(content,expected):
    with lock('install'): return _install_bytes(content,expected)


def read(path, default=None):
    try: return json.loads(Path(path).read_text(encoding='utf-8-sig'))
    except (OSError, ValueError): return {} if default is None else default


def save(path, data):
    path = Path(path); path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name+'.partial')
    with open(temp,'w',encoding='utf-8',newline='\n') as out:
        if os.name != 'nt': os.chmod(temp,0o600)
        json.dump(data,out,ensure_ascii=False,indent=2); out.write('\n')
    os.replace(temp,path)


def version(text):
    m = re.search(r'(?<!\d)(\d+\.\d+\.\d+)(?!\d)',str(text))
    return m.group(1) if m else None


UPGRADE_AUTH={}


def github_token():return os.environ.get('GH_TOKEN') or os.environ.get('GITHUB_TOKEN') or UPGRADE_AUTH.get('GH_TOKEN')


def redact(text):
    secrets=set(UPGRADE_AUTH.values())|{os.environ.get(k,'') for k in ('GH_TOKEN','GITHUB_TOKEN')}
    for secret in sorted((s for s in secrets if s),key=len,reverse=True):text=text.replace(secret,'[redacted]')
    return text


@contextlib.contextmanager
def github_auth():
    previous=dict(UPGRADE_AUTH)
    try:
        token=github_token()
        if not token and shutil.which('gh'):
            code,text=run([shutil.which('gh'),'auth','token','--hostname','github.com'],timeout=5)
            candidate=text.strip()
            if code==0 and re.fullmatch(r'[A-Za-z0-9_]{20,256}',candidate):token=candidate
        if token:UPGRADE_AUTH.update(GH_TOKEN=token,GITHUB_TOKEN=token)
        yield
    finally:
        PROBES.clear()
        UPGRADE_AUTH.clear();UPGRADE_AUTH.update(previous)


def env():
    e = dict(os.environ, USE_NO_UPDATE_CHECK='1', USE_MANAGER_RUNNING='1', GIT_TERMINAL_PROMPT='0')
    for key,value in UPGRADE_AUTH.items():e.setdefault(key,value)
    for n in NAMES+COMPANIONS+list(RENAMED): e[n.upper().replace('-','_')+'_NO_UPDATE_CHECK']='1'
    return e


class WindowsJob:
    # Start suspended, assign a private job, then resume. Existing services are never members.
    def __init__(self,process):
        import ctypes as c
        from ctypes import wintypes as w
        class Basic(c.Structure):
            _fields_=[('processTime',c.c_longlong),('jobTime',c.c_longlong),('flags',w.DWORD),('minWorking',c.c_size_t),('maxWorking',c.c_size_t),('active',w.DWORD),('affinity',c.c_size_t),('priority',w.DWORD),('scheduling',w.DWORD)]
        class IO(c.Structure): _fields_=[(x,c.c_ulonglong) for x in ('readOps','writeOps','otherOps','readBytes','writeBytes','otherBytes')]
        class Extended(c.Structure): _fields_=[('basic',Basic),('io',IO),('processMemory',c.c_size_t),('jobMemory',c.c_size_t),('peakProcess',c.c_size_t),('peakJob',c.c_size_t)]
        self.c=c; self.info=Extended(); self.kernel=c.WinDLL('kernel32',use_last_error=True)
        k=self.kernel
        k.CreateJobObjectW.argtypes=[c.c_void_p,w.LPCWSTR]; k.CreateJobObjectW.restype=w.HANDLE
        k.SetInformationJobObject.argtypes=[w.HANDLE,c.c_int,c.c_void_p,w.DWORD]; k.SetInformationJobObject.restype=w.BOOL
        k.AssignProcessToJobObject.argtypes=[w.HANDLE,w.HANDLE]; k.AssignProcessToJobObject.restype=w.BOOL
        k.TerminateJobObject.argtypes=[w.HANDLE,w.UINT]; k.TerminateJobObject.restype=w.BOOL
        k.CloseHandle.argtypes=[w.HANDLE]; k.CloseHandle.restype=w.BOOL
        self.handle=k.CreateJobObjectW(None,None)
        if not self.handle: raise c.WinError(c.get_last_error())
        try:
            self.info.basic.flags=0x2000  # KILL_ON_JOB_CLOSE on failure/crash
            if not k.SetInformationJobObject(self.handle,9,c.byref(self.info),c.sizeof(self.info)): raise c.WinError(c.get_last_error())
            if not k.AssignProcessToJobObject(self.handle,int(process._handle)): raise c.WinError(c.get_last_error())
            resume=c.WinDLL('ntdll').NtResumeProcess
            resume.argtypes=[w.HANDLE];resume.restype=w.LONG
            if resume(int(process._handle))!=0: raise OSError('Cannot resume private upgrade job')
        except Exception:
            k.CloseHandle(self.handle);self.handle=None;raise
    def terminate(self): self.kernel.TerminateJobObject(self.handle,124)
    def close(self,success=False):
        if self.handle:
            if success:
                self.info.basic.flags=0  # completed installers may own intentionally detached services
                if not self.kernel.SetInformationJobObject(self.handle,9,self.c.byref(self.info),self.c.sizeof(self.info)): raise self.c.WinError(self.c.get_last_error())
            self.kernel.CloseHandle(self.handle);self.handle=None


def signal_group(group,signum):
    try: os.killpg(group,signum)
    except ProcessLookupError: pass
    except PermissionError:
        # macOS can return EPERM for an already exited group. Inspect only our
        # private group; never infer ownership from a daemon's name or command.
        rows=subprocess.check_output(['ps','-axo','pid=,pgid=,stat='],text=True).splitlines()
        for row in rows:
            fields=row.split()
            if len(fields)<3 or int(fields[1])!=group or fields[2].startswith('Z'): continue
            pid=int(fields[0])
            try:
                if os.getpgid(pid)==group: os.kill(pid,signum)
            except ProcessLookupError: pass


def run(argv,cwd=None,timeout=240):
    process=None;job=None
    try:
        options=dict(cwd=cwd,env=env(),stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,encoding='utf-8',errors='replace')
        if os.name=='nt': options['creationflags']=0x4  # CREATE_SUSPENDED: no child can escape assignment
        else: options['start_new_session']=True
        process=subprocess.Popen([str(a) for a in argv],**options)
        if os.name=='nt': job=WindowsJob(process)
        try:
            output,_=process.communicate(timeout=timeout)
            if job: job.close(success=True)
            return process.returncode,redact(output)
        except KeyboardInterrupt:
            # The child runs in its own session, so Ctrl-C does not reach it; stop it before leaving.
            if job: job.terminate()
            else:
                import signal
                signal_group(process.pid,signal.SIGTERM)
            raise
        except subprocess.TimeoutExpired:
            if job: job.terminate()
            else:
                import signal
                # The unreaped child owns this new process group; no shared pre-existing PID is used.
                signal_group(process.pid,signal.SIGTERM)
                time.sleep(.15)
                signal_group(process.pid,signal.SIGKILL)
            try: process.communicate(timeout=5)
            except subprocess.TimeoutExpired: process.kill();process.wait()
            return 124,'Timed out; private command process tree terminated; inspect the tool before retrying.'
    except OSError as e:
        if process and process.poll() is None: process.kill();process.wait()
        return 127,type(e).__name__
    finally:
        if job: job.close()
        if process and process.stdout: process.stdout.close()


def shadowed_clis(name,active):
    # Never execute a shadowed program, including unknown copies on PATH.
    if not Path(active).is_absolute(): return []
    found=[];seen={os.path.normcase(os.path.realpath(active))}
    for alias in ALIASES.get(name,[name]):
        for directory in os.get_exec_path():
            if not os.path.isabs(directory): continue
            other=shutil.which(os.path.join(directory,alias))
            if not other: continue
            real=os.path.normcase(os.path.realpath(other))
            if real in seen: continue
            seen.add(real);found.append(other)
    return found


def auto_upgrade_off(name):
    return any(os.environ.get(n.upper().replace('-','_')+'_NO_AUTO_UPGRADE') for n in [name]+[old for old,new in RENAMED.items() if new==name])


def installed_cli(name):
    return next((p for n in ALIASES.get(name,[name]) if (p:=shutil.which(n))),None)


def cli_version(exe):
    code,text=run([exe,'--version'],timeout=12)
    return version(text) if code==0 else None


def active_hosts():
    host=os.environ.get('AGENT_HOST','').strip().lower()
    wanted=os.environ.get('USE_HOSTS') or (host if host in HOSTS else 'auto')
    names=list(HOSTS) if wanted=='auto' else [n.strip() for n in wanted.split(',') if n.strip()]
    unknown=[n for n in names if n not in HOSTS]
    if unknown: raise RuntimeError('Unknown host in USE_HOSTS: '+', '.join(unknown))
    return [n for n in names if wanted!='auto' or (HOME/HOSTS[n]['home']).is_dir()]


def skill_paths(name):
    return [BASE/name]+[HOME/HOSTS[h]['skills']/name for h in HOSTS]


def picked_members():
    # Which uses this machine has is the user's choice: a member counts once its CLI, plugin
    # or skill is installed. The others are only listed as available, never reported missing.
    try: plugins=set(plugin_versions())
    except RuntimeError: plugins=set()
    return [n for n in NAMES if installed_cli(n) or n in plugins or (BASE/n/'.git').is_dir() or any((HOME/HOSTS[h]['skills']/n/'SKILL.md').is_file() for h in HOSTS)]


def setup_done(item):
    if any(os.environ.get(k) for k in item.get('env',[])): return True
    for pattern in item.get('files',[]):
        head,_,rest=pattern.partition('/')
        base=str(HOME) if head=='~' else os.environ.get(head[1:])
        if not base: continue
        try:
            if next(Path(base).expanduser().glob(rest),None): return True
        except (OSError,ValueError,NotImplementedError): return True  # unreadable is not the same as missing
    return False


def setup_required(names):
    return [dict(name=n,**{k:i[k] for k in ('key','type','label','command') if k in i})
            for n in names for i in SETUP.get(n,[]) if i['required'] and not setup_done(i)]


def doctor(names=None):
    picked=names is None
    names=picked_members() if picked else names
    unknown=set(names)-set(NAMES)
    if unknown: raise RuntimeError('Unknown family member: '+', '.join(sorted(unknown)))
    hosts=active_hosts()
    missing=[n for n in names if n not in NO_CLI and not installed_cli(n)]
    outdated=[i['name'] for i in read(STATE/'last-report.json').get('items',[]) if i.get('status')=='available' and i.get('name') in names]
    linked={h:[n for n in names if (HOME/HOSTS[h]['skills']/n/'SKILL.md').is_file()] for h in hosts}
    result=dict(ok=not missing,hosts=hosts,missing=missing,outdated=outdated,
        setup_required=setup_required([n for n in names if n not in missing]),skills=linked)
    if picked: result['available']=[n for n in NAMES if n not in names]
    return result


def bootstrap():
    source=HOME/HOSTS['agents']['skills']; linked=[]
    for host in active_hosts():
        if host in ('agents','claude','codex'): continue  # native plugin hosts own their installations
        target=HOME/HOSTS[host]['skills']
        for name in NAMES+['use-family']:
            dest=target/name
            if not (source/name/'SKILL.md').is_file() or dest.exists() or dest.is_symlink(): continue
            target.mkdir(parents=True,exist_ok=True); dest.symlink_to(source/name); linked.append(str(dest))
    return dict(ok=True,linked=linked,doctor=doctor())


def plugin_registry():
    return HOME/HOSTS['claude']['home']/'plugins/installed_plugins.json'


def auto_update_off():
    # USE_NO_AUTOUPDATE is the host-facing switch; USE_NO_AUTO_UPGRADE is the older spelling.
    return bool(os.environ.get('USE_NO_AUTOUPDATE') or os.environ.get('USE_NO_AUTO_UPGRADE'))


def plugin_versions():
    # Newest installed version per family plugin, so shell hooks need not parse the host's registry.
    best={}
    for e in plugin_entries():
        name,_,market=e['key'].partition('@')
        v=str(e.get('version',''))
        if market=='leeguooooo-plugins' and re.fullmatch(r'\d+\.\d+\.\d+',v):
            if name not in best or tuple(map(int,v.split('.')))>tuple(map(int,best[name].split('.'))): best[name]=v
    return best


def plugin_entries():
    p=plugin_registry()
    if not p.exists(): return []
    try: data=json.loads(p.read_text(encoding='utf-8-sig'))
    except (OSError,ValueError): raise RuntimeError('Cannot read installed Claude plugins; no plugin changes attempted')
    if not isinstance(data,dict) or not isinstance(data.get('plugins',data),dict):
        raise RuntimeError('Cannot read installed Claude plugins; no plugin changes attempted')
    result=[]
    for key,rows in data.get('plugins',data).items():
        if key.split('@')[0] not in NAMES+MANAGER_PLUGINS: continue
        for row in rows if isinstance(rows,list) else [rows]:
            if isinstance(row,dict): result.append(dict(key=key,**{k:row.get(k) for k in ('scope','version','projectPath') if row.get(k) is not None}))
    return result


class CodexInventoryError(RuntimeError):
    def __init__(self,reason,diagnostic):
        super().__init__(reason)
        self.diagnostic=diagnostic


def probe_diagnostic(argv,code,text,kind):
    # Keep full redacted output in the private log; bound the report excerpt.
    command=[redact(str(a)) for a in argv]
    text=redact(text)
    write_log(f'\n{datetime.datetime.now().isoformat()} probe {kind}\n'+json.dumps(command,ensure_ascii=False)+f'\nexit {code}\n'+text)
    excerpt=' '.join(re.sub(r'\x1b\[[0-?]*[ -/]*[@-~]','',text).split())
    return dict(command=command,exitCode=code,kind=kind,output=excerpt[:500]+('…' if len(excerpt)>500 else ''))


def codex_cache():
    return Path(os.environ.get('CODEX_HOME') or HOME/HOSTS['codex']['home'])/'plugins/cache'


def codex_entries():
    exe=shutil.which('codex')
    if not exe: return []
    # Select marketplaces from local cache names only. Cache contents never
    # prove installation; list the entire market to retain the scope guard.
    cache=codex_cache()
    markets=[]
    if cache.is_dir():
        for directory in sorted(cache.iterdir()):
            if not re.fullmatch(r'[A-Za-z0-9_][A-Za-z0-9_.-]*',directory.name): continue
            if any((directory/n).is_dir() for n in NAMES+MANAGER_PLUGINS):
                markets.append(directory.name)
    return [row for market in markets or [None] for row in codex_inventory(exe,market)]


def codex_inventory(exe,market):
    argv=[exe,'plugin','list','--json']
    if market: argv+=['--marketplace',market]
    code,text=run(argv,timeout=30)
    if code:
        reason='Codex plugin inventory timed out after 30s; retry the inventory command' if code==124 else 'Codex plugin inventory command failed'
        raise CodexInventoryError(reason,probe_diagnostic(argv,code,text,'timeout' if code==124 else 'command-failed'))
    try: data=json.loads(text)
    except ValueError:
        raise CodexInventoryError('Codex plugin inventory returned invalid JSON',probe_diagnostic(argv,code,text,'invalid-json')) from None
    fields=('pluginId','name','marketplaceName','version')
    if (not isinstance(data,dict) or not isinstance(data.get('installed'),list)
        or any(not isinstance(p,dict) or any(not isinstance(p.get(k),str) or not p[k] for k in fields)
               or not isinstance(p.get('enabled'),bool) or (p.get('marketplaceSource') is not None and not isinstance(p['marketplaceSource'],dict))
               for p in data['installed'])):
        raise CodexInventoryError('Unsupported Codex plugin inventory schema',probe_diagnostic(argv,code,text,'unsupported-schema'))
    if market and any(p['marketplaceName']!=market for p in data['installed']):
        raise CodexInventoryError('Unexpected Codex marketplace',probe_diagnostic(argv,code,'','wrong-market'))
    return [{k:p.get(k) for k in (*fields,'enabled','marketplaceSource')} for p in data['installed']]


def codex_targets(market):
    code,text=run([shutil.which('codex'),'plugin','marketplace','list','--json'],timeout=30)
    if code: return {}
    try:
        root=next(Path(m['root']) for m in json.loads(text).get('marketplaces',[]) if m.get('name')==market)
        for rel in ('.claude-plugin/marketplace.json','.agents/plugins/marketplace.json'):
            file=root/rel
            if file.is_file():
                return {p['name']+'@'+market:p.get('version') for p in read(file).get('plugins',[])}
    except (KeyError,ValueError,StopIteration): pass
    return {}


CODEX_READBACK_TRIES=4


def codex_upgrade(report,names,check,inventory=None):
    try:
        if isinstance(inventory,Exception): raise inventory
        entries=codex_entries() if inventory is None else inventory
    except CodexInventoryError as e:
        report['items'].append(dict(name='codex',channel='codex-plugin',status='manual',reason=str(e),diagnostic=e.diagnostic)); return
    except (OSError,ValueError,RuntimeError):
        report['items'].append(dict(name='codex',channel='codex-plugin',status='manual',reason='native Codex plugin inventory unavailable')); return
    allowed=set(plugin_names(names))
    selected=[p for p in entries if p['name'] in allowed]
    for market in sorted({p['marketplaceName'] for p in selected}):
        progress(report,tr('codex_progress',name=market))
        group=[p for p in entries if p['marketplaceName']==market]
        chosen=[p for p in selected if p['marketplaceName']==market]
        if check:
            report['items'].extend(dict(name=p['pluginId'],channel='codex-plugin',status='installed',before=p['version'],enabled=p['enabled']) for p in chosen); continue
        if any(p['name'] not in allowed for p in group):
            # A subset cannot authorize upgrading every plugin in this marketplace.
            # Only report parity with the local catalog when every version is known.
            if market=='leeguooooo-plugins':
                targets=codex_targets(market)
                if all(targets.get(p['pluginId'])==p['version'] for p in chosen):
                    report['items'].extend(dict(name=p['pluginId'],channel='codex-plugin',status='current',
                        before=p['version'],target=p['version'],source='local-marketplace',enabled=p['enabled']) for p in chosen)
                    continue
            report['items'].append(dict(name=market,channel='codex-plugin',status='manual',reason='native marketplace refresh would include plugins outside the requested family scope')); continue
        if any((p.get('marketplaceSource') or {}).get('sourceType')!='git' for p in chosen):
            report['items'].append(dict(name=market,channel='codex-plugin',status='manual',reason='local/managed marketplace is owned by its host; no Git upgrade path')); continue
        code,text=run([shutil.which('codex'),'plugin','marketplace','upgrade',market,'--json'])
        write_log('\nCodex marketplace '+str(market)+'\n'+text)
        targets=codex_targets(market)
        # Codex can list the old version for a few seconds after an upgrade that did land; read again before failing.
        for attempt in range(CODEX_READBACK_TRIES):
            try: observed={p['pluginId']:p for p in codex_entries() if p['marketplaceName']==market}
            except (ValueError,RuntimeError): observed={}
            behind=[p for p in chosen if version(targets.get(p['pluginId'])) and version(observed.get(p['pluginId'],{}).get('version')) and tuple(map(int,version(observed[p['pluginId']]['version']).split('.')))<tuple(map(int,version(targets[p['pluginId']]).split('.')))]
            if code or not behind or attempt==CODEX_READBACK_TRIES-1: break
            if attempt==0:
                # The marketplace upgrade only refreshes the catalog snapshot; codex plugin add installs
                # the snapshot's version over the old one and keeps the plugin enabled.
                for p in behind:
                    add_code,add_text=run([shutil.which('codex'),'plugin','add',p['pluginId'],'--json'])
                    write_log('\nCodex plugin add '+p['pluginId']+'\n'+add_text)
                continue
            time.sleep(3)
        installed_set={p['pluginId'] for p in group}
        for p in chosen:
            after=observed.get(p['pluginId'],{})
            ok=code==0 and set(observed)==installed_set and after.get('enabled')==p['enabled'] and bool(after.get('version'))
            if version(after.get('version')) and version(p.get('version')) and tuple(map(int,version(after['version']).split('.')))<tuple(map(int,version(p['version']).split('.'))): ok=False
            target=version(targets.get(p['pluginId']))
            if target and (not version(after.get('version')) or tuple(map(int,version(after['version']).split('.')))<tuple(map(int,target.split('.')))): ok=False
            row=dict(name=p['pluginId'],channel='codex-plugin',status=(('updated' if after.get('version')!=p['version'] else 'current') if target else 'unverified') if ok else 'failed',before=p['version'],after=after.get('version'),target=target,enabledBefore=p['enabled'],enabledAfter=after.get('enabled'),exitCode=code)
            if not ok: row['reason']=failure_reason(code,text,'codex-plugin') if code else 'plugin version, installed set or enabled state could not be verified'
            report['items'].append(row)


class LockBusy(RuntimeError): pass


@contextlib.contextmanager
def lock(kind='upgrade'):
    STATE.mkdir(parents=True,exist_ok=True)
    f=open(STATE/(kind+'.lock'),'a+b')
    try:
        if os.name=='nt':
            import msvcrt
            if f.tell()==0: f.write(b'0'); f.flush()
            f.seek(0); msvcrt.locking(f.fileno(),msvcrt.LK_NBLCK,1)
        else:
            import fcntl
            fcntl.flock(f.fileno(),fcntl.LOCK_EX|fcntl.LOCK_NB)
    except OSError:
        f.close(); raise LockBusy(f'Another use {kind} is running; no second {kind} started')
    try: yield
    finally: f.close()  # OS releases the lock even after a crash; never kill by PID or unlink a live lock.


# Only standalone binaries. App bundles and device companions need their own installers.
PINNABLE = {'message-use','paste-use','switch-use','ocs','sflow','chrome-use','android-use','mail-use','chatgpt-use','discord-use'}


def member_asset(name):
    system=platform.system().lower()
    arch={'x86_64':'x64','amd64':'x64','arm64':'arm64','aarch64':'arm64'}.get(platform.machine().lower())
    if not arch or system not in ('darwin','linux'):
        raise ValueError('Unsupported platform for pinned CLI')
    if name in ('message-use','paste-use') and system!='darwin':
        raise ValueError('This release pin requires macOS')
    if name in ('chatgpt-use','discord-use','switch-use'):
        target=('aarch64' if arch=='arm64' else 'x86_64')+('-apple-darwin' if system=='darwin' else '-unknown-linux-gnu')
    elif name=='android-use':
        if system=='linux' and arch=='arm64': raise ValueError('No Linux ARM64 Android CLI')
        target=system+'-'+('x86_64' if arch=='x64' else arch)
    elif name=='mail-use' and system=='linux': target='linux-'+arch+'-gnu'
    elif name=='chrome-use' and system=='linux' and platform.libc_ver()[0]=='musl': target='linux-musl-'+arch
    else: target=system+'-'+arch
    return name+'-'+target+'.tar.gz'


def pin_file(name):
    if name not in PINNABLE: raise ValueError('Unsupported version pin: '+name)
    return STATE/'pins'/(name+'.json')


def digest(path):
    sha=hashlib.sha256()
    with path.open('rb') as src:
        for chunk in iter(lambda:src.read(1024*1024),b''): sha.update(chunk)
    return sha.hexdigest()


def pinned_member(name,wanted,rollback=False):
    path=installed_cli(name)
    dest=BIN/name
    receipt=pin_file(name)
    old=read(receipt)
    if rollback:
        if not isinstance(old,dict) or not old.get('managed') or old.get('path')!=str(dest):
            raise ValueError('Rollback requires a managed pin')
        if path and Path(path)!=dest: raise ValueError('Another CLI shadows the managed pin')
        if dest.is_symlink() or not dest.is_file() or digest(dest)!=old.get('digest'):
            raise ValueError('Managed CLI changed; left untouched')
    elif path:
        current=cli_version(path)
        if current!=wanted: raise ValueError(f'Existing CLI ({current}) left untouched; requested {wanted}')
        if not receipt.exists(): save(receipt,dict(version=current,path=str(path),managed=False))
        elif not isinstance(old,dict) or old.get('version')!=wanted: raise ValueError('Conflicting pin; unpin first')
        return dict(name=name,status='current',version=current,path=str(path),pinned=True)
    elif receipt.exists() and (not isinstance(old,dict) or old.get('version')!=wanted):
        raise ValueError('Conflicting pin; unpin first')
    asset=member_asset(name)
    url=f'https://github.com/leeguooooo/{REPOS.get(name,name)}/releases/download/v{wanted}/{asset}'
    checksum=fetch(url+'.sha256').decode('ascii').split()
    if len(checksum)!=2 or checksum[1].lstrip('*') not in (asset,'./'+asset,'out/'+asset) or not re.fullmatch('[a-fA-F0-9]{64}',checksum[0]):
        raise ValueError('Invalid release checksum')
    archive=fetch(url)
    if hashlib.sha256(archive).hexdigest()!=checksum[0].lower():
        raise ValueError('Release checksum mismatch')
    with tarfile.open(fileobj=io.BytesIO(archive),mode='r:gz') as tar:
        entries=[m for m in tar if m.name in (name,'./'+name)]
        if len(entries)!=1 or not entries[0].isfile() or not 0<entries[0].size<=300_000_000:
            raise ValueError('Expected one standalone binary in release')
        BIN.mkdir(parents=True,exist_ok=True)
        with tempfile.TemporaryDirectory(dir=BIN) as temp:
            candidate=Path(temp)/name
            with candidate.open('xb') as out:
                shutil.copyfileobj(tar.extractfile(entries[0]),out)
            candidate.chmod(0o755)
            if cli_version(candidate)!=wanted: raise ValueError('Binary version mismatch')
            record=dict(version=wanted,path=str(dest),managed=True,digest=digest(candidate))
            backup=Path(temp)/'previous'
            if rollback:
                os.link(dest,backup,follow_symlinks=False)
                if backup.is_symlink() or digest(backup)!=old['digest'] or not dest.samefile(backup):
                    raise ValueError('CLI changed during download')
                os.replace(candidate,dest)
            else:
                os.link(candidate,dest)
            try: save(receipt,record)
            except OSError:
                if rollback: os.replace(backup,dest)
                else: dest.unlink()
                raise
    return dict(name=name,status='installed',path=str(dest),version=wanted,sha256=checksum[0],asset=url)


MARKET='leeguooooo-plugins'


def give_to_agents(name):
    # Many owner installers bring only the command. Without the skill an agent never learns that it is there,
    # so each agent program on this computer gets the member's plugin through its own plugin command.
    rows=[]
    def attempt(host,known,add_market,add_plugin):
        if (HOME/HOSTS[host]['skills']/name/'SKILL.md').is_file(): return dict(host=host,status='current')
        exe=shutil.which(host)
        if not exe: return None
        try:
            # An older host without this command would take the words for a question to its model.
            code,text=run([exe,'plugin','--help'],timeout=30)
            if code or not re.search(r'(?im)^\s*usage:\s+'+host+r'\s+plugin',text): return dict(host=host,status='unsupported',reason='this version has no plugin command')
            has,markets=known(exe)
            if has: return dict(host=host,status='current')
            steps=([] if markets else [add_market])+[add_plugin]
        except (OSError,ValueError,RuntimeError): return dict(host=host,status='failed',reason='its plugins could not be read')
        for argv in steps:
            code,text=run([exe]+argv,timeout=180)
            write_log(f'\n{datetime.datetime.now().isoformat()} plugin {host} {name}\n{text}')
            if code: return dict(host=host,status='failed',reason='the plugin could not be added; see private upgrade log')
        return dict(host=host,status='installed')
    def claude(exe):
        markets=read(HOME/HOSTS['claude']['home']/'plugins/known_marketplaces.json')
        return any(e['key'].split('@')[0]==name for e in plugin_entries()),MARKET in markets
    def codex(exe):
        if any(e['name']==name for e in codex_entries()): return True,True
        code,text=run([exe,'plugin','marketplace','list','--json'],timeout=30)
        if code: raise RuntimeError('unreadable')
        return False,any(m.get('name')==MARKET for m in json.loads(text).get('marketplaces',[]))
    spec=name+'@'+MARKET
    rows=[attempt('claude',claude,['plugin','marketplace','add','leeguooooo/plugins'],['plugin','install',spec,'--scope','user']),
          attempt('codex',codex,['plugin','marketplace','add','leeguooooo/plugins'],['plugin','add',spec])]
    return [r for r in rows if r]


def install_members(names,rollback=False):
    # Explicit opt-in: the user asked for these tools, so run each owner's own installer (the
    # same one-liner doctor.sh prints) and read back the CLI. Already installed CLIs are left alone.
    requested={}
    for spec in names:
        name,sep,wanted=spec.partition('@')
        if sep and (name not in PINNABLE or not re.fullmatch(r'v?[0-9]+[.][0-9]+[.][0-9]+',wanted)):
            raise RuntimeError('Invalid or unsupported version pin: '+spec)
        wanted=wanted.lstrip('v')
        if name in requested and requested[name]!=wanted: raise RuntimeError('Conflicting versions for '+name)
        requested[name]=wanted
    names=list(requested)
    unknown=[n for n in names if n not in NAMES]
    if unknown: raise RuntimeError('Unknown family member: '+', '.join(unknown))
    if os.name=='nt': raise RuntimeError("Installing family CLIs needs a POSIX shell; on Windows run the member's install.ps1")
    items=[]
    for name in dict.fromkeys(names):
        if rollback and not requested[name]: raise ValueError('Use rollback NAME@X.Y.Z')
        if requested[name]:
            try: items.append(pinned_member(name,requested[name],rollback))
            except (OSError,ValueError,tarfile.TarError) as e:
                items.append(dict(name=name,status='failed',reason=str(e)))
            continue
        if name in PINNABLE and pin_file(name).exists():
            items.append(dict(name=name,status='pinned',version=read(pin_file(name)).get('version')))
            continue
        # profile-use has no command: its installer brings the skill, so that is what is read back.
        where=(lambda:next((str(p) for p in skill_paths(name) if (p/'SKILL.md').is_file()),None)) if name in NO_CLI else (lambda:installed_cli(name))
        if where() or (name in NO_CLI and member_installed(name)): items.append(dict(name=name,status='current',path=where())); continue
        url=f'https://raw.githubusercontent.com/leeguooooo/{REPOS.get(name,name)}/main/install.sh'
        try:
            with tempfile.TemporaryDirectory(prefix='use-install-') as tmp:
                script=Path(tmp)/'install.sh'; script.write_bytes(fetch(url))
                code,text=run(['sh',str(script)])
        except (OSError,ValueError) as e: code,text=1,type(e).__name__
        write_log(f'\n{datetime.datetime.now().isoformat()} install {name}\n{text}')
        path=where()
        row=dict(name=name,status='installed' if code==0 and path else 'failed',path=path,installer=url,exitCode=code)
        if row['status']=='failed': row['reason']=failure_reason(code,text,'cli') if code else 'installer finished but the skill is missing' if name in NO_CLI else 'installer finished but the CLI is not on PATH'
        items.append(row)
    return dict(ok=all(i['status']!='failed' for i in items),items=items)


# ---- taking a member off this computer ----
# Every member shares the same places (commands, skills, plugins, background services); these tables
# hold only what differs. Data the user made or signed in with is never removed, only listed.
EXTRA_COMMANDS = {
    'chrome-use':['abs','agent-browser','agent-browser-stealth'], 'mail-use':['mailbox'],
    'bitwarden-use':['bwu','bitwarden-use-agent'], 'thermo-use':['thermo'],
    'iphone-use':['iphone-use-mcp'], 'memory-use':['memory-use-recall'],
    'wechat-use':['wechat','wechatd','wechat-bridge','wechat-mcp','wechat-send-mcp','wechat-wechaty-gateway',
        'wechat-native-owner','wechat-snapshot-validator','wechat-setup-service'],
}
# Program folders an owner installer creates. Nothing in them is the user's.
PROGRAM_DIRS = {
    'chrome-use':['~/.local/share/chrome-use/ChromeUse.app','/usr/local/share/chrome-use/ChromeUse.app'],
    'iphone-use':['~/Applications/iPhoneUse.app'], 'motion-use':['~/.local/share/motion-use'],
    'reminders-use':['~/Library/Application Support/reminders-use'],
    'thermo-use':['/Applications/Thermo.app','~/Applications/Thermo.app'], 'wechat-use':['~/.local/share/wechat-use/sdk'],
}
SYSTEM = Path('/')  # tests point this at a temporary folder so nothing real is touched
# What stays, by kind, so a host can say it in its own words.
USER_DATA = {
    'android-use':[('settings','~/.android-use')],
    'bitwarden-use':[('vault','~/Library/Application Support/rbw*'),('vault','$XDG_CONFIG_HOME/rbw*'),('vault','~/.config/rbw*')],
    'chatgpt-use':[('settings','~/.chatgpt-use')], 'chrome-use':[('settings','~/.chrome-use'),('settings','~/.agent-browser')],
    'discord-use':[('accounts','~/.config/discord-use')],
    'mail-use':[('accounts','$MAILBOX_CONFIG_DIR'),('accounts','$XDG_CONFIG_HOME/mailbox'),('accounts','~/.config/mailbox')],
    'memory-use':[('settings','$MEMORY_USE_CONFIG_DIR'),('settings','~/.config/memory-use'),('settings','~/.local/share/memory-use')],
    'ocs':[('settings','~/.ocs')], 'reminders-use':[('settings','~/Library/Group Containers/6ZPXG4KVVS.com.leeguooooo.reminders-use')], 'sflow':[('settings','~/.config/sflow')], 'switch-use':[('settings','~/.config/switch-use')],
    'wechat-use':[('chats','~/.wx-rs')],
}
# Labels the members register themselves. Any other job that merely calls a member is the user's own work.
SERVICE_LABELS = {
    'chrome-use':r'com\.leeguoo\.chrome-use\b.*', 'iphone-use':r'com\.leeguoo\.iphone-use\b.*', 'mail-use':r'com\.leeguoo\.mailbox\b.*',
    'memory-use':r'com\.(github|leeguooooo)\.memory-use\b.*', 'wechat-use':r'(ai\.wechat|com\.wechat-use)\..*',
}


def expand(pattern):
    head,_,rest=pattern.partition('/')
    if head.startswith('$'):
        base=os.environ.get(head[1:])
        if not base: return []
        base=Path(base).expanduser()
        return sorted(base.glob(rest)) if rest else [base] if base.exists() else []
    if head=='~': return sorted(HOME.glob(rest))
    p=SYSTEM/pattern.lstrip('/')
    return [p] if p.exists() else []


def under(path,roots):
    real=os.path.realpath(path)
    return any(real==r or real.startswith(r.rstrip(os.sep)+os.sep) for r in (os.path.realpath(x) for x in roots))


def command_dirs():
    found=[]
    for d in (BIN,HOME/'.local/bin',SYSTEM/'usr/local/bin'):
        if os.path.realpath(d) not in [os.path.realpath(f) for f in found]: found.append(d)
    return found


def unchanged_skill(name,path,sources):
    # A copied folder goes only when it is exactly what an installer wrote; anything else is the user's edit.
    if installer_marked(path): return True
    try:
        current=folder_hash(path)
        known={c['hash'] for c in sources.get(name,[])}|{read(STATE/'copied-skills.json').get(str(path.resolve()),{}).get('hash')}
        return current in known or any(copy_matches(path,c['path']) for c in sources.get(name,[]))
    except OSError: return False


def published_skill(name,path,versions=()):
    # Some installers copy the skill without leaving a mark: then ask the owner's repository whether every
    # file is still what it published, for the installed version, for the given ones or for today's.
    files=[p for p in sorted(path.rglob('*')) if p.is_file() and not any(part in HASH_IGNORED for part in p.relative_to(path).parts)]
    if not files or len(files)>60 or not (path/'SKILL.md').is_file(): return False
    exe=installed_cli(name);have=cli_version(exe) if exe else None
    for ref in list(dict.fromkeys('v'+v for v in (have,*versions) if v))+['main']:
        for folder in ('skills/'+name+'/',''):
            base=f'https://raw.githubusercontent.com/leeguooooo/{REPOS.get(name,name)}/{ref}/{folder}'
            try:
                if all(fetch(base+urllib.request.pathname2url(str(p.relative_to(path))))==p.read_bytes() for p in [path/'SKILL.md']+files): return True
            except (OSError,ValueError): continue
    return False


def checkout_work(root):
    # Reason to keep a family checkout, or None when it holds nothing the user could miss.
    code,text=run(['git','-C',root,'status','--porcelain','--ignored'],timeout=15)
    if code: return 'its Git state could not be read'
    disposable=('node_modules/','__pycache__/','.DS_Store','.venv/','.in_use')
    if [l for l in text.splitlines() if l.strip() and not (l.startswith('!!') and l[3:].strip('"').endswith(disposable))]:
        return 'it has local changes or files of its own'
    code,text=run(['git','-C',root,'log','--branches','--not','--remotes','--oneline','-1'],timeout=15)
    if code or text.strip(): return 'it has commits that were never pushed'
    code,text=run(['git','-C',root,'stash','list'],timeout=15)
    return 'it has stashed work' if code or text.strip() else None


def member_services(name,commands,roots):
    # Background jobs that start this member. Arguments can carry tokens, so only label and file are reported.
    names=set(EXTRA_COMMANDS.get(name,[])+ALIASES.get(name,[name])); found=[]
    own=re.compile(SERVICE_LABELS.get(name,r'com\.leeguooooo\.'+re.escape(name)+r'\b.*'))
    real={os.path.realpath(c) for c in commands}
    def runs_member(argv):
        for a in argv:
            if not os.path.isabs(a): continue
            if a in commands or os.path.realpath(a) in real or under(a,roots): return True
            if os.path.basename(a) in names and Path(a).parent in command_dirs(): return True
        return False
    if platform.system()=='Darwin':
        for p in sorted((HOME/'Library/LaunchAgents').glob('*.plist')):
            try: data=plistlib.loads(p.read_bytes())
            except Exception: continue  # not ours to judge
            argv=[str(a) for a in data.get('ProgramArguments') or [data.get('Program','')]]
            label=str(data.get('Label') or p.stem)
            ours=bool(own.fullmatch(label))
            if ours or runs_member(argv): found.append(dict(kind='service',id=label,path=str(p),ours=ours))
    elif platform.system()=='Linux':
        for p in sorted((HOME/'.config/systemd/user').glob('*.service')):
            try: text=p.read_text(encoding='utf-8',errors='replace')
            except OSError: continue
            argv=[a.strip('"') for l in re.findall(r'^ExecStart=[:@+!-]*(.*)$',text,re.M) for a in l.split()]
            ours=p.stem==name or p.stem.startswith((name+'-','mailbox') if name=='mail-use' else name+'-')
            if ours or runs_member(argv): found.append(dict(kind='service',id=p.name,path=str(p),ours=ours))
    return found


def owner_steps(name):
    # Members that know better than we do how to stop themselves run first, while they still exist.
    exe=installed_cli(name)
    if name=='iphone-use':
        script=HOME/'.iphone-use/uninstall.sh'
        if not script.is_file(): return []
        named=sorted(p.name for p in (HOME/'.iphone-use/instances').glob('*') if p.is_dir())
        return [['bash',str(script),'--instance',n] for n in named]+[['bash',str(script)]]
    if not exe: return []
    return {'chrome-use':[[exe,'extension','uninstall','--json']],'bitwarden-use':[[exe,'stop-agent']],
            'wechat-use':[[exe,'daemon','stop']]}.get(name,[])


def removal(name):
    items=[];manual=[];seen=set()
    roots=[BASE/name]+[p for d in PROGRAM_DIRS.get(name,[]) for p in expand(d)]
    if name=='iphone-use': roots.append(HOME/'.iphone-use')
    writable=lambda p:os.access(p.parent,os.W_OK)
    main=ALIASES.get(name,[name]);commands=[];main_dirs=set();gone=[]
    if name not in NO_CLI:
        for d in command_dirs():
            for n in dict.fromkeys([name]+main+EXTRA_COMMANDS.get(name,[])):
                p=d/n
                if not os.path.lexists(p) or p.is_dir(): continue
                if n==name: main_dirs.add(d)
                # A second name such as agent-browser may belong to another program: it goes only when it is a link
                # to this member, or a helper the owner installer writes beside the command.
                elif p.is_symlink():
                    if not under(p,roots+gone): continue
                elif d not in main_dirs or not (n.startswith(name) or name=='wechat-use'): continue
                gone.append(p);commands.append(str(p))
                (items if writable(p) else manual).append(dict(kind='command',path=str(p),**({} if writable(p) else dict(reason='needs administrator rights'))))
        active=installed_cli(name)
        for p in ([active]+shadowed_clis(name,active)) if active else []:
            place=lambda x:(os.path.realpath(Path(x).parent),Path(x).name)
            if place(p) not in [place(c) for c in commands] and not under(p,roots): manual.append(dict(kind='command',path=str(p),reason='installed another way'))
    services=member_services(name,commands,roots)
    for s in services:
        if s.pop('ours'): items.insert(0,s)
        else: manual.append(dict(s,reason='a background job of your own uses it'))
    sources=canonical_sources([name]) if name!='use-family' else {}
    for h in HOSTS:
        p=HOME/HOSTS[h]['skills']/name
        if not os.path.lexists(p): continue
        place=str(Path(os.path.realpath(p.parent))/name)
        if place in seen: continue
        seen.add(place)
        if p.is_symlink(): items.append(dict(kind='skill',path=str(p),host=h))
        elif (p/'.git').exists():
            why=checkout_work(p)
            (manual if why else items).append(dict(kind='skill',path=str(p),host=h,**(dict(reason=why) if why else {})))
        elif unchanged_skill(name,p,sources) or published_skill(name,p): items.append(dict(kind='skill',path=str(p),host=h))
        else: manual.append(dict(kind='skill',path=str(p),host=h,reason='it may hold changes of yours'))
    try: plugins=[e for e in plugin_entries() if e['key'].split('@')[0]==name]
    except RuntimeError as e: plugins=[];manual.append(dict(kind='plugin',id=name,host='claude',reason=str(e)))
    for e in plugins:
        row=dict(kind='plugin',id=e['key'],host='claude',scope=e.get('scope','user'),**({'project':e['projectPath']} if e.get('projectPath') else {}))
        (items if shutil.which('claude') else manual).append(row if shutil.which('claude') else dict(row,reason='Claude CLI not installed'))
    try:
        for e in codex_entries():
            if e['name']==name: items.append(dict(kind='plugin',id=e['pluginId'],host='codex'))
    except (OSError,ValueError,RuntimeError): manual.append(dict(kind='plugin',id=name,host='codex',reason='Codex plugins could not be read'))
    for d in PROGRAM_DIRS.get(name,[]):
        for p in expand(d):
            kind='app' if p.suffix=='.app' else 'files'
            (items if writable(p) else manual).append(dict(kind=kind,path=str(p),**({} if writable(p) else dict(reason='needs administrator rights'))))
    if name=='iphone-use' and (HOME/'.iphone-use/uninstall.sh').is_file(): items.append(dict(kind='files',path=str(HOME/'.iphone-use'),owner=True))
    if (BASE/name).is_dir():
        why=checkout_work(BASE/name) if (BASE/name/'.git').exists() else 'it is not a checkout this manager made'
        (manual if why else items).append(dict(kind='checkout',path=str(BASE/name),**(dict(reason=why) if why else {})))
    if name in PINNABLE and pin_file(name).exists(): items.append(dict(kind='pin',path=str(pin_file(name))))
    if name=='chrome-use' and items: manual.append(dict(kind='browser-extension',id='knfcmbamhjmaonkfnjhldjedeobeafmk',url='chrome://extensions/?id=knfcmbamhjmaonkfnjhldjedeobeafmk',reason='only Chrome can remove it'))
    if name=='iphone-use' and items: manual.append(dict(kind='phone-app',id='iphone-use',reason='the helper app on the phone is deleted on the phone'))
    return items,manual


def kept_data(name):
    rows=[];seen=set()
    patterns=list(USER_DATA.get(name,[]))
    if name=='profile-use': patterns=[('profile',f.rsplit('/',1)[0]) for i in SETUP[name] for f in i['files']]
    if name=='memory-use' and (exe:=installed_cli(name)):
        code,text=run([exe,'path'],timeout=15)
        lines=[l.strip() for l in text.splitlines() if l.strip().startswith('/')] if code==0 else []
        if lines and Path(lines[-1]).is_dir(): rows.append(dict(kind='notes',path=lines[-1])); seen.add(os.path.realpath(lines[-1]))
    for kind,pattern in patterns:
        for p in expand(pattern):
            if os.path.realpath(p) in seen: continue
            seen.add(os.path.realpath(p)); rows.append(dict(kind=kind,path=str(p)))
    return rows


def drop(path):
    p=Path(path)
    if p.is_symlink() or p.is_file(): p.unlink()
    elif p.exists(): shutil.rmtree(p)


def remove_item(name,item):
    kind=item['kind']
    if kind=='service':
        p=Path(item['path'])
        if platform.system()=='Darwin': run(['launchctl','bootout',f'gui/{os.getuid()}/{item["id"]}'],timeout=30)
        else: run(['systemctl','--user','disable','--now',item['id']],timeout=30)
        # Moved aside, not deleted: it holds choices (address, interval) the user may want back.
        kept=STATE/'removed'/name; kept.mkdir(parents=True,exist_ok=True)
        shutil.move(str(p),str(kept/p.name)); item['backup']=str(kept/p.name)
    elif kind=='plugin':
        exe=shutil.which(item['host'])
        if not exe: raise RuntimeError(item['host']+' CLI not installed')
        argv=[exe,'plugin','uninstall',item['id'],'--scope',item['scope'],'--keep-data'] if item['host']=='claude' else [exe,'plugin','remove',item['id']]
        cwd=item.get('project')
        if cwd and not Path(cwd).is_dir(): raise RuntimeError('its project folder is gone')
        code,text=run(argv,cwd,timeout=90)
        write_log(f'\n{datetime.datetime.now().isoformat()} uninstall {name}\n{text}')
        if code: raise RuntimeError('the host could not remove the plugin; see private upgrade log')
    else: drop(item['path'])


def uninstall(name,dry):
    if name not in NAMES: raise RuntimeError('Unknown family member: '+name)
    if os.name=='nt': raise RuntimeError('Uninstalling family members needs macOS or Linux for now')
    items,manual=removal(name);keep=kept_data(name)
    flows=HOME/'.iphone-use/flows'
    if name=='iphone-use' and flows.is_dir() and any(flows.iterdir()):
        keep.append(dict(kind='flows',path=str(flows if dry else STATE/'kept/iphone-use-flows')))
    result=dict(ok=True,name=name,dryRun=dry,installed=bool(items),items=items,keep=keep,manual=manual)
    if dry or not items:
        for i in items: i['status']='planned'
        return result
    with lock():
        if name=='iphone-use' and flows.is_dir() and any(flows.iterdir()):
            shutil.copytree(flows,STATE/'kept/iphone-use-flows',dirs_exist_ok=True)
        for argv in owner_steps(name):
            code,text=run(argv,timeout=180)
            write_log(f'\n{datetime.datetime.now().isoformat()} uninstall {name}\n{text}')
            # iphone-use's script owns its daemons and state; if it refuses, nothing else may be pulled from under it.
            if code and name=='iphone-use':
                for i in items: i['status']='kept'
                return dict(result,ok=False,error='iphone-use could not stop itself; nothing else was removed, see private upgrade log')
        for item in items:
            try:
                if item['kind']!='plugin' and not os.path.lexists(item['path']): item['status']='removed'; continue
                if item.get('owner'): item.update(status='failed',reason='left behind by its own uninstaller'); continue
                remove_item(name,item); item['status']='removed'
            except (OSError,RuntimeError,shutil.Error) as e: item.update(status='failed',reason=str(e) if isinstance(e,RuntimeError) else type(e).__name__)
    result['ok']=all(i['status']=='removed' for i in items)
    return result


def print_removal(report):
    if not report['installed'] and not report['manual']: print(tr('uninstall_none',name=report['name'])); return
    where=lambda i:home_path(i.get('path') or i.get('url') or i.get('id',''))+(' ('+i['host']+')' if i.get('host') else '')
    for title,rows in ((tr('uninstall_plan' if report['dryRun'] else 'uninstall_done'),report['items']),(tr('uninstall_keep'),report['keep']),(tr('uninstall_manual'),report['manual'])):
        if not rows: continue
        print(paint(title,'bold'))
        for i in rows:
            bad=i.get('status')=='failed'
            print('  '+paint('✗ ' if bad else '· ','red' if bad else 'dim')+where(i)+('  '+paint(i['reason'],'dim') if i.get('reason') else ''))
    if report.get('error'): print(paint(report['error'],'red'))


# ---- is it usable, and what is missing ----
def member_installed(name):
    if name not in NO_CLI: return bool(installed_cli(name))
    try: plugins=plugin_versions()
    except RuntimeError: plugins={}
    return name in plugins or any((p/'SKILL.md').is_file() for p in skill_paths(name))


def probe_json(argv):
    code,text=run(argv,timeout=25)
    start=text.find('{')
    try: data=json.JSONDecoder().raw_decode(text[start:])[0] if start>=0 else {}
    except ValueError: data={}
    return code,data if isinstance(data,dict) else {}


def missing_step(name):
    # Only read-only commands. Returns the next step for the user, '' when usable, None when it cannot be told.
    exe=installed_cli(name)
    if name=='chrome-use':
        code,data=probe_json([exe,'extension','status','--json'])
        data=data.get('data',data)
        if data.get('connectedProfiles'): return ''
        if code or not data: return None
        return 'open-chrome' if data.get('chromeExtension') else 'extension'
    todo=setup_required([name])
    if name=='iphone-use':
        if todo: return 'pair-phone'
        return 'connect-phone' if run([exe,'status'],timeout=25)[0] else ''
    if name=='android-use':
        code,data=probe_json([exe,'doctor'])
        if not isinstance(data.get('devices'),list): return None
        rows=[d for d in data['devices'] if isinstance(d,dict)]
        if any(d.get('state')=='device' and not d.get('problem') for d in rows): return ''
        return 'allow-phone' if rows else 'connect-phone'
    if name=='reminders-use':
        code,data=probe_json([exe,'status','--json'])
        access=data.get('status',{}).get('access')
        return '' if access=='granted' else 'allow-reminders' if access else None
    if name=='bitwarden-use':
        if todo: return 'account'
        return 'unlock' if run([exe,'unlocked'],timeout=15)[0] else ''
    if todo: return {'mail-use':'account','discord-use':'account','wechat-use':'activate','memory-use':'notes','profile-use':'profile'}.get(name,'setup')
    return ''


def readiness(names):
    from concurrent.futures import ThreadPoolExecutor
    def one(name):
        if not member_installed(name): return dict(name=name,installed=False,ready=False,step='install')
        step=missing_step(name);exe=None if name in NO_CLI else installed_cli(name)
        row=dict(name=name,installed=True,version=cli_version(exe) if exe else None,ready=None if step is None else step=='')
        if step: row['step']=step
        command=next((i['command'] for i in setup_required([name]) if i.get('command')),None)
        if step and command: row['command']=command
        return row
    if not names: return []
    with ThreadPoolExecutor(max_workers=min(8,len(names))) as pool: return list(pool.map(one,names))


# ---- what the family can do, for hosts that show it ----
CATALOG_URL='https://raw.githubusercontent.com/leeguooooo/plugins/main/'


def published(url,cache,refresh=False,hours=6):
    # The published file, a recent copy, or the last copy when the network is away.
    old=read(cache)
    if old.get('data') and not refresh and 0<=time.time()-old.get('at',0)<hours*3600: return old['data']
    try:
        data=json.loads(fetch(url).decode('utf-8'))
        if not isinstance(data,dict): raise ValueError('not an object')
        save(cache,dict(at=time.time(),data=data)); return data
    except (OSError,ValueError):
        if old.get('data'): return old['data']
        raise RuntimeError('The list of tools could not be fetched; check the network and try again')


def machine():
    arch={'x86_64':'x64','amd64':'x64','arm64':'arm64','aarch64':'arm64'}.get(platform.machine().lower(),platform.machine().lower())
    return {'Darwin':'darwin','Linux':'linux','Windows':'win32'}.get(platform.system(),platform.system().lower())+'-'+arch


def lacking(name):
    # Things the installer cannot bring along itself.
    if name=='iphone-use' and platform.system()=='Darwin' and not (Path('/Applications/Xcode.app').is_dir() or list(Path('/Applications').glob('Xcode*.app'))): return ['xcode']
    return []


def catalog(names,refresh=False):
    unknown=set(names)-set(NAMES)
    if unknown: raise RuntimeError('Unknown family member: '+', '.join(sorted(unknown)))
    local=os.environ.get('USE_CATALOG_DIR')
    get=(lambda f:read(Path(local)/f)) if local else (lambda f:published(CATALOG_URL+f,STATE/'published'/f,refresh))
    shown=get('showcase.json');manifests={p['name']:p for p in get('catalog.json').get('plugins',[]) if isinstance(p,dict) and p.get('name')}
    rows=[];here=machine()
    for tool in shown.get('tools',[]):
        name=tool.get('name') if isinstance(tool,dict) else None
        if name not in NAMES or (names and name not in names): continue
        m=manifests.get(name,{});repo=REPOS.get(name,name)
        row=dict(tool,version=m.get('version'),license=m.get('license'),source='https://github.com/leeguooooo/'+repo,
            supported=here in m.get('platforms',[here]),lacking=lacking(name),installed=member_installed(name))
        if m.get('commercial') is False: row['commercial']=False
        if names:
            # The longer page (comparison, clip, things to try) belongs to the member's own repository.
            try: row['page']=read(Path(local)/'pages'/(name+'.json')) if local else published(f'https://raw.githubusercontent.com/leeguooooo/{repo}/main/use-page.json',STATE/'published/pages'/(name+'.json'),refresh)
            except RuntimeError: row['page']={}
        rows.append(row)
    return dict(ok=True,groups=shown.get('groups',[]),tools=rows)


# Members check for their own new version once a day. This file is the durable form of
# USE_NO_AUTOUPDATE for all of them; the schedule of use auto is a separate, explicit choice.
def members_off_file():
    return Path(os.environ.get('XDG_CONFIG_HOME') or HOME/'.config')/'use-family/no-autoupdate'


def members_auto(on):
    p=members_off_file()
    if on: p.unlink(missing_ok=True)
    else:
        p.parent.mkdir(parents=True,exist_ok=True)
        p.write_text('Members of the use family do not update themselves while this file exists.\nTurn it back on: use auto enable --members\n',encoding='utf-8')
    return dict(ok=True,members=not p.exists())


def busy():
    try:
        with lock(): pass
        return False
    except RuntimeError: return True


LOG_LOCK=__import__('threading').Lock()


def write_log(text):
    with LOG_LOCK: _write_log(text)  # skill pulls log from several threads; rotate and append one at a time


def _write_log(text):
    text=redact(text)
    STATE.mkdir(parents=True,exist_ok=True)
    p=STATE/'upgrade.log'
    if p.exists() and p.stat().st_size>5_000_000: os.replace(p,STATE/'upgrade.previous.log')
    with open(p,'a',encoding='utf-8') as f:
        if os.name!='nt': os.chmod(p,0o600)
        f.write(text+'\n')


def color_enabled(stream):
    if os.environ.get('NO_COLOR') or os.environ.get('TERM')=='dumb':return False
    if os.environ.get('FORCE_COLOR'):return True
    if not stream.isatty():return False
    if os.name!='nt':return True
    try:  # Windows consoles render ANSI only after virtual terminal processing is enabled.
        import ctypes
        kernel=ctypes.windll.kernel32;handle=kernel.GetStdHandle(-11);mode=ctypes.c_uint32()
        return bool(kernel.GetConsoleMode(handle,ctypes.byref(mode)) and kernel.SetConsoleMode(handle,mode.value|4))
    except (AttributeError,OSError):return False


STYLES={'bold':'1','dim':'2','red':'31','green':'32','yellow':'33','cyan':'36'}


def paint(text,*styles,stream=None):
    if not text or not color_enabled(stream or sys.stdout):return text
    return '\033['+';'.join(STYLES[s] for s in styles)+'m'+text+'\033[0m'


def progress(report,label=''):
    if not report.get('json') and sys.stderr.isatty():
        print('\r\033[2K'+(paint('› ','cyan',stream=sys.stderr)+paint(label,'dim',stream=sys.stderr) if label else ''),end='',file=sys.stderr,flush=True)


def failure_reason(code,text,channel):
    if code==124: return 'command timed out; inspect before retrying'
    if channel=='skill' and re.search(r'fast.forward|diverging branches|divergent branches',text,re.I):
        return 'Git history diverged; local checkout preserved'
    if re.search(r'rate.limit|rate_limit',text,re.I): return 'GitHub API rate limit reached; CLI upgrade deferred'
    # A tool that refuses to upgrade while it has work in progress (sflow's blocked runs) is not a remote error.
    if re.search(r'upgrade blocked',text,re.I): return 'the tool refused to upgrade while it has work in progress'
    # Not inside run IDs or hashes: sflow's run UUIDs contain "403".
    if re.search(r'(?<![\w-])403(?![\w-])',text): return 'remote access denied (HTTP 403)'
    if re.search(r'authentication failed|permission denied|could not read.*[Uu]sername',text,re.I): return 'repository authentication required'
    return 'owner command failed; see private upgrade log'


def step(report,name,channel,argv,cwd=None,before=None,after=None,target=None):
    code,text=run(argv,cwd)
    write_log(f'\n{datetime.datetime.now().isoformat()} {channel} {name}\n{text}')
    try: observed=after() if after else None
    except (OSError,ValueError,RuntimeError): observed=None; code=code or 3
    status='failed' if code else 'completed'
    if code==0 and after:
        if target and (not version(observed or '') or not version(target) or tuple(map(int,version(observed).split('.')))<tuple(map(int,version(target).split('.')))): status='failed'
        elif version(before) and version(observed) and tuple(map(int,version(observed).split('.')))<tuple(map(int,version(before).split('.'))): status='failed'
        elif not target: status='unverified'
        elif observed!=before: status='updated'
        elif observed: status='current' if target else 'unverified'
        else: status='unverified'
    row=dict(name=name,channel=channel,status=status,exitCode=code,before=before,after=observed,target=target)
    if status=='failed': row['reason']=failure_reason(code,text,channel) if code else 'installed version did not reach the expected target'
    # A checkout with its own commits (a dev worktree on a feature branch) is the user's work, not a failed update.
    if row.get('reason')=='Git history diverged; local checkout preserved': row['status']='manual'
    report['items'].append(row)
    return row


PROBES={}


def github_limit_reached():
    authenticated=bool(github_token())
    cache=STATE/'github-api-limit.json'
    cached=read(cache).get('reset',0)
    if not authenticated and isinstance(cached,(int,float)) and time.time()<cached<time.time()+86400:return True
    try:
        headers={'User-Agent':'use-family/'+VERSION}
        token=github_token()
        if token:headers['Authorization']='Bearer '+token
        request=urllib.request.Request('https://api.github.com/rate_limit',headers=headers)
        with urllib.request.urlopen(request,timeout=5) as response:data=json.load(response)
        core=data.get('resources',{}).get('core',{})
        reset=core.get('reset',0)
        limited=core.get('remaining')==0 and isinstance(reset,(int,float)) and time.time()<reset<time.time()+86400
        if limited and not authenticated:save(cache,{'reset':reset})
        return limited
    except (OSError,ValueError):return False  # Unknown is not a confirmed rate limit.


def upgrade_probe(exe):
    code,text=run([exe,'upgrade','--check'],timeout=40)
    PROBES[str(exe)]=(code,redact(text))
    if code: return None,None
    text=re.sub(r'\x1b\[[0-?]*[ -/]*[@-~]','',text)
    try:
        d=json.loads(text)
        if isinstance(d,dict):
            have=d.get('current') or d.get('current_version')
            want=d.get('latest') or d.get('latest_version')
            if want: return version(have),version(want)
    except ValueError: pass
    m=re.search(r'v?(\d+\.\d+\.\d+)\s*(?:->|→)\s*v?(\d+\.\d+\.\d+)',text)
    if m: return m.group(1),m.group(2)
    if re.search(r'up.to.date|already.*(?:latest|current)|已是最新|已.*最新',text,re.I):
        have=cli_version(exe); return have,have
    return None,None


def expected_cli(exe):
    return cached_probe(exe)[1]


# Results of each installed CLI's --help and upgrade --check, gathered side by side before the
# per-tool loop: every check is its own network round trip, and one after another they took most
# of a use upgrade. Upgrades themselves still run one at a time.
PREFETCH={}


def prefetch_clis(names):
    from concurrent.futures import ThreadPoolExecutor
    jobs=[(n,exe) for n in names if n not in ('thermo-use','use-family') and (exe:=installed_cli(n))]
    def one(job):
        name,exe=job
        help_result=run([exe,'--help'],timeout=15)
        wants=help_result[0]==0 and (name=='wechat-use' or re.search(r'\bupgrade\b',help_result[1]))
        return str(exe),dict(help=help_result,probe=upgrade_probe(exe) if wants else None,version=cli_version(exe))
    PREFETCH.clear()
    if not jobs: return
    with ThreadPoolExecutor(max_workers=min(8,len(jobs))) as pool:
        PREFETCH.update(pool.map(one,jobs))


def cached_help(exe):
    hit=PREFETCH.get(str(exe))
    return hit['help'] if hit else run([exe,'--help'],timeout=15)


def cached_version(exe):
    # Only for the version before an upgrade; the readback after one always asks the CLI again.
    hit=PREFETCH.get(str(exe))
    return hit['version'] if hit and hit.get('version') else cli_version(exe)


def cached_probe(exe):
    hit=PREFETCH.get(str(exe))
    return hit['probe'] if hit and hit['probe'] is not None else upgrade_probe(exe)


def thermo_version():
    for app in (Path('/Applications/Thermo.app'), HOME/'Applications/Thermo.app'):
        info=app/'Contents/Info.plist'
        if info.exists():
            try: return str(plistlib.loads(info.read_bytes()).get('CFBundleShortVersionString'))
            except (OSError,ValueError): pass
    return None


def thermo_upgrade(report,check):
    if platform.system()!='Darwin': return
    try:
        feed=ET.fromstring(fetch('https://app.leeguoo.com/thermo/appcast.xml'))
        versions=[n.text for n in feed.iter() if n.tag.endswith('shortVersionString') and n.text and re.fullmatch(r'\d+\.\d+\.\d+',n.text)]
        if not versions: raise RuntimeError('Thermo appcast has no release version')
        target=max(versions,key=lambda v:tuple(map(int,v.split('.'))))
        before=thermo_version()
        if check:
            report['items'].append(dict(name='thermo-use',channel='app',status='current' if before==target else 'available',before=before,target=target)); return
        if before and tuple(map(int,before.split('.')))>tuple(map(int,target.split('.'))):
            report['items'].append(dict(name='thermo-use',channel='app',status='current',before=before,target=target,reason='newer installed app retained')); return
        cli=installed_cli('thermo-use')
        have=cli_version(cli) if cli else None
        if have and tuple(map(int,have.split('.')))>tuple(map(int,target.split('.'))):
            report['items'].append(dict(name='thermo-use',channel='app',status='manual',reason='newer CLI retained; owner installer would replace its alias',before=have,target=target)); return
        if before==target and have==target:
            report['items'].append(dict(name='thermo-use',channel='app',status='current',before=before,target=target))
            return
        if not before or before==target:
            # The official owner installer verifies the signed App and supplies the CLI aliases.
            # Never substitute the private/source thermo repo installer that only installs CLI binaries.
            with tempfile.TemporaryDirectory(prefix='use-thermo-') as tmp:
                script=Path(tmp)/'install.sh'
                script.write_bytes(fetch('https://raw.githubusercontent.com/leeguooooo/thermo-use/main/install.sh'))
                row=step(report,'thermo-use','app',['sh',script],before=before,after=thermo_version,target=target)
                if row['status']!='failed' and not installed_cli('thermo-use'): row['status']='unverified'
        else:
            exe=installed_cli('thermo-use')
            if not exe: raise RuntimeError('Thermo App needs its owner update path; CLI is unavailable')
            row=step(report,'thermo-use','app',[exe,'app-control','updates','check','--yes','--json'],before=before,after=thermo_version,target=target)
            if row['exitCode']==0 and row['after']!=target:
                row['status']='pending'; row['reason']='Thermo update requested; installed App has not reached the target version yet'
    except Exception as error:
        report['items'].append(dict(name='thermo-use',channel='app',status='manual',reason='Thermo owner installer/update could not be verified; see official thermo-use installation guide',errorType=type(error).__name__))


def plugin_target(key):
    name,market=key.split('@',1)
    data=read(HOME/HOSTS['claude']['home']/'plugins/marketplaces'/market/'.claude-plugin/marketplace.json')
    return next((p.get('version') for p in data.get('plugins',[]) if p.get('name')==name),None)


def git_roots(only,unmanaged=None):
    paths=[]
    for n in only+(['use-family'] if set(only)==set(NAMES) else []):
        paths.extend(skill_paths(n))
    if set(only)==set(NAMES) or 'use-family' in only: paths.append(BASE/'plugins')
    seen=set()
    for p in paths:
        if not p.exists(): continue
        real=p.resolve()
        if real in seen: continue
        seen.add(real)
        code,text=run(['git','-C',str(real),'rev-parse','--show-toplevel'],timeout=10)
        if code:
            if unmanaged is not None and (p/'SKILL.md').is_file():
                managed=str(p.resolve()).startswith(str(HOME/'.local/share')+os.sep) or installer_marked(p)
                unmanaged.append(dict(name=p.name,channel='skill',status='owner-managed' if managed else 'manual',path=str(p),reason='installer-owned skill' if managed else 'copied/unmanaged skill preserved; no ownership baseline for automatic overwrite'))
            continue
        root=Path(text.strip())
        if root!=real and root in seen: continue
        seen.add(root); yield root


def installer_marked(skill):
    # Owner installers (e.g. iphone-use install.sh) record the SKILL.md they wrote in .<name>-release.
    for marker in Path(skill).glob('.*-release'):
        try:
            recorded=re.search(r'^skill_sha256=([0-9a-f]{64})\s*$',marker.read_text(encoding='utf-8',errors='replace'),re.M)
            if recorded and hashlib.sha256((Path(skill)/'SKILL.md').read_bytes()).hexdigest()==recorded.group(1): return True
        except OSError: continue
    return False


def copy_matches(copy,source):
    # A copied skill often holds only SKILL.md while the plugin root is a whole repo: every copied
    # file must be byte-identical to the same path in the owner source.
    copy=Path(copy); source=Path(source); seen=False
    for p in sorted(copy.rglob('*')):
        rel=p.relative_to(copy)
        if any(part in HASH_IGNORED for part in rel.parts): continue
        if p.is_symlink() or not p.is_file(): continue
        other=source/rel
        if other.is_symlink() or not other.is_file() or other.read_bytes()!=p.read_bytes(): return False
        seen=seen or rel==Path('SKILL.md')
    return seen

# Markers that hosts and installers write beside an unchanged skill: Claude Code's plugin cache lock
# and the release stamps of the iphone-use and reminders-use installers. They are not skill content.
HASH_IGNORED=('.git','node_modules','__pycache__','.DS_Store','.in_use','.iphone-use-release','.reminders-use-release')


def folder_hash(root):
    h=hashlib.sha256()
    for p in sorted(Path(root).rglob('*')):
        rel=p.relative_to(root)
        if any(part in HASH_IGNORED for part in rel.parts): continue
        if p.is_symlink(): value=b'link:'+os.readlink(p).encode()
        elif p.is_file(): value=p.read_bytes()+str(p.stat().st_mode & 0o111).encode()
        else: continue
        h.update(str(rel).replace(os.sep,'/').encode()+b'\0'+value+b'\0')
    return h.hexdigest()


def canonical_sources(names,inventory=None):
    # Read only the known skill locations in installed immutable plugin caches.
    allowed=set(plugin_names(names)); result={}
    roots=[]
    raw=read(plugin_registry())
    for key,entries in raw.get('plugins',raw).items():
        name=key.split('@')[0]
        if name not in allowed: continue
        for e in entries if isinstance(entries,list) else [entries]:
            if isinstance(e,dict) and e.get('installPath'): roots.append((name,str(e.get('version','0.0.0')),Path(e['installPath'])))
    try:
        for e in (codex_entries() if inventory is None else inventory):
            if e['name'] in allowed:
                roots.append((e['name'],str(e.get('version','0.0.0')),codex_cache()/e['marketplaceName']/e['name']/str(e['version'])))
    except (OSError,ValueError,RuntimeError): pass
    for name,v,root in roots:
        trusted=False
        for cache in (HOME/HOSTS['claude']['home']/'plugins/cache',codex_cache()):
            try: root.resolve().relative_to(cache.resolve()); trusted=True
            except ValueError: pass
        if not trusted: continue
        for p in (root/'skills'/name,root,root/'plugins/use-family/skills/use-family'):
            skill=p/'SKILL.md'
            if not skill.is_file(): continue
            if not re.search(r'^name:\s*[\"\']?'+re.escape(name)+r'[\"\']?\s*$',skill.read_text(encoding='utf-8',errors='replace'),re.M): continue
            try: sig=folder_hash(p)
            except OSError: continue
            result.setdefault(name,[]).append(dict(path=str(p),hash=sig,version=v)); break
    return result


def refresh_copies(report,items,baseline,names,check,replace=False):
    import uuid
    records=read(STATE/'copied-skills.json')
    if check:
        latest=baseline
    elif any(i.get('channel')=='codex-plugin' and i.get('status')=='manual' and i.get('name')=='codex' for i in report['items']):
        latest=canonical_sources(names,[])
    else:
        latest=canonical_sources(names) if items else {}
    for item in items:
        if item['status']!='manual':
            report['items'].append(item); continue
        path=Path(item['path']).resolve()
        try:
            current=folder_hash(path)
            candidates=latest.get(item['name'],[])
            if not candidates: report['items'].append(item); continue
            selected=max(candidates,key=lambda c:tuple(map(int,(version(c['version']) or '0.0.0').split('.'))))
            known={c['hash'] for c in baseline.get(item['name'],[])}
            if records.get(str(path),{}).get('hash'): known.add(records[str(path)]['hash'])
            if current==selected['hash'] or copy_matches(path,selected['path']):
                item['status']='current'; item['reason']='matches installed owner skill'; records[str(path)]={'hash':current,'version':selected['version']};report['items'].append(item);continue
            old_version=version(records.get(str(path),{}).get('version'))
            selected_version=version(selected.get('version'))
            if old_version and selected_version and tuple(map(int,old_version.split('.')))>tuple(map(int,selected_version.split('.'))):
                item['reason']='newer managed skill retained';report['items'].append(item);continue
            # The plugin cache need not hold the release that an installer copied from: a copy that is byte for
            # byte what the owner published is not the user's work either.
            before=[i.get('before') for i in report['items'] if i.get('channel')=='cli' and i.get('name')==item['name']]
            if current not in known and not replace and not published_skill(item['name'],path,before):
                item['reason']='local copy differs from known owner baseline; preserved';report['items'].append(item);continue
            if check:
                item.update(status='available',before=old_version,target=selected_version)
                item.pop('reason',None)
                report['items'].append(item);continue
            STATE.mkdir(parents=True,exist_ok=True)
            if path.parent.stat().st_dev!=STATE.stat().st_dev:
                item['reason']='cross-filesystem skill replacement needs manual review';report['items'].append(item);continue
            stage=STATE/'staging'/uuid.uuid4().hex; stage.parent.mkdir(parents=True,exist_ok=True)
            backup=STATE/'skill-backups'/(item['name']+'-'+uuid.uuid4().hex);backup.parent.mkdir(parents=True,exist_ok=True)
            shutil.copytree(selected['path'],stage,symlinks=True,ignore=shutil.ignore_patterns('.git','node_modules','__pycache__','.DS_Store'))
            if folder_hash(stage)!=selected['hash'] or folder_hash(path)!=current:
                shutil.rmtree(stage);item['reason']='skill changed while preparing update; preserved';report['items'].append(item);continue
            os.replace(path,backup)
            try: os.replace(stage,path)
            except OSError:
                if not path.exists(): os.replace(backup,path)
                raise
            records[str(path)]={'hash':selected['hash'],'version':selected['version']}
            item.update(status='updated',reason='verified owner baseline refreshed',backup=str(backup),before=old_version,after=selected_version)
        except (OSError,ValueError): item.update(status='manual',reason='copy update could not be completed; original/backup retained')
        report['items'].append(item)
    if not check and records: save(STATE/'copied-skills.json',records)


def upgrade(args):
    automatic=args.automatic
    config=read(CONFIG)
    if automatic:
        if os.environ.get('CI') or auto_update_off() or not config.get('enabled'):
            return dict(ok=True,skipped='automatic upgrades disabled'),0
        last=read(STATE/'last-attempt.json').get('at',0)
        last=last if isinstance(last,(int,float)) else 0
        hours=config.get('intervalHours',24)
        hours=hours if isinstance(hours,(int,float)) and hours>=1 else 24
        if time.time()-last < hours*3600:
            return dict(ok=True,skipped='not due'),0
    report=dict(ok=False,started=time.time(),automatic=automatic,check=args.check,json=args.json,items=[])
    with lock(),github_auth():
        progress(report,tr('scan'))
        if automatic: save(STATE/'last-attempt.json',{'at':time.time()})
        names=list(dict.fromkeys(RENAMED.get(n,n) for n in args.names)) if args.names else NAMES+COMPANIONS+['use-family']
        if automatic: names=[n for n in names if not auto_upgrade_off(n)]
        initial_plugins=plugin_entries()  # reject a corrupt registry before touching any tool
        try: inventory=initial_codex=codex_entries()
        except (OSError,ValueError,RuntimeError) as err:
            inventory=err;initial_codex=[]
        unknown=set(names)-set(NAMES+COMPANIONS+['use-family'])
        if unknown: raise RuntimeError('Unknown family member: '+', '.join(sorted(unknown)))
        pinned={n for n in names if n in PINNABLE and pin_file(n).exists()}
        for name in sorted(pinned):
            report['items'].append(dict(name=name,channel='cli',status='pinned',target=read(pin_file(name)).get('version')))
        names=[n for n in names if n not in pinned]
        progress(report,tr('copies'))
        copy_baselines=canonical_sources(names,initial_codex)
        limited=github_limit_reached() if any(installed_cli(n) for n in names if n not in ('thermo-use','use-family')) else False
        PROBES.clear()
        if not limited: prefetch_clis(names)
        # Each installed CLI owns its installer, native apps and skill refresh. Do not install missing tools.
        for name in names:
            progress(report,tr('check_tool' if args.check else 'upgrade_tool',name=name))
            if automatic and not read(CONFIG).get('enabled'): break
            if automatic and auto_upgrade_off(name): continue
            if name=='thermo-use':
                skill_installed=any((p/'SKILL.md').is_file() for p in skill_paths(name))
                if installed_cli(name) or thermo_version() or skill_installed or any(e['key'].split('@')[0]==name for e in initial_plugins) or any(e['name']==name for e in initial_codex): thermo_upgrade(report,args.check)
                continue
            exe=installed_cli(name)
            if not exe: continue
            shadowed=shadowed_clis(name,exe)
            if shadowed:
                report.setdefault('duplicates',[]).append(dict(name=name,active=exe,shadowed=shadowed))
            if limited:
                report['items'].append(dict(name=name,channel='cli',status='pending',before=cli_version(exe),target=None,reason='GitHub API rate limit reached; CLI upgrade deferred'));continue
            code,help_text=cached_help(exe)
            if code:
                report['items'].append(dict(name=name,channel='cli',status='unverified',exitCode=code,reason='CLI help could not be read; upgrade support not determined',diagnostic=probe_diagnostic([exe,'--help'],code,help_text,'cli-help')));continue
            probe=cached_probe(exe) if name=='wechat-use' else (None,None)
            if not re.search(r'\bupgrade\b',help_text) and name!='wechat-use':
                report['items'].append(dict(name=name,channel='cli',status='manual',reason='installed version has no upgrade command')); continue
            before=probe[0] or cached_version(exe)
            target=probe[1] if name=='wechat-use' else expected_cli(exe)
            if not target:
                probe_code,probe_text=PROBES.get(str(exe),(0,''))
                reason=failure_reason(probe_code,probe_text,'cli') if probe_code else 'latest version could not be checked; installer not run'
                if reason=='owner command failed; see private upgrade log':reason='latest version could not be checked; installer not run'
                if 'GitHub API rate limit' in reason:limited=True
                row=dict(name=name,channel='cli',status='pending' if limited else 'unverified',before=before,target=None,reason=reason)
                if probe_text:
                    row['diagnostic']=probe_diagnostic([exe,'upgrade','--check'],probe_code,probe_text,'version-check')
                report['items'].append(row);continue
            if not args.check and before and target and tuple(map(int,before.split('.')))>tuple(map(int,target.split('.'))):
                report['items'].append(dict(name=name,channel='cli',status='current',before=before,target=target,reason='newer installed version retained')); continue
            if args.check:
                newer=not before or tuple(map(int,target.split('.')))>tuple(map(int,before.split('.')))
                report['items'].append(dict(name=name,channel='cli',status='available' if newer else 'current',before=before,target=target)); continue
            if before==target:
                report['items'].append(dict(name=name,channel='cli',status='current',before=before,target=target));continue
            step(report,name,'cli',[exe,'upgrade'],before=before,after=(lambda e=exe:upgrade_probe(e)[0] or cli_version(e)) if name=='wechat-use' else (lambda e=exe:cli_version(e)),target=target)
        unmanaged=[]
        def skill_pull(root):
            # Each checkout is its own repository, so they are pulled side by side; rows keep their order.
            local={'items':[]}
            code,dirty=run(['git','-C',root,'status','--porcelain'],timeout=15)
            if code or dirty.strip():
                return [dict(name=root.name,channel='skill',status='manual',reason='checkout is dirty or unreadable',path=str(root))]
            if args.check:
                return [dict(name=root.name,channel='skill',status='installed',path=str(root))]
            head=lambda:(lambda r:r[1].strip() if r[0]==0 and re.fullmatch(r'[0-9a-f]{7,40}',r[1].strip()) else None)(run(['git','-C',root,'rev-parse','--short','HEAD'],timeout=10))
            before=head()
            row=step(local,root.name,'skill',['git','-C',root,'pull','--ff-only']);row['path']=str(root)
            after=head() if row['status']=='completed' and before else None
            if after and after!=before: row.update(status='updated',before=before,after=after)
            return local['items']
        roots=list(git_roots(names,unmanaged))
        if roots:
            progress(report,tr('skill_progress',name=', '.join(r.name for r in roots[:3])+(' …' if len(roots)>3 else '')))
            from concurrent.futures import ThreadPoolExecutor
            with ThreadPoolExecutor(max_workers=min(8,len(roots))) as pool:
                for rows in pool.map(skill_pull,roots): report['items'].extend(rows)
        codex_upgrade(report,names,args.check,inventory)
        if not args.check:
            entries=[e for e in plugin_entries() if e['key'].split('@')[0] in plugin_names(names)]
            claude=shutil.which('claude')
            if entries and not claude: report['items'].append(dict(name='claude',channel='plugin',status='manual',reason='Claude CLI not installed'))
            if claude:
                markets=sorted({e['key'].split('@',1)[1] for e in entries if '@' in e['key']})
                refreshed={market for market in markets if step(report,market,'marketplace',[claude,'plugin','marketplace','update',market])['status']=='completed'}
                for e in entries:
                    progress(report,tr('claude_progress',name=e['key'].split('@')[0]))
                    if automatic and not read(CONFIG).get('enabled'): break
                    scope=e.get('scope','user'); cwd=e.get('projectPath') if scope in ('project','local') else None
                    if scope in ('project','local') and (not cwd or not Path(cwd).is_dir()):
                        report['items'].append(dict(name=e['key'],channel='plugin',status='manual',reason='project directory unavailable')); continue
                    def after(entry=e):
                        return next((r.get('version') for r in plugin_entries() if r['key']==entry['key'] and r.get('scope','user')==entry.get('scope','user') and r.get('projectPath')==entry.get('projectPath')),None)
                    target=plugin_target(e['key'])
                    # The freshly refreshed catalog already names this version: claude plugin update would
                    # only confirm it, at 2-7 s per plugin. Ask it only when something may change.
                    if target and e.get('version')==target and e['key'].split('@',1)[-1] in refreshed:
                        report['items'].append(dict(name=e['key'],channel='plugin',status='current',before=target,after=target,target=target)); continue
                    step(report,e['key'],'plugin',[claude,'plugin','update',e['key'],'--scope',scope],cwd=cwd,before=e.get('version'),after=after,target=target)
        else:
            report['items'].extend(dict(name=e['key'],channel='plugin',status='installed',before=e.get('version')) for e in plugin_entries() if e['key'].split('@')[0] in plugin_names(names))
        progress(report,tr('verify'))
        refresh_copies(report,unmanaged,copy_baselines,names,args.check,getattr(args,'replace_copies',False))
        # Preserve the nonzero exit for unresolved work. Surface verified
        # progress separately so one failed channel cannot obscure the rest.
        counts={}
        for item in report['items']:
            status=item['status']
            counts[status]=counts.get(status,0)+1
        report['counts']=counts
        report['ok']=not any(k in counts for k in ('failed','manual','unverified','pending'))
        report['partial']=not report['ok'] and any(k in counts for k in ('updated','current','available','completed'))
        report['finished']=time.time(); report.pop('json')
        if not args.check: save(STATE/'last-report.json',report)
        progress(report)
        return report,0 if report['ok'] else 2


def manager_upgrade(args):
    """Keep self updates independent of family inventory, scheduling and reports."""
    report=dict(ok=False,started=time.time(),automatic=False,check=args.check,json=args.json,scope='manager',items=[])
    with lock(),github_auth():
        self_upgrade(report,args.check)
        report['ok']=bool(report['items']) and all(i['status'] not in ('failed','manual','unverified','pending') for i in report['items'])
        report['finished']=time.time();report.pop('json')
        if not args.check:save(STATE/'last-manager-report.json',report)
    return report,0 if report['ok'] else 2


def plugin_names(names):
    return names+(['use-manager'] if 'use-family' in names else [])


def tool_name(item):
    name=item.get('name','').split('@')[0]
    return 'use-family' if name=='use-manager' else name


def human_reason(item):
    reason=item.get('reason','')
    messages={
        'command timed out; inspect before retrying':'命令超时，请检查工具状态后再重试',
        'remote access denied or rate limited':'远端拒绝访问或触发限流，请稍后重试',
        'remote access denied (HTTP 403)':'远端拒绝访问（HTTP 403），请检查访问权限或服务限制',
        'the tool refused to upgrade while it has work in progress':'工具有进行中的任务，拒绝现在升级；任务结束后再试',
        'repository authentication required':'仓库需要认证，请先检查 Git 登录',
        'installed version did not reach the expected target':'实际安装版本未达到目标版本',
        'local copy differs from known owner baseline; preserved':'技能副本与已知原版不同，已保留',
        'installed version has no upgrade command':'当前 CLI 没有自动升级入口',
        'Thermo update requested; installed App has not reached the target version yet':'已请求更新 Thermo，等待 App 完成更新',
        'native marketplace refresh would include plugins outside the requested family scope':'市场更新会涉及所选范围以外的插件，已跳过',
        'native Codex plugin inventory unavailable':'无法读取 Codex 已安装插件，已跳过',
        'Codex plugin inventory timed out after 30s; retry the inventory command':'读取 Codex 插件清单超时（30 秒），请重试清单命令；已跳过更新',
        'Codex plugin inventory command failed':'Codex 插件清单命令失败，已跳过更新',
        'Codex plugin inventory returned invalid JSON':'Codex 插件清单返回了无效 JSON，已跳过更新',
        'Unsupported Codex plugin inventory schema':'Codex 插件清单结构不受支持，已跳过更新',
        'plugin version, installed set or enabled state could not be verified':'无法确认插件版本、安装列表或启用状态',
        'latest version could not be checked; installer not run':'无法获取最新版本，未运行安装器；现有版本已保留',
        'GitHub API rate limit reached; CLI upgrade deferred':'GitHub API 被限流，已暂缓 CLI 升级',
        'latest version could not be checked; installed version retained':'无法获取最新版本，现有安装版本未变',
        'Claude CLI not installed':'未安装 Claude CLI，插件暂未更新',
        'Thermo owner installer/update could not be verified; see official thermo-use installation guide':'无法确认 Thermo 官方安装或更新结果，请查看 thermo-use 安装说明',
        'copy update could not be completed; original/backup retained':'未能完成技能副本更新，原目录或备份已保留',
        'local/managed marketplace is owned by its host; no Git upgrade path':'本地或托管市场由宿主管理，没有 Git 自动升级路径',
        'newer CLI retained; owner installer would replace its alias':'现有 CLI 版本较新，已保留；官方安装器会替换它的别名',
        'newer installed app retained':'现有 App 版本较新，已保留',
        'newer installed version retained':'现有版本较新，已保留',
        'project directory unavailable':'项目目录不可用，已跳过',
        'verified owner baseline refreshed':'已核对原版并刷新技能',
        'cross-filesystem skill replacement needs manual review':'技能目录跨文件系统，需确认后再替换',
        'skill changed while preparing update; preserved':'准备更新时技能内容发生变化，已保留',
        'newer managed skill retained':'现有技能版本较新，已保留',
        'matches installed owner skill':'与已安装的原版技能一致',
        'copied/unmanaged skill preserved; no ownership baseline for automatic overwrite':'无法核对来源的技能副本已保留，未自动覆盖',
    }
    if not reason and item.get('status')=='unverified' and not item.get('target'):
        reason='latest version could not be checked; installed version retained'
    short={'owner command failed; see private upgrade log':'reason_owner_failed','CLI help could not be read; upgrade support not determined':'reason_cli_broken',
        'Git history diverged; local checkout preserved':'reason_diverged','checkout is dirty or unreadable':'reason_dirty'}.get(reason)
    if short:
        code=item.get('exitCode')
        return tr(short)+(tr('exit_code',code=code) if code and short in ('reason_owner_failed','reason_cli_broken') else '')
    if UI_LANG=='en':return reason or tr('failed_reason' if item.get('exitCode') else 'fallback_reason')
    return messages.get(reason,reason or tr('failed_reason' if item.get('exitCode') else 'fallback_reason'))


def home_path(path):
    path=str(path)
    return '~'+path[len(str(HOME)):] if path==str(HOME) or path.startswith(str(HOME)+os.sep) else path


def next_step(item):
    # Commands that reproduce or inspect a problem; never the owner's captured output.
    reason,channel,name,path=item.get('reason',''),item.get('channel'),tool_name(item),item.get('path')
    if channel=='codex-plugin' and item.get('diagnostic'):return 'codex plugin list --json'
    if channel=='cli' and reason=='owner command failed; see private upgrade log':return name+' upgrade'
    if channel=='cli' and reason=='CLI help could not be read; upgrade support not determined':return name+' --help'
    if channel=='skill' and path and reason in ('Git history diverged; local checkout preserved','checkout is dirty or unreadable'):
        return 'git -C '+home_path(path)+' status'+(' -sb' if 'diverged' in reason else ' --short')
    if channel=='plugin' and reason=='owner command failed; see private upgrade log':return 'claude plugin update '+item.get('name','')
    return None


def load_report(manager=False):
    report=read(STATE/('last-manager-report.json' if manager else 'last-report.json'))
    if not report:raise RuntimeError('No manager update report yet; run use update first' if manager else 'No upgrade report yet; run use upgrade first')
    # Older reports omitted failure reasons. Recover only a matching log entry
    # from this report's time interval, never echoing raw owner output.
    missing=[i for i in report.get('items',[]) if i['status']=='failed' and not i.get('reason')]
    log=STATE/'upgrade.log'
    if missing and log.is_file():
        entries=re.split(r'\n(\d{4}-\d\d-\d\dT[^\n]+)\n',log.read_text(encoding='utf-8',errors='replace'))
        for header,text in zip(entries[1::2],entries[2::2]):
            fields=header.split(' ',2)
            if len(fields)!=3:continue
            try:at=datetime.datetime.fromisoformat(fields[0]).timestamp()
            except ValueError:continue
            if not report.get('started',0)<=at<=report.get('finished',0):continue
            for item in missing:
                if fields[1:]==[item.get('channel'),item.get('name')]:item['reason']=failure_reason(item.get('exitCode'),text,item.get('channel'))
    return report


def print_report(report,verbose=False):
    items=report.get('items',[])
    if report.get('skipped'):
        print({'not due':tr('not_due'),'automatic upgrades disabled':tr('disabled')}.get(report['skipped'],report['skipped'])); return
    known=set(NAMES+COMPANIONS+list(RENAMED)+['use-family','use'])
    tools={tool_name(i) for i in items if tool_name(i) in known}
    changes={}
    wanted='available' if report.get('check') else 'updated'
    for i in items:
        if i['status']==wanted: changes.setdefault(tool_name(i),[]).append(i)
    problems=[i for i in items if i['status'] in ('failed','pending','unverified')]
    limited=[i for i in problems if i.get('channel')=='cli' and i.get('reason')=='GitHub API rate limit reached; CLI upgrade deferred']
    blocked=[i for i in problems if i.get('channel')=='cli' and i.get('reason') in ('remote access denied or rate limited','remote access denied (HTTP 403)')]
    manuals=[i for i in items if i['status']=='manual']
    copied=[i for i in manuals if i.get('channel')=='skill' and i.get('path') and ('baseline' in i.get('reason','') or 'copied/unmanaged' in i.get('reason',''))]
    other_manual=[i for i in manuals if i not in copied]
    parts=[tr('checked',count=len(tools))]
    if changes: parts.append(tr('available' if report.get('check') else 'updated',count=len(changes)))
    issues={}
    for i in problems+other_manual:
        if i not in limited and i not in blocked:issues.setdefault(tool_name(i),[]).append(i)
    deferred={tool_name(i) for i in limited if i['status']=='pending'}
    failed={n for n,rows in issues.items() if any(i['status']=='failed' for i in rows)}
    if failed:parts.append(paint(tr('failed_count',count=len(failed)),'red','bold'))
    if len(issues)>len(failed):parts.append(paint(tr('attention',count=len(issues)-len(failed)),'yellow','bold'))
    if deferred:parts.append(paint(tr('deferred',count=len(deferred)),'yellow'))
    if not changes and not problems and not manuals: parts.append(paint(tr('no_updates'),'green'))
    if changes:parts[1]=paint(parts[1],'cyan' if report.get('check') else 'green','bold')
    print(paint(parts[0],'bold')+paint(' · ','dim')+paint(' · ','dim').join(parts[1:]) if len(parts)>1 else paint(parts[0],'bold'))
    channels={k:tr(k) for k in ('cli','app','manager','plugin','codex-plugin','skill','marketplace')}
    sep='、' if UI_LANG=='zh' else ', '
    width=min(max([len(n) for n in list(changes)+list(issues)]+[0]),20)
    indent=' '*(4+width+2)
    def row(mark,styles,name,text):
        print('  '+paint(mark,*styles)+' '+paint(name.ljust(width),'bold')+'  '+text)
    def hint(command):
        if command:print(indent+paint('→ ','dim')+paint(command,'cyan'))
    def channel_of(i):
        return tr('skill_copy') if i.get('channel')=='skill' and i.get('backup') else channels.get(i.get('channel'),i.get('channel',''))
    blocks={}
    for name,rows in changes.items():
        for i in rows:
            after=i.get('after') or i.get('target')
            label=(paint(str(i.get('before')),'dim')+paint(' → ','dim')+paint(str(after),'green' if not report.get('check') else 'cyan')) if i.get('before') and after else paint(str(after or ''),'green')
            text=paint(channel_of(i),'dim')+('  '+label if label else '')
            lines=blocks.setdefault(name,[])
            if (text,None) not in lines:lines.append((text,None))
    for name,rows in issues.items():
        for i in rows:
            line=(paint(channel_of(i),'dim')+'  '+(paint(human_reason(i),'red') if i['status']=='failed' else human_reason(i)),next_step(i))
            if line not in blocks.setdefault(name,[]):blocks[name].append(line)
    # Updates first, failures last: the lines nearest the prompt are the ones to act on.
    rank=lambda name:2 if name in failed else 1 if name in issues else 0
    if blocks or limited or blocked or copied:print()
    for name in sorted(blocks,key=rank):
        mark,styles={0:('↑' if report.get('check') else '✓',('cyan','bold') if report.get('check') else ('green','bold')),1:('!',('yellow','bold')),2:('✗',('red','bold'))}[rank(name)]
        for n,(text,command) in enumerate(blocks[name]):
            if n==0:row(mark,styles,name,text)
            else:print(indent+text)
            hint(command)
    for group,title,tip in ((limited,'rate_group',tr('rate_tip')),(blocked,'blocked_group',human_reason(blocked[0]) if blocked else '')):
        if not group:continue
        names=list(dict.fromkeys(tool_name(i) for i in group))
        print('  '+paint('!','yellow','bold')+' '+tr(title,count=len(names)).rstrip(':：'))
        print('    '+paint(sep.join(names),'dim'))
        print('    '+paint(tip,'dim'))
    for duplicate in report.get('duplicates',[]):
        print('  '+duplicate['name']+(' 使用 ' if UI_LANG=='zh' else ' using ')+home_path(duplicate['active']))
        for path in duplicate['shadowed']:
            print('    '+('保留其他安装 ' if UI_LANG=='zh' else 'Other installation preserved ')+home_path(path))
    if copied:
        names=list(dict.fromkeys(tool_name(i) for i in copied))
        print('  '+paint('·','dim')+' '+tr('preserved',tools=len(names),copies=len(copied)))
        print('    '+paint(sep.join(names),'dim'))
    if problems or manuals:
        manager=report.get('scope')=='manager'
        command=('use update' if manager else 'use upgrade')+' --check --verbose' if report.get('check') else 'use report'+(' --manager' if manager else '')+' --verbose'
        print('\n'+paint(tr('details',command=command,path=home_path(STATE/'upgrade.log')),'dim'))
    if not report.get('check') and any(i['status']=='updated' and i.get('channel') in ('plugin','codex-plugin') for i in items):
        print(paint(tr('new_session'),'dim'))
    if verbose:
        labels={k:tr('status_'+k) for k in ('updated','available','current','completed','failed','manual','unverified','pending','owner-managed','installed')}
        print('\n'+tr('full_details'))
        for i in items:
            tone={'updated':('green',),'available':('cyan',),'failed':('red',),'manual':('yellow',),'unverified':('yellow',),'pending':('yellow',)}.get(i['status'],('dim',))
            print('  '+i.get('name','')+paint(' ['+channels.get(i.get('channel'),i.get('channel',''))+'] ','dim')+paint(labels.get(i['status'],i['status']),*tone))
            if i.get('path'):print('    '+paint(home_path(i['path']),'dim'))
            if i['status'] in ('failed','manual','unverified','pending'):print('    '+human_reason(i))
            if i.get('diagnostic'):
                d=i['diagnostic']
                print('    '+json.dumps([home_path(a) for a in d['command']],ensure_ascii=False)+tr('exit_code',code=d['exitCode']))
                if d.get('output'):print('    '+home_path(redact(d['output'])))


def schedule(kind,enable):
    label='com.leeguooooo.use-upgrade'
    context=STATE/'scheduler-context.json'
    values=dict(USE_MANAGER_STATE=str(STATE),USE_MANAGER_HOME=str(INSTALL),USE_MANAGER_BIN=str(BIN),USE_FAMILY_DIR=str(BASE),PATH=os.environ.get('PATH',''))
    for key in ['USE_NO_AUTO_UPGRADE','USE_NO_AUTOUPDATE']+[n.upper().replace('-','_')+'_NO_AUTO_UPGRADE' for n in NAMES+COMPANIONS+list(RENAMED)+['use-family']]:
        if os.environ.get(key): values[key]='1'
    command=([str(BIN/'use')] if kind in ('Darwin','Linux') else [sys.executable,str(SCRIPT)])+['upgrade','--automatic','--json','--context',str(context)]
    if kind=='Darwin':
        import plistlib
        p=HOME/'Library/LaunchAgents'/f'{label}.plist'
        if enable:
            loaded,_=run(['launchctl','print',f'gui/{os.getuid()}/{label}'],timeout=10)
            old=plistlib.loads(p.read_bytes()).get('ProgramArguments') if p.exists() else None
            legacy=command.copy();legacy[1]='update'  # jobs written by 0.17-0.23
            if loaded==0 and old not in (command,legacy): raise RuntimeError('Registered scheduler belongs to another installation; disable it there before changing paths')
            save(context,values)
            p.parent.mkdir(parents=True,exist_ok=True)
            p.write_bytes(plistlib.dumps(dict(Label=label,ProgramArguments=command,RunAtLoad=True,StartInterval=3600,Umask=63,
                EnvironmentVariables={'PATH':os.environ.get('PATH','')},StandardOutPath=str(STATE/'scheduler.log'),StandardErrorPath=str(STATE/'scheduler-error.log'))))
            code,text=run(['launchctl','enable',f'gui/{os.getuid()}/{label}'])
            if code: raise RuntimeError('Cannot enable launch agent: '+text)
            if loaded==0: return
            code,text=run(['launchctl','bootstrap',f'gui/{os.getuid()}',p])
        else:
            code,text=run(['launchctl','disable',f'gui/{os.getuid()}/{label}'])
            if code==0 and not busy(): run(['launchctl','bootout',f'gui/{os.getuid()}/{label}'])
    elif kind=='Linux':
        p=HOME/'.config/systemd/user'; p.mkdir(parents=True,exist_ok=True)
        if enable:
            save(context,values)
            quoted=' '.join(json.dumps(x.replace('%','%%'),ensure_ascii=False) for x in command)
            (p/'use-upgrade.service').write_text('[Unit]\nDescription=Upgrade installed use family\n[Service]\nType=oneshot\nUMask=0077\nExecStart=:'+quoted+'\nEnvironment="PATH='+os.environ.get('PATH','').replace('"','\\"')+'"\n')
            (p/'use-upgrade.timer').write_text('[Unit]\nDescription=Check use family hourly (upgrade daily)\n[Timer]\nOnCalendar=hourly\nPersistent=true\n[Install]\nWantedBy=timers.target\n')
            code,text=run(['systemctl','--user','daemon-reload'])
            if code: raise RuntimeError('Cannot reload user systemd: '+text)
            code,text=run(['systemctl','--user','enable','--now','use-upgrade.timer'])
        else: code,text=run(['systemctl','--user','disable','--now','use-upgrade.timer'])
    elif kind=='Windows':
        if enable:
            save(context,values)
            code,text=run(['schtasks','/Create','/TN','UseFamilyUpgrade','/SC','HOURLY','/MO','1','/TR',subprocess.list2cmdline(command),'/F'])
        else: code,text=run(['schtasks','/Delete','/TN','UseFamilyUpgrade','/F'])
    else: raise RuntimeError('Automatic scheduling is unsupported on '+kind)
    if code: raise RuntimeError('Scheduler operation failed; configuration is not enabled: '+text[:500])


def auto(args):
    if getattr(args,'members',False) and args.action!='status': return members_auto(args.action=='enable')
    config=read(CONFIG)
    if args.action=='status':
        kind=platform.system()
        query=['launchctl','print',f'gui/{os.getuid()}/com.leeguooooo.use-upgrade'] if kind=='Darwin' else ['systemctl','--user','is-enabled','use-upgrade.timer'] if kind=='Linux' else ['schtasks','/Query','/TN','UseFamilyUpgrade'] if kind=='Windows' else []
        registered=bool(query) and run(query,timeout=10)[0]==0
        return dict(config=config,members=not members_off_file().exists(),busy=busy(),registered=registered,lastAttempt=read(STATE/'last-attempt.json'),lastRun=read(STATE/'last-report.json'),scheduler='hourly trigger; upgrades at most every configured interval')
    if args.action=='enable':
        if SCRIPT != INSTALL/'use.py': raise RuntimeError('Install use before enabling a persistent schedule')
        # Persist consent before RunAtLoad starts; roll back on registration failure.
        desired=dict(enabled=True,intervalHours=args.hours)
        save(CONFIG,desired)
        try: schedule(platform.system(),True)
        except Exception:
            save(CONFIG,config); raise
        return dict(ok=True,config=desired)
    save(CONFIG,dict(config,enabled=False))
    schedule(platform.system(),False)  # disable future starts; never kill a running upgrader.
    return dict(ok=True,config=read(CONFIG))


def apply_context(file):
    global STATE,CONFIG,INSTALL,BIN,BASE
    data=read(Path(file))
    keys={'USE_MANAGER_STATE','USE_MANAGER_HOME','USE_MANAGER_BIN','USE_FAMILY_DIR','PATH','USE_NO_AUTO_UPGRADE','USE_NO_AUTOUPDATE'}|{n.upper().replace('-','_')+'_NO_AUTO_UPGRADE' for n in NAMES+COMPANIONS+list(RENAMED)+['use-family']}
    if not isinstance(data,dict) or set(data)-keys: raise RuntimeError('Invalid scheduler context')
    for key in ('USE_MANAGER_STATE','USE_MANAGER_HOME','USE_MANAGER_BIN','USE_FAMILY_DIR'):
        if not isinstance(data.get(key),str) or not Path(data[key]).is_absolute(): raise RuntimeError('Scheduler context requires absolute manager paths')
    if any(not isinstance(v,str) for v in data.values()): raise RuntimeError('Invalid scheduler environment')
    os.environ.update(data)
    STATE=Path(data['USE_MANAGER_STATE']);CONFIG=STATE/'config.json';INSTALL=Path(data['USE_MANAGER_HOME']);BIN=Path(data['USE_MANAGER_BIN']);BASE=Path(data['USE_FAMILY_DIR'])


def main(argv=None):
    if os.name=='nt':
        for stream in (sys.stdout,sys.stderr):
            if hasattr(stream,'reconfigure'):stream.reconfigure(encoding='utf-8',errors='backslashreplace')
    global UI_LANG
    language=argparse.ArgumentParser(add_help=False)
    language.add_argument('--lang',choices=['en','zh','auto'])
    preference,remaining=language.parse_known_args(argv)
    UI_LANG=choose_language(preference.lang)
    parser=Parser(prog='use',description=tr('description'))
    parser.add_argument('--lang',choices=['en','zh','auto'],help=tr('help_lang'))
    parser.add_argument('--version',action='version',version=VERSION,help=tr('help_version'))
    commands=parser.add_subparsers(dest='command',required=True)
    ins=commands.add_parser('install',help=tr('help_install'))
    ins.add_argument('names',nargs='*',help=tr('help_install_names'))
    ins.add_argument('--agents',action='store_true',help=tr('help_agents'))
    ins.add_argument('--local',action='store_true',help=tr('help_local'))
    ins.add_argument('--auto',action='store_true',help=tr('help_auto_flag')); ins.add_argument('--json',action='store_true',help=tr('help_json'))
    for action in ('unpin','rollback'):
        cmd=commands.add_parser(action,help='Remove pin (NAME)' if action=='unpin' else 'Replace managed pin (NAME@X.Y.Z)')
        cmd.add_argument('name')
        cmd.add_argument('--json',action='store_true')
    family=commands.add_parser('upgrade',help=tr('help_upgrade'),description=tr('help_upgrade'))
    up=commands.add_parser('update',help=tr('help_update'),description=tr('help_update'))
    for command in (family,up):
        command.add_argument('names',nargs='*',help=tr('help_names') if command is family else argparse.SUPPRESS)
        command.add_argument('--check',action='store_true',help=tr('help_check'));command.add_argument('--json',action='store_true',help=tr('help_json'))
        command.add_argument('--automatic',action='store_true',help=argparse.SUPPRESS);command.add_argument('--context',help=argparse.SUPPRESS)
        command.add_argument('--replace-copies',action='store_true',help=tr('help_replace_copies'))
        command.add_argument('--verbose',action='store_true',help=tr('help_verbose'))
    rp=commands.add_parser('report',help=tr('help_report'))
    rp.add_argument('--json',action='store_true',help=tr('help_json'));rp.add_argument('--verbose',action='store_true',help=tr('help_verbose'))
    rp.add_argument('--manager',action='store_true',help=tr('help_manager_report'))
    st=commands.add_parser('status',help=tr('help_status'));st.add_argument('--json',action='store_true',help=tr('help_json'))
    dr=commands.add_parser('doctor',help='Report missing CLIs and linked skills per agent host');dr.add_argument('names',nargs='*');dr.add_argument('--ready',action='store_true',help=tr('help_ready'));dr.add_argument('--json',action='store_true',help=tr('help_json'))
    bs=commands.add_parser('bootstrap',help='Link installed skills into every detected agent host');bs.add_argument('--json',action='store_true',help=tr('help_json'))
    pl=commands.add_parser('plugins',help='List installed family plugin versions');pl.add_argument('--json',action='store_true',help=tr('help_json'))
    au=commands.add_parser('auto',help=tr('help_auto'))
    au.add_argument('action',choices=['enable','disable','status'],help=tr('help_action'))
    au.add_argument('--members',action='store_true',help=tr('help_members'))
    un=commands.add_parser('uninstall',help=tr('help_uninstall'),description=tr('help_uninstall'))
    un.add_argument('name',help=tr('help_uninstall_name'));un.add_argument('--dry-run',action='store_true',help=tr('help_dry_run'))
    un.add_argument('--yes','-y',action='store_true',help=tr('help_yes'));un.add_argument('--json',action='store_true',help=tr('help_json'))
    ct=commands.add_parser('catalog',help=tr('help_catalog'),description=tr('help_catalog'))
    ct.add_argument('names',nargs='*',help=tr('help_names'));ct.add_argument('--refresh',action='store_true',help=tr('help_refresh'));ct.add_argument('--json',action='store_true',help=tr('help_json'))
    au.add_argument('--hours',type=int,default=24,help=tr('help_hours'));au.add_argument('--json',action='store_true',help=tr('help_json'))
    args=parser.parse_args(remaining)
    try:
        if args.command in ('upgrade','update') and args.context:
            if not args.automatic: raise RuntimeError('Scheduler context is only for automatic runs')
            apply_context(args.context)
        if args.command=='unpin':
            with lock(): pin_file(args.name).unlink(missing_ok=True)
            result,code=dict(ok=True,name=args.name,pinned=False),0
        elif args.command=='rollback':
            with lock(): result=install_members([args.name],rollback=True)
            code=0 if result['ok'] else 2
        elif args.command=='install' and args.names:
            if args.local or args.auto: raise RuntimeError('--local/--auto install the manager; pass member names without them')
            with lock():
                result=install_members(args.names)
                if args.agents:
                    for i in result['items']:
                        if i['status']!='failed': i['agents']=give_to_agents(i['name'])
            code=0 if result['ok'] else 2
        elif args.command=='install':
            if args.local: latest,content=VERSION,SCRIPT.read_bytes()
            else:
                latest,data=release(); content=release_script(data)
            launcher=install_bytes(content,latest)
            result,code=dict(ok=True,version=latest,launcher=launcher),0
            if args.auto:
                rc,text=run([sys.executable,INSTALL/'use.py','auto','enable','--json'])
                if rc: raise RuntimeError('Installed use, but automatic scheduling failed: '+text[:500])
                result['auto']=json.loads(text)
        elif args.command in ('upgrade','update'):
            if args.automatic and args.check: raise RuntimeError('--automatic cannot be combined with --check')
            # Like brew/apt: update refreshes use itself, upgrade the installed tools. Scheduled
            # jobs from every release (upgrade --automatic, then update --automatic) mean the tools.
            # use update NAME was the tools command in 0.17-0.23, so it still runs it, with a note.
            if args.command=='update' and args.names and not args.automatic:
                print(paint(tr('renamed_names'),'dim'),file=sys.stderr)
            if args.command=='upgrade' or args.automatic or args.names:result,code=upgrade(args)
            else:
                result,code=manager_upgrade(args)
                if not args.json:args.hint_upgrade=True
        elif args.command=='doctor':
            result=doctor(args.names or None); code=0 if result['ok'] else 2
            if args.ready: result['readiness']=readiness(args.names or picked_members())
        elif args.command=='uninstall':
            if not (args.dry_run or args.yes):
                if args.json or not sys.stdin.isatty(): raise RuntimeError('Add --dry-run to see what would go, or --yes to remove it')
                plan=uninstall(args.name,True); print_removal(plan)
                if not plan['installed'] or input(tr('uninstall_ask')).strip().lower() not in ('y','yes'): return 0
            result=uninstall(args.name,args.dry_run); code=0 if result['ok'] else 2
            if not args.json: print_removal(result); return code
        elif args.command=='catalog':
            result=catalog(args.names,args.refresh); code=0
            if not args.json:
                lang='zh' if UI_LANG=='zh' else 'en'
                for tool in result['tools']: print(paint(tool['name'].ljust(15),'bold')+(tool.get('title') or {}).get(lang,''))
                return 0
        elif args.command=='bootstrap': result=bootstrap(); code=0
        elif args.command=='plugins':
            result=plugin_versions()
            if not args.json:
                for name,ver in result.items(): print(name,ver)
                return 0
            code=0
        elif args.command=='report':
            result=read(STATE/('last-manager-report.json' if args.manager else 'last-report.json')) if args.json else load_report(args.manager)
            if not result:raise RuntimeError('No manager update report yet; run use update first' if args.manager else 'No upgrade report yet; run use upgrade first')
            code=0 if result.get('ok') else 2
        elif args.command=='auto':
            if args.hours<1: raise RuntimeError('--hours must be at least 1')
            result,code=auto(args),0
        else:
            result,code=dict(version=VERSION,pins={n:read(pin_file(n)) for n in sorted(PINNABLE) if pin_file(n).exists()},clis=[dict(name=n,path=p,version=cli_version(p)) for n in NAMES+COMPANIONS if (p:=installed_cli(n))],plugins=plugin_entries(),codexPlugins=[p for p in codex_entries() if p['name'] in NAMES+['use-family']],auto=read(CONFIG),lastRun=read(STATE/'last-report.json'),lastManagerRun=read(STATE/'last-manager-report.json')),0
        if args.json or args.command in ('status','doctor','bootstrap') or (args.command=='auto' and args.action=='status'):
            print(json.dumps(result,ensure_ascii=False,indent=2))
        elif args.command in ('upgrade','update','report'):
            print_report(result,args.verbose)
            if getattr(args,'hint_upgrade',False):print(paint(tr('hint_upgrade'),'dim'))
        else: print(json.dumps(result,ensure_ascii=False))
        return code
    except LockBusy as e:
        progress({'json':args.json})
        print(json.dumps(dict(ok=False,error=str(e),busy=True),ensure_ascii=False) if args.json else tr('error',message=human_error(str(e))),file=sys.stdout if args.json else sys.stderr); return LOCK_BUSY
    except (RuntimeError,OSError,ValueError) as e:
        progress({'json':args.json})
        print(json.dumps(dict(ok=False,error=str(e)),ensure_ascii=False) if args.json else tr('error',message=human_error(str(e))),file=sys.stdout if args.json else sys.stderr); return 2

if __name__=='__main__':
    try: sys.exit(main())
    except KeyboardInterrupt:
        # Ctrl-C: no traceback. run() has already stopped the child it was waiting on.
        print('\n'+('已中断' if UI_LANG=='zh' else 'Interrupted'),file=sys.stderr); sys.exit(130)
