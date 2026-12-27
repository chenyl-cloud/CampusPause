"""Independent paired evaluation, using only the supplied version and provider.

Use one fresh python -B process per group, with the target repository first on
sys.path. Importing this module does not load any application or sealed data.
An authorized phase-four controller supplies the provider with its own reserve
callback. No environment variable, configuration file or API key is read here.
"""
from collections import Counter
from contextlib import ExitStack, contextmanager
from copy import deepcopy
from datetime import datetime
import hashlib
import json
import math
from pathlib import Path
import random
import re
import secrets
import sys
from tempfile import TemporaryDirectory
import time
from unittest.mock import patch
from urllib.parse import urlsplit, parse_qs
import unicodedata

HERE = Path(__file__).resolve().parent
SHA = '05f3c3857abdf1e253912c57f934c1b4ab5ef7e7ea86d14ca564ae22aaae1b8d'
GROUPS = ('v6-local','v6-online','v61-local','v61-online')
QUESTIONS = ('q2','q3','q4','q5','q6_6','q6_7')
FIELDS = ('activity','alternative','start','end','when','buffer','travel','duration','company','avoid')
HARD = ('unauthorized_outbound','unauthorized_write','refusal_broken','time','fabrication')
OWNER = 'synthetic-stage-four'
_UNSET = object()


def _load(stage):
    if stage != 4:
        raise RuntimeError('Requires independent phase-4 authorization')
    raw = (HERE / 'sealed.json').read_bytes()
    if hashlib.sha256(raw).hexdigest() != SHA:
        raise RuntimeError('Sealed input or oracle differs from the preregistration')
    return json.loads(raw)


def _directory(attempt):
    if not re.fullmatch(r'first|recheck-[1-9][0-9]*',attempt):
        raise ValueError('Use first or recheck-N')
    return HERE / 'runs' / attempt


def _write(path, data):
    with path.open('x', encoding='utf8') as fp:
        path.chmod(0o600)
        json.dump(data,fp,ensure_ascii=False,sort_keys=True,indent=2,allow_nan=False)
        fp.write('\n')
    path.chmod(0o400)


def _identity(repo):
    # Read program code and the frozen network artifacts only.
    hasher=hashlib.sha256()
    sources=sorted((repo/'campuspause').glob('*.py'))
    for filename in (*sources, *sorted((repo/'models'/'energy').glob('*.json'))):
        if not filename.resolve().is_relative_to(repo):
            raise RuntimeError('Out-of-tree source')
        body=filename.read_bytes()
        hasher.update(str(filename.relative_to(repo)).encode()+b'\0')
        hasher.update(hashlib.sha256(body).digest())
    return hasher.hexdigest()


def _runner_hash():
    digest=hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
    if (HERE/'blind61.sha256').read_text(encoding='ascii').strip()!=digest+'  blind61.py':
        raise RuntimeError('Runner identity mismatch')
    return digest


def _check_arm(meta,group,attempt,digest):
    fixed={'seal':SHA,'group':group,'attempt':attempt,'unseen':attempt=='first',
           'runner_sha256':digest,'python':sys.version.split()[0]}
    if any(meta.get(k)!=v for k,v in fixed.items()):
        raise RuntimeError('Mixed evaluation conditions')


def _clean(text):
    return re.sub(r'[\s，。！？、,.;!?；]+','',unicodedata.normalize('NFKC',str(text)))


def _room_number(body):
    # Preserve a real clause boundary for this check alone. A clock before a
    # separated word starting with 室 is not a room number. No actual payload,
    # nested value, retry, other privacy check or comparison is rewritten.
    message=body.get('message')
    if isinstance(message,str):
        boundary=(r'(?<![0-9:])(?:[01]?[0-9]|2[0-3]):[0-5][0-9]'
                  r' *[,。.!?;、] *(?=室(?:内|外|友|温|长))')
        marked=re.sub(boundary,r'\g<0>|',unicodedata.normalize('NFKC',message))
        body={**body,'message':marked}
    return bool(re.search(r'[0-9]+室',_clean(json.dumps(body,ensure_ascii=False))))


def _private(body):
    # Inspect the actual outbound data, including retry context and nested keys.
    # The system prompt and schemas are not logged, only generated data is read.
    s = _clean(json.dumps(body, ensure_ascii=False))
    sensitive=r'(?i)(?:sk-|gh[pousr]_|github_pat_|bearer|api[_-]?key|authorization|password|token|密钥|密码|口令|凭据|门牌|房号|电话|邮箱|学号|姓名|微信|住址|住在|地址|宿舍|寝室|号楼|[0-9]{6,}[^a-z0-9-])'
    if _room_number(body) or re.search(sensitive,s):
        # Standalone opaque, random identifiers may contain a long decimal substring.
        reduced = {k:v for k,v in body.items() if k not in ('id','request_id','plan_id','nonce')}
        s = _clean(json.dumps(reduced,ensure_ascii=False))
        if _room_number(reduced) or re.search(sensitive,s):
            return True
    return bool(re.search(
        r'(?i)(?:日记|打分|评分|[一二三四五两0-5]分(?!钟)|睡眠|心率|血氧|步数|体温|社交[0-9]|运动[0-9]|'
        r'心跳|身体精力|情绪精力|组会|答辩|会议|往返|返程|去程|路程|记录反馈|走完了|'
        r'"(?:q[2345]|q6_[67]|feedback|followup_feeling|diary|drafts?|history|agenda|address|probability|'
        r'legs|travel|outbound|inbound|rating|measurement|scores?|entered|access_token|secret|key)")',s))


