"""Normalize character, vehicle and house containers without including unrelated stashes."""
import re
from collections import Counter,defaultdict
from planner import api,key


VEHICLE = re.compile(r"\b(?:hand\s*cart|cart|wagon|raft|skiff|clipper|ship|boat|rowboat|sailboat|fishingboat|canoe|dinghy|barge)(?:\s*\(?(?:[ivx]+|\d+)\)?)?$",re.I)


def personal_stock(pid):
    root='players/'+pid
    sources={}
    failed=[]
    try:
        doc=api(root+'/inventories')
        sources['Bags']=[doc]
        sources['Cache']=[doc]
        sources['Vehicles']=[doc]
    except Exception:
        failed.extend(['Bags','Cache','Vehicles'])
    sources['House']=[]
    try:
        for h in api(root+'/housing'):
            if not h.get('isEmpty'):
                sources['House'].append(api(root+'/housing/'+str(h['buildingEntityId'])))
    except Exception:
        failed.append('House')
    return sources,failed


def combine(data,personal,pid):
    c,tech,claim=data
    names={}
    totals=defaultdict(Counter)
    seen=set()
    buildings=[]
    for source,docs in [('Bags',personal.get('Bags',[])),('Cache',personal.get('Cache',[])),('Vehicles',personal.get('Vehicles',[])),('House',personal.get('House',[])),('Claim',[claim])]:
        for doc in docs:
            for group,prefix in [('items','item:'),('cargos','cargo:')]:
                table=doc.get(group) or []
                pairs=table.items() if isinstance(table,dict) else [(x['id'],x) for x in table]
                names.update({prefix+str(i):v['name'] for i,v in pairs})
            for b in doc.get('buildings',doc.get('inventories',[])):
                ident=str(b['entityId'])
                if ident in seen:continue
                if source in ('Bags','Cache','Vehicles'):
                    if source=='Vehicles':
                        if str(b.get('playerOwnerEntityId'))!=pid:continue
                        vehicle=(b.get('buildingName') or b.get('inventoryName') or '').strip()
                        if not VEHICLE.search(vehicle):continue
                    elif source=='Cache':
                        if str(b.get('playerOwnerEntityId'))!=pid:continue
                        name=(b.get('inventoryName') or '').casefold()
                        if 'personal cache' not in name:continue
                    elif str(b.get('ownerEntityId'))!=pid or b.get('inventoryName') not in ('Inventory','Wallet'):continue
                    slots=[]
                    for pocket in b['pockets']:
                        s=pocket.get('contents')
                        if not s:continue
                        slots.append(dict(locked=pocket.get('locked'),contents=dict(item_id=s['itemId'],
                            item_type='cargo' if int(s['itemType'])==1 else 'item',quantity=s['quantity'])))
                    label=b.get('inventoryName') or b['buildingName']
                else:
                    slots=b['inventory'] or []
                    label=b.get('buildingNickname') or b['buildingName']
                seen.add(ident)
                buildings.append(dict(buildingName=source+' · '+label,inventory=slots))
                for slot in slots:
                    s=slot.get('contents')
                    if s and not slot.get('locked'):
                        totals[key(s)][source]+=int(s['quantity'])
    return (c,tech,dict(buildings=buildings)),names,totals
