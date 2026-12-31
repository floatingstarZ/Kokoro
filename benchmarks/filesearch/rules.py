"""Frozen candidates for a cheap decision, made before learned retrieval."""
from cheap_signals import choices

def options(features):
    z=features
    proposal=choices(z)
    # External independent review: skip the planner on archives that fit the 47k view.
    large=z['archive']+26*z['records']>47000
    eligible=not z['fits'] and z['shape'] not in ('examples','relations','dialogues','prose')
    proposal.update(
        large=eligible and large,
        spread_large=proposal['spread'] and large,
        cross_large=proposal['cross'] and large,
        advice_large=large and proposal['intent'])
    return proposal

def use(features,key):
    return options(features)[key]