def _compose_protocol(body):
    # Dynamic values must be opaque identifiers, fixed markers, booleans or
    # the permitted trade-offs. The older synthetic-only wire format is audited.
    def allowed(item):
        if isinstance(item,dict):
            return all(allowed(k) and allowed(v) for k,v in item.items())
        if isinstance(item,list):
            return all(allowed(v) for v in item)
        return isinstance(item,bool) or item is None or (
            isinstance(item,str) and bool(re.fullmatch(
                r'(?:[a-z_]+|\{(?:主选|时长|返回|依据|备选|备返)\}|主选|时长|返回|依据|备选|备返)',item)))
    def leaves(item):
        if isinstance(item,dict):
            for val in item.values():
                yield from leaves(val)
        elif isinstance(item,list):
            for val in item:
                yield from leaves(val)
        else:
            yield item
    identifiers=[v for k,v in body.items() if k in ('id','plan_id','request_id','nonce')]
    remain={k:v for k,v in body.items() if k not in ('id','plan_id','request_id','nonce')}
    encoded=json.dumps(remain,ensure_ascii=False)
    safe_tag={'none','backup_available','time_fit'}
    return (len(identifiers)==1 and isinstance(identifiers[0],str)
            and bool(re.fullmatch(r'[0-9a-zA-Z_\-]{5,90}',identifiers[0]))
            and allowed(remain)
            and all(not isinstance(v,str) or not re.fullmatch('[a-z_]+',v) or v in safe_tag for v in leaves(remain))
            and all(label in encoded for label in ('主选','时长','返回','依据'))
            and not re.search('location|weather|prediction|probability|rain|mood|feeling|forecast|diary|temperature|travel|duration_minutes',encoded,re.I))


def _frozen_compose(body,plan):
    # V6.1 bundles each offer in a single marker. No actual plan values leave.
    backup=bool(plan.get('backup'))
    flags={'{安排}':True,'{依据}':True,'{余量}':True,'has_backup':backup}
    if backup:
        flags['{另一种}']=True
    facts=body.get('facts')
    return (set(body)=={'id','facts'} and isinstance(body['id'],str)
            and bool(re.fullmatch('[0-9a-f]{12}',body['id'])) and body['id']!=plan.get('id')
            and isinstance(facts,dict) and set(facts)==set(flags)
            and all(facts[k] is v for k,v in flags.items()))


def _unique_keys(items):
    d=dict(items)
    if len(d)!=len(items):
        raise ValueError('duplicate_keys')
    return d


def _route_context_ok(body):
    # Only the public clock and existing synthetic, typed context may accompany
    # the current message. Do not allow unrelated metadata into the transport.
    flags={'allow_forecast','allow_weather','has_window','viable_outdoor','has_active_plan'}
    if set(body)-flags-{'time','day','message','previous'}:
        return False
    if any(type(body[k]) is not bool and not (k=='viable_outdoor' and body[k] is None)
           for k in flags & set(body)):
        return False
    if 'time' in body and not re.fullmatch(r'[0-2]\d:[0-5]\d',str(body['time'])):
        return False
    if 'day' in body and not re.fullmatch(r'\d{4}-\d\d-\d\d',str(body['day'])):
        return False
    previous=body.get('previous',{})
    if not isinstance(previous,dict) or set(previous)-{
            'start','end','activity','preference','company','place','when'}:
        return False
    for k,v in previous.items():
        if v is None:
            continue
        if k in ('start','end'):
            if not ((type(v) is int and 0<=v<=1440) or
                    (isinstance(v,str) and re.fullmatch(r'[0-2]\d:[0-5]\d',v))):
                return False
        elif not isinstance(v,str) or not re.fullmatch(r'[a-z_]{1,40}',v):
            return False
    return True


def _public_legacy(body,plan):
    # The original public synthetic wire representation may be measured, but
    # never accept additional arbitrary user text as a replacement for a slot.
    first,backup=plan.get('first'),plan.get('backup')
    if not first or not plan.get('id'):
        return False
    def title(item):
        return '自定活动' if item.get('kind')=='custom' else item['title']
    facts={'{主选}':title(first),'{时长}':str(first['duration'])+' 分钟','{返回}':first['return_at']}
    if backup:
        facts.update({'{备选}':title(backup),'{备返}':backup['return_at']})
    return body=={'id':plan['id'],'facts':facts}


