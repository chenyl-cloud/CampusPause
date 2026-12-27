"""Inference with numeric model weights. No training cohort or network access."""
import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd
import torch

from ..diary import CATEGORIES, FIELDS
from ..features import features
from ..fit import recalibrate
from ..network import DiaryMLP
from ..source import ROOT
from .inputs import calendar, design_matrix, WINDOWS

MODELS=ROOT/'models/energy'


def clean_input(diary,day,group):
    """One cleaned diary per day for a single student. Never use day D or later."""
    d=pd.Timestamp(day)
    if pd.isna(d) or d.tz is not None or d!=d.normalize():
        raise ValueError('Expected a local calendar date')
    df=pd.DataFrame(diary).copy()
    if not {'day','q4'}<=set(df) or df.empty:
        raise ValueError('Expected dated Q4 entries')
    if 'pid' in df and (df.pid.nunique()!=1 or df.pid.isna().any()):
        raise ValueError('Expected a single diary owner')
    df['day']=pd.to_datetime(df.day,errors='raise')
    if df.day.dt.tz is not None or not df.day.eq(df.day.dt.normalize()).all():
        raise ValueError('Use calendar dates without times or time zones')
    df=df[df.day.between(d-pd.Timedelta(days=max(WINDOWS)+1),d,inclusive='left')].copy()
    if df.day.duplicated().any():
        raise ValueError('Resolve duplicate days first')
    required=FIELDS[group.removesuffix('-H')]
    for col in FIELDS['F6']:
        if col not in required or col not in df:
            df[col]=np.nan
        else:
            vals=df[col]
            if any(isinstance(x,(bool,np.bool_)) for x in vals):
                raise ValueError('Boolean questionnaire value')
            vals=pd.to_numeric(vals,errors='raise').astype(float)
            if not vals.dropna().isin(range(1,7 if col in CATEGORIES else 6)).all():
                raise ValueError('Out-of-range category for '+col)
            df[col]=vals
    if df.q4.isna().any():
        raise ValueError('Omit unobserved days rather than filling in Q4')
    last=df.loc[df.day==d-pd.Timedelta(days=1),required]
    if last.empty or last.isna().any().any():
        raise ValueError('Missing required answers for the previous calendar day')
    keys=pd.DataFrame({'pid':['user'],'day':[d]})
    return df[['day',*FIELDS['F6']]].assign(pid='user'),keys


def load_model(mode,folder=MODELS):
    if mode not in ('light','full'):
        raise ValueError('Choose light or full')
    folder=Path(folder)
    # Research only. The application uses its own pinned F6-only loader.
    if folder == MODELS and mode == 'light':
        folder=ROOT/'research/v63/models'
    manifest=json.loads((folder/'manifest.json').read_bytes())
    meta=manifest['models'][mode]
    raw=(folder/(mode+'.json')).read_bytes()
    if hashlib.sha256(raw).hexdigest()!=meta['sha256']:
        raise ValueError('Model checksum failed')
    obj=json.loads(raw)
    s=obj['spec']
    name='{family}_{group}_{window}_{weighting}'.format(**s)
    if (meta['name']!=name or s['family'] not in ('residual','direct','plain')
        or (mode=='light' and s['group']!='Q1')
        or (mode=='full' and s['group'] not in ('F6','F6-H')) or len(obj['states'])!=3):
        raise ValueError('Inconsistent prediction model')
    return obj,meta['name'],manifest['threshold']


def probabilities(obj,f,hist):
    s=obj['spec']
    win=s['window']
    x,offset,_=design_matrix(f.tables[s['group']],hist.get(win),win,state=obj['preprocess'])
    data=torch.from_numpy(x)
    with torch.random.fork_rng(devices=[]),torch.inference_mode():
        net=DiaryMLP(data.shape[1]).eval()
        out=[]
        for weights in obj['states']:
            net.load_state_dict({k:torch.tensor(v,dtype=torch.float32) for k,v in weights.items()})
            z=net(data)
            if s['family']=='residual':
                z+=torch.from_numpy(offset)
            out.append(z.sigmoid().numpy())
    p=np.mean(out,axis=0,dtype=float)
    cal=recalibrate(p,obj['calibration'])
    if not np.isfinite(cal).all():
        raise ValueError('Nonfinite probability')
    return p,cal


def predict(diary,day,mode='light',*,folder=MODELS):
    """Predict Q4 <= 2 at the requested day's evening review. No activity decisions."""
    obj,name,threshold=load_model(mode,folder)
    s=obj['spec']
    daily,keys=clean_input(diary,day,s['group'])
    f,h=features(daily,keys),calendar(daily,keys)
    _,p=probabilities(obj,f,h)
    window=s['window'] or 7
    return dict(model=name,day=keys.day.iloc[0].date().isoformat(),probability=float(p[0]),
                window=window,observations=int(h[window].count[0]),
                threshold=threshold,at_or_above_threshold=bool(p[0]>=threshold))