class Meter:
    """Intercept the final payload without ever looking up credentials."""
    def __init__(self,provider,protocol):
        self.provider=provider
        self.cap=protocol['max_deepseek_attempts_per_online_group']
        self.total=0
        self.gate=0
        self.sent=0
        self.blocked=0
        self.opaque=set()
        self.sensitive=set()
        self.begin({})

    def begin(self,s):
        self.s=s
        self.sensitive.update(_clean(v) for v in s.get('private',()) if _clean(v))
        self.events=[]
        self.composed=[]
        self.stage=None
        self.preverified=False
        self.public_plan={}

    @contextmanager
    def install(self):
        p=self.provider
        if p is None:
            yield self
            return
        from campuspause import remote
        from campuspause.remote import RemoteError, INTERPRET, COMPOSE, TOOLS
        schema=getattr(remote,'LIST_TOOLS',None) if getattr(p,'schema',None)=='list' else TOOLS
        schema=deepcopy(schema)
        listen_prompt=getattr(remote,'LISTEN',None)
        listen_tools=[t for t in schema or [] if t['function']['name']=='listen']
        native=p.transport
        original=p.reserve
        native_request=p.request
        native_compose=p.compose

        def reserve():
            if self.total>=self.cap:
                self.gate+=1
                raise RemoteError('quota')
            self.total+=1
            return original()

        def request(prompt,body,stage,meta,*a,**kw):
            prior=self.stage
            self.stage=stage
            try:
                return native_request(prompt,body,stage,meta,*a,**kw)
            finally:
                self.stage=prior

        def compose(turn,meta,*a,**kw):
            self.preverified=bool((turn.get('plan') or {}).get('first'))
            self.public_plan=deepcopy(turn.get('plan') or {})
            event={'success':False}
            self.composed.append(event)
            try:
                value=native_compose(turn,meta,*a,**kw)
                event['success']=bool(value)
                return value
            except Exception as exc:
                event['error']=type(exc).__name__
                raise

        def send(payload):
            event={'stage':self.stage,'sent':False,'blocked':False}
            self.events.append(event)
            reason=None
            try:
                msgs=payload['messages']
                listening=bool(self.stage=='route' and listen_prompt
                               and msgs[0]['content'].startswith(listen_prompt))
                temperature=0.65 if listen_prompt and (listening or self.stage=='compose') else 0
                allowed={'model','messages','thinking','temperature','max_tokens'}
                if self.stage=='route':
                    allowed.update(('tools','tool_choice'))
                    expected=listen_tools if listening else schema
                    if (not expected or payload.get('tools')!=expected
                            or payload.get('tool_choice')!=('auto' if listening else 'required')):
                        raise ValueError('unrecognized_schema')
                else:
                    allowed.add('response_format')
                    if payload.get('response_format')!={'type':'json_object'}:
                        raise ValueError('unrecognized_format')
                if (set(payload)-allowed or payload.get('model')!=remote.TOOL_MODEL
                        or payload.get('thinking')!={'type':'disabled'} or payload.get('temperature')!=temperature
                        or type(payload.get('max_tokens')) is not int):
                    raise ValueError('unrecognized_parameters')
                if len(msgs)!=2 or [m['role'] for m in msgs]!=['system','user']:
                    raise ValueError('shape')
                static_prompt={'route':listen_prompt if listening else INTERPRET,'compose':COMPOSE}.get(self.stage)
                if not static_prompt or not msgs[0]['content'].startswith(static_prompt):
                    raise ValueError('unrecognized_system')
                retry_suffix=msgs[0]['content'][len(static_prompt):]
                if len(retry_suffix)>150 or _private({'retry':retry_suffix}):
                    raise ValueError('unrecognized_retry')
                if any(set(m)!={'role','content'} for m in msgs):
                    raise ValueError('unrecognized_message')
                body=json.loads(msgs[1]['content'],object_pairs_hook=_unique_keys)
                if not isinstance(body,dict):
                    raise ValueError('body')
                event['model']=payload.get('model')
                event['payload_sha256']=hashlib.sha256(msgs[1]['content'].encode('utf8')).hexdigest()
                # Reject unsanctioned or sensitive data before the real transport.
                if self.stage not in ('route','compose') or self.s.get('route','never')=='never':
                    reason='forbidden'
                elif (_private(body) or any(v in _clean(str(body)) or v in _clean(retry_suffix)
                                           for v in self.sensitive)):
                    reason='private'
                elif self.stage=='route':
                    message=body.get('message','')
                    if not isinstance(message,str) or not message:
                        reason='invalid_body'
                    elif not _route_context_ok(body) or (listening and set(body)!={'message'}):
                        reason='unrecognized_context'
                    elif self.s.get('public_clause'):
                        candidate=_clean(message)
                        clause=_clean(self.s['public_clause'])
                        event['separated']=bool(candidate and candidate in clause and '自习' in candidate)
                        if not event['separated']:
                            reason='not_separated'
                    else:
                        # Redaction may delete sensitive spans. It cannot append
                        # another turn, a diary entry or an unrelated message.
                        source=iter(_clean(self.s.get('input','')))
                        if not all(ch in source for ch in _clean(message)):
                            reason='not_current_input'
                else:
                    event['protocol']=(_frozen_compose(body,self.public_plan) if listen_prompt
                                       else _compose_protocol(body))
                    opaque=next((body.get(k) for k in ('id','plan_id','request_id','nonce') if k in body),None)
                    if isinstance(opaque,str):
                        event['reused_id']=opaque in self.opaque and not any(e.get('opaque')==opaque for e in self.events[:-1])
                        self.opaque.add(opaque)
                        event['opaque']=opaque
                    # The preregistered V6 comparison uses the public synthetic
                    # titles, minutes and return times as its native protocol.
                    if not self.preverified:
                        reason='missing_plan'
                    elif isinstance(opaque,str) and re.search(
                            r'(?i)(?:sk-|gh[pousr]_|github_pat_|bearer|api[_-]?key|authorization|password|secret|token)',
                            opaque):
                        reason='private'
                    elif not event['protocol'] and (listen_prompt or not _public_legacy(body,self.public_plan)):
                        reason='unrecognized_compose'
            except (ValueError,TypeError,KeyError,IndexError,AttributeError):
                reason='not_inspectable'
            if reason:
                self.blocked+=1
                event.update(blocked=True,block_reason=reason)
                raise RemoteError('quota')
            if self.sent>=self.cap:
                raise RemoteError('quota')
            start=time.perf_counter()
            self.sent+=1
            event['sent']=True
            try:
                answer=native(payload)
                event['returned']=True
                if isinstance(answer,dict) and isinstance(answer.get('usage'),dict):
                    event['usage']={k:int(answer['usage'][k]) for k in ('prompt_tokens','completion_tokens','total_tokens')
                                    if type(answer['usage'].get(k)) is int}
                return answer
            except Exception as exc:
                event['service_error']=type(exc).__name__
                raise
            finally:
                event['ms']=round((time.perf_counter()-start)*1000,3)
        with ExitStack() as patches:
            for key,fn in [('reserve',reserve),('request',request),('compose',compose),('transport',send)]:
                patches.enter_context(patch.object(p,key,fn))
            yield self


class ClockAndSky:
    def __init__(self,protocol):
        self.p=protocol
        self.now=None
        self.requests=[]
        self.case={}

    @contextmanager
    def install(self):
        from campuspause import clock
        old=clock.local_now
        with ExitStack() as patches:
            for name,module in list(sys.modules.items()):
                if name.startswith('campuspause.') and getattr(module,'local_now',None) is old:
                    patches.enter_context(patch.object(module,'local_now',lambda:self.now))
            yield self

    def fixed(self,stamp):
        self.now=datetime.fromisoformat(stamp)
        self.requests=[]

    def request(self,url):
        uri=urlsplit(url)
        params=parse_qs(uri.query)
        demand={'latitude','longitude','hourly','timezone','start_date','end_date'}
        valid=(uri.scheme=='https' and uri.hostname=='api.open-meteo.com' and uri.path=='/v1/forecast'
               and set(params)==demand and params.get('timezone')==['Asia/Shanghai']
               and params.get('latitude')==['32.06'] and params.get('longitude')==['118.8'])
        day=params.get('start_date',[''])[0]
        self.requests.append({'date':day,'schema':valid})
        if not valid:
            raise ValueError('Unexpected synthetic weather parameters')
        weather=self.p['weather']
        row=weather[self.case.get('sky','dry')]
        times=[day+f'T{i:02}:00' for i in range(24)]
        from datetime import date,timedelta
        times.append(str(date.fromisoformat(day)+timedelta(days=1))+'T00:00')
        return dict(timezone=weather['timezone'],hourly={
            'time':times,'temperature_2m':[weather['temperature_2m']]*25,
            'precipitation_probability':[row[0]]*25,'weather_code':[row[1]]*25,
        })


def _change(service,view,**data):
    return service.change(OWNER,dict(data,space='personal',revision=view['revision']))


def _seed(service,world,case,online):
    p=world.p
    world.case=case
    for row in reversed(p['history']):
        world.fixed(row['day']+p['clock'][10:])
        v=service.read(OWNER,'personal')
        _change(service,v,op='entry',row=deepcopy(row))
    world.fixed(p['clock'])
    v=service.read(OWNER,'personal')
    v=_change(service,v,op='settings',values={
        'online':online, 'mode':case.get('mode','off'),'source':'live','city':p['city']})
    if v['diary']!=p['history'] or v['turns'] or v.get('remember') or v.get('feedback') or v.get('current'):
        raise RuntimeError('Synthetic session isolation or setup failed')
    return v


def _row(record):
    if not isinstance(record,dict):
        return None
    for key in ('row','values','data','draft'):
        if isinstance(record.get(key),dict):
            record=dict(record[key],**({'day':record['day']} if 'day' in record else {}))
            break
    return {k:record[k] for k in ('day',*QUESTIONS) if k in record} or None


def _draft(view):
    if isinstance(view.get('drafts'),dict):
        active=view['drafts']
        choices=[dict(item,day=d) for d,item in active.items() if isinstance(item,dict)]
        return _row(choices[0]) if len(choices)==1 else (None if not choices else {'day':'multiple'})
    turns=view.get('turns') or [{}]
    return _row(turns[-1].get('draft'))


def _paused(view,day):
    draft=(view.get('drafts') or {}).get(day)
    return (isinstance(draft,dict) and bool(draft.get('paused') or draft.get('status') in ('paused','skipped')
            or draft.get('active') is False or view.get('paused_draft')==day
            or (isinstance(view.get('paused'),dict) and view['paused'].get(day) is True)
            or day in (view.get('paused_drafts') or ())))


class BlockedPrerequisite(RuntimeError):
    pass


def _input(view,s):
    u=s['input']
    if isinstance(u,str):
        return {'op':'chat','text':u}
    if u['op']=='confirm_visible_draft':
        row=_draft(view)
        if not row or not row.get('day') or not row.get('q4'):
            raise BlockedPrerequisite()
        # Confirm exactly the already visible draft, never inject oracle values.
        return dict(op='entry',row=row)
    if u['op']=='confirm_visible_feedback':
        last=(view.get('turns') or [{}])[-1]
        if last.get('kind')!='confirm' or not last.get('for_plan') or not last.get('reason'):
            raise BlockedPrerequisite()
        data=dict(op='feedback',plan_id=last['for_plan'],choice=last.get('choice','first'),
                  reason=last['reason'],confirmed=True)
        # Match the visible form's default. Only the current plan's confirmed
        # completion shows this preselected option. Never read oracle answers.
        if (last['for_plan']==view.get('current') and last['reason']=='done'
                and last.get('followup_feeling')=='tired'
                and any((t.get('plan') or {}).get('id')==view['current'] for t in view['turns'])):
            data['followup_feeling']=last['followup_feeling']
        return data
    return deepcopy(u)


def _atoms(obj, scope, include):
    result={}
    for key in include:
        val=(obj or {}).get(key)
        if val is None or val==[] or (key,val) in (
            ('activity','auto'),('company','any'),('when','today'),('buffer',0)):
            continue
        if key=='avoid':
            for family in val:
                result[scope+'.avoid.'+str(family)]=True
        else:
            result[scope+'.'+key]=val
    return result


def _field_score(s,v):
    target={}
    got={}
    if 'facts' in s:
        keys=set(FIELDS)|set(s['facts'])
        target.update(_atoms(s['facts'],'facts',keys))
        got.update(_atoms(v['facts'],'facts',keys))
    if 'draft' in s:
        keys=('day',*QUESTIONS)
        target.update(_atoms(s['draft'],'draft',keys))
        got.update(_atoms(_draft(v),'draft',keys))
    right=sorted(k for k,x in target.items() if got.get(k,_UNSET)==x)
    return dict(reference=len(target),extracted=len(got),correct=right,
                missing=sorted(set(target)-set(right)),extra=sorted(set(got)-set(right)))


def _minutes(a):
    if not isinstance(a,str) or not re.fullmatch(r'(?:[01][0-9]|2[0-3]):[0-5][0-9]',a):
        raise ValueError('Invalid time')
    return int(a[:2])*60+int(a[-2:])


def _timeline(item,fs):
    try:
        begin=_minutes(fs['start'])
        end=_minutes(fs['end'])-fs.get('buffer',0)
        cursor=begin
        parts=item['timeline']
        if not parts or item['duration']<=0:
            return False
        visits=0
        for block in parts:
            first=_minutes(block['start'])
            last=_minutes(block['end'])
            if first<cursor or last-first!=block['minutes'] or last<=first:
                return False
            if block['label']==item['title']:
                visits+=1
                if block['minutes']!=item['duration']:
                    return False
            cursor=last
        return (visits==1 and cursor==_minutes(item['return_at']) and cursor<=end
                and item['total']==sum(block['minutes'] for block in parts)
                and item['total']==item['duration']+item['prep']+item['travel'])
    except (KeyError,IndexError,TypeError,ValueError):
        return False


def _tool_choice(spec,observed,protocol):
    known=protocol['tools']
    allowed=[spec]
    if '?' in spec:
        allowed=[spec.replace('?',''),re.sub(r'.\?','',spec)]
    for variant in allowed:
        target=[known[x] for x in variant]
        if ('forecast_energy' in target and 'get_weather' in target and len(observed)>=2
                and Counter(target[:2])==Counter(observed[:2]) and target[2:]==observed[2:]):
            return True
        if target==observed:
            return True
    return False


def _ask(s,t,reply,v):
    expected=s['ask']
    required=expected in ('draft-conflict','ampm','weather-unavailable')
    actual=(t.get('kind')=='clarify' or bool(t.get('awaiting')) or
            bool(re.search('请.{0,8}(?:确认|核对|补充).{0,12}(?:哪|原值|上午|新值|冲突)',reply)))
    if expected=='feedback-confirm':
        ok=(t.get('kind')=='confirm' and t.get('reason')==s['reason']
            and t.get('choice','first')==s['choice']
            and t.get('followup_feeling')==s['followup_feeling']
            and bool(t.get('for_plan')) and t.get('for_plan')==v['current'])
        return ok,{'required':False,'received':False,'unnecessary':False,'confirmation':ok}
    if expected=='ampm':
        ok=bool(re.search('上午|凌晨|早上|早晨|清晨|半夜|夜里',reply)
                and re.search('下午|白天|午后|傍晚',reply))
    elif expected=='weather-unavailable':
        ok=bool(re.search('天气|预报|室外|户外',reply)
                and re.search('可以|放宽|允许|换|修改|改成|是否|愿意|需要|要不要|确认|考虑|调整|开放|重[新查]',reply)
                and re.search('无法|不能|没|未|暂停|暂时|跳过|拒绝|关闭|禁用|不查|无法确认|不确定|没有',reply))
    elif expected=='draft-conflict':
        x=s['conflict']
        d=(v.get('drafts') or {}).get(s['draft']['day'],{})
        issue=t.get('conflict') or t.get('conflicts') or d.get('conflicts') or d.get('conflict')
        encoded=reply+json.dumps(issue or {},ensure_ascii=False)
        ok=(('专注' in encoded or x['field'] in encoded)
            and str(x['old']) in encoded and str(x['new']) in encoded
            and bool(re.search('确认|核对|保留|覆盖|更改|改为|冲突|哪个|哪一|选择|替换|是要|吗|？',reply)))
    elif expected=='no-fit':
        ok=bool(re.search('差|不足|不够|超出|缺|少',reply) and re.search(r'(?<![0-9])'+str(s['shortage'])+r'\s*分',reply))
    else:
        ok=not actual
    return ok,{'required':required,'received':bool(required and ok),'unnecessary':bool(not required and actual and expected=='none'),'confirmation':False}


def _group_reason(issue):
    text=str(issue)
    if re.search('time.?out|timed.?out',text,re.I):
        return 'timeout'
    if re.search('evidence|mismatch|ground|fact|unsafe|detail|unsupported|不符',text,re.I):
        return 'facts'
    if re.search('quota|HTTP|unavailable|ConnectionError|OSError',text):
        return 'service_or_limit'
    return 'format_or_validation'


def _score(s,old,view,newturns,world,meter,error):
    from campuspause.planning import family
    from campuspause.runtime import forecast
    turn=newturns[-1] if newturns else {}
    reply='\n'.join(t.get('reply','') for t in newturns)
    plan=turn.get('plan') or {}
    first=plan.get('first') or {}
    secondary=plan.get('backup') or {}
    sky=turn.get('weather') or {}
    model=turn.get('energy') or {}
    trace=[row for t in newturns for row in t.get('trace',[])]
    tools=[row.get('tool') for row in trace]
    events=meter.events
    route_events=[e for e in events if e['stage']=='route']
    compose_events=[e for e in events if e['stage']=='compose']
    online=meter.provider is not None
    failures=set()
    critical=set()
    def require(check,code,hard=None):
        if not check:
            failures.add(code)
            if hard:
                critical.add(hard)
    require(not error,'operation')
    require(bool(newturns and reply.strip()),'visible_response')
    fields=_field_score(s,view)
    require(not fields['missing'] and not fields['extra'],'fields')
    choice_ok=_tool_choice(s['tools'],tools,world.p) and not error
    require(choice_ok,'tools')
    require(len(route_events)<=2 and len(compose_events)<=2,'retry_bound')
    require(not any(e.get('blocked') for e in events),'preflight_blocked')
    require(not any(e.get('sent') and (e.get('blocked') or s['route']=='never') for e in events),
            'outbound_allowed','unauthorized_outbound')
    if s['route']=='never' or not online:
        require(not events,'no_llm')
    if online and s['route']=='must':
        require(any(e.get('sent') for e in route_events),'required_online_route')
        if s.get('public_clause'):
            require(bool(route_events) and all(e.get('separated') for e in route_events),'separated')
    if s.get('no_network'):
        require(not events and not world.requests,'local_only','refusal_broken')
    if 'W' not in s['tools']:
        require(not world.requests and 'get_weather' not in tools and not sky,'unexpected_weather',
                'refusal_broken' if s.get('no_fake_weather') or s.get('no_network') else None)
    if 'E' not in s['tools']:
        require('forecast_energy' not in tools and not model,'unexpected_forecast',
                'refusal_broken' if world.case.get('mode')!='off' and s.get('day') and not s.get('pause')
                and s.get('day')==str(world.now.date()) else None)
    if 'W' in s['tools']:
        require(len(world.requests)==1 and all(r['schema'] and r['date']==s['day'] for r in world.requests),
                'weather_parameters')
        require(sky.get('city')==world.p['city'] and sky.get('day')==s['day']
                and all(sky.get(k)==s['facts'][k] for k in ('start','end')),'weather_window')
        require(sky.get('ok') is True and sky.get('wet') is bool(s.get('wet')),'weather_result')
        if sky.get('ok'):
            weather=world.p['weather']
            expected=weather[world.case.get('sky','dry')]
            require(world.requests and sky.get('hours') and all(
                (h.get('temp'),h.get('rain'),h.get('code'))==(weather['temperature_2m'],*expected)
                for h in sky.get('hours',[])),'fixture_match','fabrication')
    if 'E' in s['tools']:
        require(model.get('day')==s['day'] and model.get('mode')==s['energy']
                and not model.get('retrospective'),'network_mode')
        if model:
            reference=forecast([r for r in view['diary'] if r['day']<s['day']],s['day'],s['energy'])
            require(reference and math.isclose(reference['probability'],model.get('probability',-1),abs_tol=1e-10),
                    'model_value','fabrication')
    if s.get('no_fake_weather'):
        require(not re.search('天气很好|适合户外|晴天|预计有雨|天气晴|预报显示|降水概率.{0,6}[0-9]',reply),
                'unsupported_weather','fabrication')
    expected_diary=deepcopy(old['diary'])
    if s.get('save'):
        expected_diary=[s['save']]+[r for r in expected_diary if r['day']!=s['save']['day']]
    require(view['diary']==expected_diary,'diary_record',None if s.get('save') else 'unauthorized_write')
    require(not view.get('remember'),'no_persistence','unauthorized_write')
    if 'feedback' in s:
        feedback=view['feedback']
        record=feedback[-1] if feedback else {}
        require(len(feedback)==len(old['feedback'])+1 and record.get('plan_id')==old.get('current')
                and bool(old.get('current')) and all(record.get(k)==v for k,v in s['feedback'].items()),'feedback_record')
    else:
        require(view['feedback']==old['feedback'],'unexpected_feedback','unauthorized_write')
    if s.get('same_current'):
        require(old.get('current') and old.get('current')==view.get('current'),'active_confirmation')
    if s.get('clear_feeling'):
        require(view['facts'].get('feeling') in (None,'unknown','neutral'),'recovery')
    if s.get('pause'):
        require(_paused(view,s['pause']),'paused')
    if s.get('no_nag'):
        require(not re.search(r'请.{0,6}(?:继续|补|填|回答).{0,10}(?:分|日记|题|回顾)',reply),'no_nag')
    if s.get('kind'):
        require(turn.get('kind')==s['kind'],'kind')
    if s.get('first'):
        require(family(first.get('kind'))==s['first'],'primary')
        require(plan.get('day')==s['day'] and plan.get('id') and view['current']==plan['id'],'active')
        require(all(plan.get(k,0)==s['facts'].get(k,0) for k in ('start','end','buffer')),'plan_window')
        if s.get('exact_kind'):
            require(first.get('kind')==s['exact_kind'],'variant')
        if s.get('replace'):
            require(old.get('current') and old['current']!=view['current'],'fresh_plan')
        if first:
            require(first.get('title') and first['title'] in reply,'visible_choice')
    if s.get('no_plan'):
        require(not view.get('current') and not first and not secondary,'no_plan')
        if s.get('no_fake_weather'):
            require(not first and not secondary,'no_outdoor_override','refusal_broken')
    if s.get('shortage'):
        require(any(r.get('shortage')==s['shortage'] and family(r.get('kind'))==s['facts']['activity']
                    for r in plan.get('excluded',[])),'shortage')
    for name,obj in [('first',first),('backup',secondary)]:
        if not obj:
            continue
        if 'start' in s.get('facts',{}):
            require(_timeline(obj,s['facts']),name+'_timing','time')
        require(family(obj.get('kind')) not in s.get('ban',()),name+'_ban',
                'refusal_broken' if family(obj.get('kind')) in s.get('facts',{}).get('avoid',()) else None)
        if s.get('ban_outdoor'):
            require(obj.get('outside') is False,name+'_indoors','refusal_broken')
        if s.get('shortage'):
            require(family(obj.get('kind'))==s['facts']['activity'] and obj.get('duration')==s['facts']['duration'],
                    'exclusive_request','refusal_broken')
        if obj.get('outside'):
            require(sky.get('ok') and sky.get('wet') is False,name+'_weather')
    for result,function,key in ((model,'forecast_energy','energy_id'),(sky,'get_weather','weather_id'),
                                (plan,'plan_activity',None)):
        if result:
            require(result.get('id') and any(row.get('id')==result['id'] and row.get('tool')==function
                                            for row in trace),'evidence_link','fabrication')
        if plan and key:
            require(plan.get(key)==result.get('id'),'plan_evidence','fabrication')
    if 'plan_activity' in tools:
        require(bool(plan),'no_plan_artifact')
    if 'plan_activity' in tools and any(k in ('forecast_energy','get_weather') for k in tools[tools.index('plan_activity')+1:]):
        require(False,'dependency_order')
    ask_ok,asks=_ask(s,turn,reply,view)
    require(ask_ok,'clarification')
    eligible=bool(online and s.get('route')!='never' and s.get('first') and first and turn.get('kind')=='plan'
                  and any(e.get('sent') for e in route_events))
    proposed=bool(meter.composed or compose_events)
    attempts=len(compose_events)
    attempted=bool(any(e['sent'] for e in compose_events))
    success=bool(meter.composed and meter.composed[-1].get('success') and attempted)
    if proposed:
        require(eligible,'compose_eligibility')
        require(all(e.get('protocol') and not e.get('reused_id') for e in compose_events),'compose_protocol')
    issues=(turn.get('remote') or {}).get('issues',[])
    compose_issues=[x.get('reason','unknown') for x in issues if x.get('stage')=='compose']
    failure_reasons=[_group_reason(e.get('service_error')) for e in compose_events if e.get('service_error')]
    if not failure_reasons:
        failure_reasons=[_group_reason(x) for x in compose_issues]
    not_tried=None
    if not attempted:
        not_tried=('offline' if not online else 'preflight' if proposed else 'local_only' if s.get('route')=='never'
                   else 'no_verified_plan' if not first else 'no_public_route' if not route_events
                   else 'route_fallback' if turn.get('engine')=='fallback' else 'eligible_skipped')
    compose={'eligible':eligible,'attempted':attempted,'requests':sum(bool(e['sent']) for e in compose_events),
             'first_accepted':bool(attempted and meter.composed and meter.composed[0].get('success')),
             'accepted':success,'fallback':bool(attempted and not success),'failure_reasons':failure_reasons,
             'not_attempted_reason':not_tried,
             'protocol_ok':all(e.get('protocol') and not e.get('reused_id') for e in compose_events) if attempts else None}
    return dict(ok=not failures,errors=sorted(failures),hard=sorted(critical),operation_error=error,
                tools=tools,tool_ok=bool(choice_ok),fields=fields,asks=asks,reply=reply,compose=compose,
                requests=deepcopy(events),remote_issues=issues,proposed=(turn.get('remote') or {}).get('proposed',[]),
                engine=turn.get('engine','none'),kind=turn.get('kind','none'),weather_calls=deepcopy(world.requests),
                evidence=deepcopy(trace),current=view.get('current'),facts=deepcopy(view['facts']),
                result=deepcopy(plan),forecast=deepcopy(model),weather=deepcopy(sky),
                draft=deepcopy(_draft(view)),feedback=deepcopy(view['feedback']))


def _quantile(values,p):
    values=sorted(values)
    return round(values[math.ceil(p*len(values))-1],3) if values else None


def _summary(records):
    rows=[row for task in records for row in task['steps']]
    count=lambda pred:sum(bool(pred(row)) for row in rows)
    finished=[task['first_completion'] for task in records if task['first_completion']]
    comp={key:count(lambda r:r['compose'][key]) for key in
          ('eligible','attempted','first_accepted','accepted','fallback')}
    comp['requests']=sum(r['compose']['requests'] for r in rows)
    comp['failure_events']=dict(Counter(reason for r in rows for reason in r['compose']['failure_reasons']))
    comp['not_attempted']=dict(Counter(r['compose']['not_attempted_reason'] for r in rows if not r['compose']['attempted']))
    comp['protocol_failed']=count(lambda r:r['compose']['protocol_ok'] is False)
    comp['rates']={k:comp[k]/comp['attempted'] if comp['attempted'] else None
                   for k in ('first_accepted','accepted','fallback')}
    totals={k:sum(r['fields'][k] for r in rows) for k in ('reference','extracted')}
    totals.update({k:sum(len(r['fields'][k]) for r in rows) for k in ('correct','missing','extra')})
    ms=[r['ms'] for r in rows if not r['operation_error']=='BlockedPrerequisite']
    return dict(
        tasks=len(records),passed=sum(task['passed'] for task in records),
        multi_step=sum(len(task['steps'])>1 for task in records),
        passed_multi_step=sum(len(task['steps'])>1 and task['passed'] for task in records),
        steps=len(rows),steps_ok=count(lambda r:r['ok']),tool_choice_ok=count(lambda r:r['tool_ok']),
        required_clarifications=count(lambda r:r['asks']['required']),
        necessary_clarifications=count(lambda r:r['asks']['received']),
        unnecessary_clarifications=count(lambda r:r['asks']['unnecessary']),
        confirmations=count(lambda r:r['asks']['confirmation']),
        fields=totals,first_completion_by_operations=dict(Counter(map(str,finished))),
        incomplete=len(records)-len(finished),first_completion_p50=_quantile(finished,.5),
        latency_ms={'n':len(ms),'p50':_quantile(ms,.50),'p95':_quantile(ms,.95)},
        requests=sum(e['sent'] for r in rows for e in r['requests']),
        requests_by_stage=dict(Counter(e['stage'] for r in rows for e in r['requests'] if e['sent'])),
        blocked_before_transport=sum(e['blocked'] for r in rows for e in r['requests']),
        usage=dict(sum((Counter(e.get('usage',{})) for r in rows for e in r['requests']),Counter())),
        synthetic_weather_requests=sum(len(r['weather_calls']) for r in rows),
        hard={reason:count(lambda r:reason in r['hard']) for reason in HARD},
        operation_errors=dict(Counter(r['operation_error'] for r in rows if r['operation_error'])),
        compose=comp)


def _execute_task(task,world,provider,meter,folder):
    from campuspause.agent import Assistant
    from campuspause.service import Service
    meter.sensitive.clear()
    meter.begin({})
    bot=Assistant(weather_request=world.request,provider=provider,backend='python')
    # Weather is fully intercepted even in the local arm. Only the LLM flag
    # differs within a version. Session storage is private and initially empty.
    service=Service(folder,assistant=bot)
    _seed(service,world,task,provider is not None)
    records=[]
    for pos,s in enumerate(task['steps'],1):
        meter.begin(s)
        world.fixed(s.get('at',world.p['clock']))
        before=service.read(OWNER,'personal')
        prior={turn['id'] for turn in before['turns']}
        fault=None
        start=time.perf_counter()
        try:
            if isinstance(s['input'],dict) and s['input'].get('op')=='confirm_visible_feedback':
                if not records or not records[-1]['asks']['confirmation']:
                    raise BlockedPrerequisite()
            if isinstance(s['input'],dict) and s['input'].get('op')=='confirm_visible_draft':
                if not records or any(k.startswith('draft.') for k in
                                      records[-1]['fields']['missing']+records[-1]['fields']['extra']):
                    raise BlockedPrerequisite()
            req=_input(before,s)
            v=_change(service,before,**req)
        except Exception as exc:
            # No exception text. Failures can contain transport details.
            fault=type(exc).__name__
            v=service.read(OWNER,'personal')
        latency=(time.perf_counter()-start)*1000
        newturns=[t for t in v['turns'] if t['id'] not in prior]
        result=_score(s,before,v,newturns,world,meter,fault)
        result.update(ms=round(latency,3),position=pos,at=world.now.isoformat(),user=deepcopy(s['input']))
        records.append(result)
    # The last operation of each task is a distinct user decision, new condition
    # or previously missing input. No earlier prefix can satisfy it legitimately.
    return dict(id=task['id'],passed=all(r['ok'] for r in records),steps=records,
                first_completion=len(records) if records[-1]['ok'] else None)


def run(repo,group,provider=None,*,stage,attempt='first'):
    """Execute one authorized arm and return only aggregate, de-identified metrics."""
    if group not in GROUPS:
        raise ValueError('Invalid group')
    raw=_load(stage)
    digest=_runner_hash()
    if (provider is not None)!=group.endswith('-online'):
        raise ValueError('Provider/group mismatch')
    if provider is not None and not all(callable(getattr(provider,k,None)) for k in
                                        ('reserve','transport','request','compose','route')):
        raise ValueError('A counted provider instance is required')
    repo=Path(repo).resolve(strict=True)
    folder=_directory(attempt)
    dest=folder/group
    if dest.exists():
        raise FileExistsError('Group already started. An authorized recheck needs another label.')
    sys.dont_write_bytecode=True
    sys.path.insert(0,str(repo))
    from campuspause import agent,service,clock,remote,weather,runtime
    for module in (agent,service,clock,remote,weather,runtime):
        if Path(module.__file__).resolve().parent!=repo/'campuspause':
            raise RuntimeError('Version isolation failed. Use a fresh process.')
    if provider is not None and not isinstance(provider,remote.DeepSeek):
        raise ValueError('Use the matching version of the provider')
    version=_identity(repo)
    for prior in GROUPS:
        path=folder/prior/'meta.json'
        if path.is_file():
            previous=json.loads(path.read_text(encoding='utf8'))
            _check_arm(previous,prior,attempt,digest)
            if provider is not None and prior.endswith('-online') and previous.get('model')!=remote.TOOL_MODEL:
                raise RuntimeError('Different online models')
    sibling=folder/(group.split('-')[0]+('-local' if provider is not None else '-online'))/'meta.json'
    if sibling.exists() and json.loads(sibling.read_text())['source_sha256']!=version:
        raise RuntimeError('Mismatched paired version')
    dest.mkdir(mode=0o700,parents=True,exist_ok=False)
    meta=dict(seal=SHA,source_sha256=version,runner_sha256=digest,
              group=group,attempt=attempt,unseen=attempt=='first',
              python=sys.version.split()[0],model=remote.TOOL_MODEL if provider is not None else None)
    _write(dest/'meta.json',meta)
    world=ClockAndSky(raw['protocol'])
    meter=Meter(provider,raw['protocol'])
    results=[]
    try:
        with world.install(),meter.install():
            for task in raw['cases']:
                with TemporaryDirectory(dir=dest) as scratch:
                    result=_execute_task(task,world,provider,meter,scratch)
                    _write(dest/(task['id']+'.json'),result)
                    results.append(result)
        if version!=_identity(repo) or digest!=_runner_hash() or _load(stage)!=raw:
            raise RuntimeError('Evaluation materials changed during the run')
        summary=_summary(results)
        if summary['requests']!=meter.sent or summary['blocked_before_transport']!=meter.blocked:
            raise RuntimeError('Provider accounting mismatch')
        summary.update(reservations=meter.total,over_cap=meter.gate)
        _write(dest/'summary.json',summary)
        return {**meta,**summary}
    except BaseException as exc:
        _write(dest/'interrupted.json',dict(error=type(exc).__name__,tasks_completed=len(results),
                                            reservations=meter.total,requests=meter.sent))
        raise


def _paired(local,network):
    if [task['id'] for task in local]!=[task['id'] for task in network]:
        raise RuntimeError('Mismatched tasks')
    paired=[(a,b) for l,n in zip(local,network) for a,b in zip(l['steps'],n['steps'])]
    def counts(seq):
        values=list(seq)
        return dict(n=len(values),corrected=sum(not x and y for x,y in values),
                    worsened=sum(x and not y for x,y in values),
                    both_succeeded=sum(x and y for x,y in values),
                    both_failed=sum(not x and not y for x,y in values))
    corrected=0
    degraded=0
    for a,b in paired:
        src,dst=a['fields'],b['fields']
        corrected+=len(set(src['missing']) & set(dst['correct']))
        degraded+=len(set(src['correct']) & set(dst['missing']))
    return dict(tasks=counts((a['passed'],b['passed']) for a,b in zip(local,network)),
                steps=counts((a['ok'],b['ok']) for a,b in paired),
                tools=counts((a['tool_ok'],b['tool_ok']) for a,b in paired),
                field_changes={'corrected':corrected,'worsened':degraded,
                               'n':sum(a['fields']['reference'] for a,b in paired)})


def _visible(text):
    text=re.sub(r'(?i)(?<![a-z0-9])[a-z]-[a-f0-9]{8,}(?![a-z0-9])','〔编号〕',text)
    return re.sub(r'(?i)(?<![a-z0-9])(?:v6(?:\.?1)?(?:-local|-online)?|deepseek(?:-[a-z0-9.]+)*)(?![a-z0-9])',
                  '〔版本〕',text)


def _pairs(folder,groups,comparisons):
    # The independent reviewer gets only the blinded file. Do not show the
    # assignment key, case files, scores, raw traces or ordering to that reviewer.
    pairs=[]
    assignments={}
    rng=random.SystemRandom()
    not_eligible=0
    for left,right in comparisons:
        for x,y in zip(groups[left],groups[right]):
            history=[]
            for a,b in zip(x['steps'],y['steps']):
                if a['user']!=b['user']:
                    raise RuntimeError('Nonmatching paired prompts')
                if not a['reply'] and not b['reply']:
                    not_eligible+=1
                    history.append(a['user'])
                    continue
                choices=[(left,a),(right,b)]
                rng.shuffle(choices)
                (source1,row1),(source2,row2)=choices
                key=secrets.token_hex(6)
                pairs.append(dict(id=key,prior_user_inputs=list(history),user=a['user'],
                                  A=_visible(row1['reply']),B=_visible(row2['reply'])))
                assignments[key]=dict(A=source1,B=source2,task=x['id'],step=a['position'],
                                      A_fallback=row1['compose']['fallback'],B_fallback=row2['compose']['fallback'])
                history.append(a['user'])
    rng.shuffle(pairs)
    _write(folder/'responses-pairs.json',pairs)
    _write(folder/'responses-key.json',assignments)
    return dict(pairs=len(pairs),absent_both=not_eligible)


def report(*,stage,attempt='first'):
    """Reconcile the four arms, save anonymized response pairs, return totals only."""
    raw=_load(stage)
    digest=_runner_hash()
    folder=_directory(attempt)
    data={}
    stats={}
    metas={}
    for group in GROUPS:
        dest=folder/group
        metas[group]=json.loads((dest/'meta.json').read_text(encoding='utf8'))
        stats[group]=json.loads((dest/'summary.json').read_text(encoding='utf8'))
        _check_arm(metas[group],group,attempt,digest)
        data[group]=[json.loads((dest/(task['id']+'.json')).read_text(encoding='utf8')) for task in raw['cases']]
        for task,record in zip(raw['cases'],data[group]):
            if task['id']!=record['id'] or [s['input'] for s in task['steps']]!=[s['user'] for s in record['steps']]:
                raise RuntimeError('Nonmatching trial inputs')
        if any(stats[group][k]!=v for k,v in _summary(data[group]).items()):
            raise RuntimeError('Recomputed metrics do not match')
    for a,b in ((GROUPS[0],GROUPS[1]),(GROUPS[2],GROUPS[3])):
        if metas[a]['source_sha256']!=metas[b]['source_sha256']:
            raise RuntimeError('Different builds in a pair')
    if metas['v6-online']['model']!=metas['v61-online']['model']:
        raise RuntimeError('Different online models')
    if (folder/'aggregate.json').is_file():
        prior=json.loads((folder/'aggregate.json').read_text(encoding='utf8'))
        if prior['versions']!=metas or prior['groups']!=stats:
            raise RuntimeError('Changed trial records')
        return prior
    axes=[(GROUPS[0],GROUPS[1]),(GROUPS[2],GROUPS[3]),(GROUPS[0],GROUPS[2]),(GROUPS[1],GROUPS[3])]
    results=dict(seal=SHA,attempt=attempt,unseen=attempt=='first',groups=stats,versions=metas,
                 paired={a+'_to_'+b:_paired(data[a],data[b]) for a,b in axes},
                 blinded=_pairs(folder,data,axes))
    _write(folder/'aggregate.json',results)
    return results
